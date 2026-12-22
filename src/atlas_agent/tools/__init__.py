"""Tools available to AtlasAgent."""

from datetime import UTC, datetime

from anthropic.types import ToolParam

TOOLS: list[ToolParam] = [
    {
        "name": "get_current_time",
        "description": "Return the current UTC date and time in ISO 8601 format.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    }
]


def get_current_time() -> str:
    return datetime.now(UTC).isoformat()


def execute_tool(name: str, arguments: object) -> str:
    if name != "get_current_time":
        raise ValueError(f"Unknown tool: {name}")
    if arguments != {}:
        raise ValueError("get_current_time takes no arguments")
    return get_current_time()
