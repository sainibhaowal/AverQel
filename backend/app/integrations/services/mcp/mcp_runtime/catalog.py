"""MCPCatalog extracted from mcp_runtime.py."""

from __future__ import annotations

from app.integrations.services.mcp.mcp_runtime.shared import (
    Any,
    Iterable,
    dataclass,
    field,
    re,
)


@dataclass(slots=True)
class MCPCatalog:
    tools: dict[str, dict[str, Any]] = field(default_factory=dict)
    prompts: dict[str, dict[str, Any]] = field(default_factory=dict)
    resources: dict[str, dict[str, Any]] = field(default_factory=dict)
    resource_templates: dict[str, dict[str, Any]] = field(default_factory=dict)
    revision: int = 0

    @staticmethod
    def namespace(server: str, name: str) -> str:
        def clean(value: str) -> str:
            return re.sub(r"[^a-zA-Z0-9_-]", "_", value)

        return f"{clean(server)}_{clean(name)}"

    @staticmethod
    def normalize_schema(schema: Any) -> dict[str, Any]:
        value = schema if isinstance(schema, dict) else {}
        normalized = dict(value)
        normalized["type"] = "object"
        normalized["properties"] = (
            value.get("properties") if isinstance(value.get("properties"), dict) else {}
        )
        normalized.setdefault("additionalProperties", False)
        return normalized

    def replace_tools(self, server: str, tools: Iterable[dict[str, Any]]) -> None:
        prefix = f"{server}_"
        self.tools = {key: value for key, value in self.tools.items() if not key.startswith(prefix)}
        for tool in tools:
            name = str(tool.get("name") or "").strip()
            if not name:
                continue
            item = dict(tool)
            item["name"] = name
            item["exposed_name"] = self.namespace(server, name)
            item["inputSchema"] = self.normalize_schema(tool.get("inputSchema"))
            item["server"] = server
            self.tools[item["exposed_name"]] = item
        self.revision += 1

    def _replace_named(self, field_name: str, server: str, items: Iterable[dict[str, Any]]) -> None:
        current = getattr(self, field_name)
        prefix = f"{server}_"
        setattr(
            self,
            field_name,
            {key: value for key, value in current.items() if not key.startswith(prefix)},
        )
        target = getattr(self, field_name)
        for item in items:
            name = str(item.get("name") or item.get("uri") or item.get("uriTemplate") or "").strip()
            if not name:
                continue
            value = dict(item)
            value["name"] = name
            value["exposed_name"] = self.namespace(server, name)
            value["server"] = server
            target[value["exposed_name"]] = value
        self.revision += 1

    def replace_prompts(self, server: str, prompts: Iterable[dict[str, Any]]) -> None:
        self._replace_named("prompts", server, prompts)

    def replace_resources(self, server: str, resources: Iterable[dict[str, Any]]) -> None:
        self._replace_named("resources", server, resources)

    def replace_resource_templates(self, server: str, templates: Iterable[dict[str, Any]]) -> None:
        self._replace_named("resource_templates", server, templates)
