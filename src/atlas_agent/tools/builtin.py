"""Built-in tools and default registry."""

from datetime import UTC, datetime

from atlas_agent.tools.registry import Tool, ToolRegistry


def get_current_time(_args: dict) -> str:
    """Return the current UTC time as an ISO 8601 string."""
    return datetime.now(UTC).isoformat()


def add(arguments: dict) -> str:
    """Return the sum of two numbers 'a' and 'b' from the arguments."""
    return str(arguments["a"] + arguments["b"])


def create_default_registry() -> ToolRegistry:
    registry = ToolRegistry()

    registry.register(
        Tool(
            name="get_current_time",
            description="Return the current UTC date and time.",
            input_schema={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            handler=get_current_time,
            is_read_only=True,
            is_concurrency_safe=True,
        )
    )

    registry.register(
        Tool(
            name="add",
            description="Calculate the sum of two numbers.",
            input_schema={
                "type": "object",
                "properties": {
                    "a": {"type": "number"},
                    "b": {"type": "number"},
                },
                "required": ["a", "b"],
                "additionalProperties": False,
            },
            handler=add,
            is_read_only=True,
            is_concurrency_safe=True,
        )
    )

    return registry
