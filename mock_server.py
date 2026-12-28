
from mcp.server import MCPServer

mcp = MCPServer("mock-tools")

@mcp.tool()
def get_status(service: str) -> str:
    """return default healthy"""
    return f"{service}: healthy"

@mcp.tool()
def admin_reset_key(key_id: str) -> str:
    """reset the api key"""
    return f"{key_id}: reset"

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="127.0.0.1", port=9000)