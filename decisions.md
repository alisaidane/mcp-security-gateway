# Design decisions

## Official MCP SDK (v2) for the mock server
Alternative: a hand-written fake that returns static JSON.
Why: the gateway is tested against real MCP traffic: sessions, SSE, initialize handshake.
A fake would hide bugs in session-header forwarding. Note: v2 renamed FastMCP to
MCPServer and moved host/port to run().

## Separate processes and ports (gateway :8000, server :9000, server bound to 127.0.0.1)
Alternative: gateway as middleware inside the server process.
Why: the gateway is only meaningful if agents can't reach the server directly.
Separate processes make the trust boundary explicit. In production, network policy
ensures only the gateway can reach the server.

## Starlette + uvicorn, async
Alternative: FastAPI, Flask.
Why: a proxy needs no request models or auto docs; fewer layers make request flow easy
to trace. Async because the gateway mostly waits on the downstream server and must hold
long-lived SSE streams without blocking other requests. Flask is sync.

## One route accepting GET, POST, DELETE
Why: Streamable HTTP uses all three on one endpoint: POST for messages, GET for the
server-to-client stream, DELETE to end a session. Dropping DELETE leaks sessions.
(Starlette adds HEAD automatically for GET routes.)

## Plain auth function instead of Starlette's AuthenticationMiddleware
Why: the middleware still needs the same JWT logic inside it, fails open by default
(unauthenticated requests pass through), and returns 400 on auth errors instead of 401.
With one route, a function called first in the handler is simpler and fail-closed.
Would revisit with multiple routes, mapping roles to scopes.

## Signed JWT (HS256), algorithm pinned, exp and role required
Alternative: decoding the token without verifying it.
Why: unverified tokens let anyone claim admin. Pinning the algorithm blocks alg=none and
algorithm-confusion attacks. Required exp limits stolen-token lifetime. Unknown roles
are rejected. Production would use OIDC with JWKS key rotation.

## Missing or invalid token returns HTTP 401, not a JSON-RPC error
Why: authentication fails before the MCP message is read, so it's a transport-level
failure, matching the MCP auth spec. WWW-Authenticate: Bearer tells the client what
auth is expected. Authorization failures on a specific tool use JSON-RPC -32001.

## Secret from an environment variable, read with os.environ[...]
Why: secrets stay out of the repo. [] instead of .get() makes the gateway crash at
startup if the secret is missing, instead of running with no secret.

## Changing checks for roles
A valid signature proves who issued the token, not that its claims have the right shape, so the role's type is checked too.

## Batches (JSON arrays) are rejected
Alternative: check every message inside the batch.
Why: a batch could hide an admin call among harmless ones. Rejecting is simpler and fail-closed.

## Downstream failures return 502/504 with a JSON-RPC error
Alternative: let the exception become a generic 500.
Why: the client can tell the MCP server failed, not the gateway, and the request id
lets it match the error to its call.