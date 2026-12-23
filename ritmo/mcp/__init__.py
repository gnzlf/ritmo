"""Claude (or any MCP client) controls the open toolanim window: see docs/MCP.md.

bridge.py runs inside the window (Qt), server.py is the MCP server the client starts (`toolanim --mcp`, standard
library only) and access.py is what both agree on: where the local socket is and what each command may do.
"""
