from __future__ import annotations

from typing import Any

from app.agent.model import HttpMcpClient
from app.agent.store import AgentStore


class McpManager:
    def __init__(self, store: AgentStore) -> None:
        self.store = store

    def discover(self, owner_id: str, server_id: str) -> list[dict[str, Any]]:
        server = self.store.get_mcp_server(server_id, owner_id, reveal_headers=True)
        if server is None:
            raise LookupError("MCP Server 不存在")
        client = HttpMcpClient(server["url"], server["headers"])
        client.initialize()
        tools = client.list_tools()
        normalized = [
            {
                "name": str(tool.get("name") or ""),
                "description": str(tool.get("description") or ""),
                "inputSchema": tool.get("inputSchema") or {"type": "object", "properties": {}},
            }
            for tool in tools
            if tool.get("name")
        ]
        self.store.update_mcp_tools(server_id, owner_id, normalized)
        return normalized

    def definitions(self, owner_id: str) -> list[dict[str, Any]]:
        definitions = []
        for server in self.store.list_mcp_servers(owner_id):
            if not server["enabled"]:
                continue
            for tool in server["tools"]:
                definitions.append(
                    {
                        "name": f"mcp__{server['id']}__{tool['name']}",
                        "description": tool.get("description") or f"{server['name']} MCP 工具",
                        "parameters": tool.get("inputSchema") or {"type": "object"},
                        "permission": "execute",
                    }
                )
        return definitions

    def call(self, owner_id: str, exposed_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        parts = exposed_name.split("__", 2)
        if len(parts) != 3 or parts[0] != "mcp":
            raise ValueError("MCP 工具名称非法")
        server_id, tool_name = parts[1], parts[2]
        server = self.store.get_mcp_server(server_id, owner_id, reveal_headers=True)
        if server is None or not server["enabled"]:
            raise LookupError("MCP Server 不可用")
        return HttpMcpClient(server["url"], server["headers"]).call_tool(tool_name, arguments)
