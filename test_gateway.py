import os
import time

import httpx
import jwt
import pytest

# gateway.py reads the secret on import, so set it first
SECRET = "test-secret-that-is-at-least-32-bytes-long"
os.environ["JWT_SECRET"] = SECRET

import gateway


def make_token(role):
    claims = {"role": role, "exp": int(time.time()) + 300}
    return jwt.encode(claims, SECRET, algorithm="HS256")


def tool_call(name):
    return {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
            "params": {"name": name, "arguments": {}}}


# Replaces the real MCP server and records what reaches it
@pytest.fixture
def downstream():
    received = []

    async def handler(request):
        received.append(request)

        async def body():
            yield b'{"jsonrpc":"2.0","id":7,"result":{}}'

        return httpx.Response(200, content=body())

    gateway.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return received


# Sends a request to the gateway in memory, no running server needed
async def send(message, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    transport = httpx.ASGITransport(app=gateway.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post("/mcp", json=message, headers=headers)


@pytest.mark.asyncio
async def test_no_token_returns_401(downstream):
    response = await send(tool_call("get_status"))
    assert response.status_code == 401
    assert downstream == []


@pytest.mark.asyncio
async def test_viewer_cannot_call_admin_tool(downstream):
    response = await send(tool_call("admin_reset_key"), make_token("viewer"))
    assert response.json()["error"]["code"] == -32001
    assert response.json()["id"] == 7
    assert downstream == []


@pytest.mark.asyncio
async def test_admin_can_call_admin_tool(downstream):
    response = await send(tool_call("admin_reset_key"), make_token("admin"))
    assert response.status_code == 200
    assert len(downstream) == 1


@pytest.mark.asyncio
async def test_downstream_down_returns_502():
    async def handler(request):
        raise httpx.ConnectError("connection refused")

    gateway.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    response = await send(tool_call("get_status"), make_token("viewer"))
    assert response.status_code == 502
    assert response.json()["id"] == 7