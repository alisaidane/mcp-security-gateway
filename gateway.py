import os
import jwt
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route
from contextlib import asynccontextmanager

import json
import httpx

# Won't start if secret is missing
SECRET = os.environ["JWT_SECRET"]

# Only these roles are accepted
ALLOWED_ROLES = {"admin", "viewer"}

DOWNSTREAM_URL = "http://127.0.0.1:9000/mcp"

# These describe a single connection, so they are never forwarded
HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
              "te", "trailer", "transfer-encoding", "upgrade"}
DROP_FROM_REQUEST = HOP_BY_HOP | {"host", "content-length", "authorization"}
DROP_FROM_RESPONSE = HOP_BY_HOP | {"date", "server"}

@asynccontextmanager
async def lifespan(app):
    timeout = httpx.Timeout(10.0, read=None)
    async with httpx.AsyncClient(timeout=timeout) as client:
        app.state.client = client
        yield

def filter_headers(headers, drop):
    return {k: v for k, v in headers.items() if k.lower() not in drop}

async def forward(request, body):
    client = request.app.state.client
    downstream_request = client.build_request(
        request.method,
        DOWNSTREAM_URL,
        headers=filter_headers(request.headers, DROP_FROM_REQUEST),
        content=body,
    )
    try:
        downstream = await client.send(downstream_request, stream=True)
    except httpx.TimeoutException:
        return rpc_error(request_id_from(body), -32603, "Downstream server timed out", status=504)
    except httpx.RequestError:
        return rpc_error(request_id_from(body), -32603, "Downstream server unavailable", status=502)

    return StreamingResponse(
        downstream.aiter_raw(),
        status_code=downstream.status_code,
        headers=filter_headers(downstream.headers, DROP_FROM_RESPONSE),
        background=BackgroundTask(downstream.aclose),
    )

def role_from(request):
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")

    # Not a valid token, reject
    if scheme.lower() != "bearer" or not token:
        return None

    try:
        claims = jwt.decode(token, SECRET, algorithms=["HS256"], options={"require":["exp", "role"]})
    except jwt.PyJWTError:
        print("Either bad signature, an expired token, a malformed token, and/or a missing claims")
        return None

    role = claims["role"]

    # Role must be a string: a list or dict can't be looked up in a set
    if not isinstance(role, str) or role not in ALLOWED_ROLES:
        return None

    return role

def rpc_error(request_id, code, message, status=200):
    error = {"code": code, "message": message}
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": error}, status_code=status)

# GET and DELETE have no JSON body, so their id is None
def request_id_from(body):
    try:
        message = json.loads(body)
    except ValueError:
        return None
    return message.get("id") if isinstance(message, dict) else None

# Returns an error response, or None if the message may be forwarded
def check_message(body, role):
    try:
        message = json.loads(body)
    except ValueError:
        return rpc_error(None, -32700, "Parse error", status=400)

    # Also rejects batches (JSON arrays), which could hide an admin call
    if not isinstance(message, dict):
        return rpc_error(None, -32600, "Invalid Request", status=400)

    if message.get("method") != "tools/call":
        return None

    request_id = message.get("id")
    params = message.get("params")
    name = params.get("name") if isinstance(params, dict) else None

    if not isinstance(name, str):
        return rpc_error(request_id, -32602, "Invalid params: tool name must be a string")

    if name.startswith("admin_") and role != "admin":
        return rpc_error(request_id, -32001, "Unauthorized Tool Call")

    return None

async def mcp_endpoint(request):
    role = role_from(request)

    # Authentication failed
    if role is None:
        return Response(status_code=401, headers={"WWW-Authenticate": 'Bearer realm="mcp-gateway"'})
    
    body = await request.body()

    if request.method == "POST":
        error = check_message(body, role)
        if error is not None:
            return error

    return await forward(request, body)

routes=[Route('/mcp', endpoint=mcp_endpoint, methods=["GET", "POST", "DELETE"])]

app = Starlette(routes=routes, lifespan=lifespan)