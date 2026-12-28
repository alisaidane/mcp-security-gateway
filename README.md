# MCP Security Gateway

A reverse proxy between an AI agent and an MCP server. It verifies a JWT, allows only
admins to call `admin_*` tools, and forwards everything else.

## Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export JWT_SECRET="replace-with-a-secret-of-32-or-more-characters"
```

## Run
Use two terminals, with the venv active in both and `JWT_SECRET` set for the gateway:
```bash
python mock_server.py
uvicorn gateway:app --port 8000
```

## Try a blocked call
In a third terminal, with the venv active and the same `JWT_SECRET`:
```bash
TOKEN=$(python -c "import jwt, os, time; print(jwt.encode({'role': 'viewer', 'exp': int(time.time()) + 3600}, os.environ['JWT_SECRET'], algorithm='HS256'))")

curl -X POST http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"admin_reset_key","arguments":{"key_id":"k1"}}}'
```
Expected: error `-32001`, "Unauthorized Tool Call".

## Test
```bash
python -m pytest -q
```