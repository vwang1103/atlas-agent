"""Built-in tools and default registry."""

from datetime import UTC, datetime

from atlas_agent.sandbox.contracts import TestRunner
from atlas_agent.tools.commands import create_run_tests_tool
from atlas_agent.tools.filesystem import register_filesystem_tools
from atlas_agent.tools.registry import Tool, ToolRegistry
from atlas_agent.workspace import Workspace


def get_current_time(_args: dict) -> str:
    """Return the current UTC time as an ISO 8601 string."""
    return datetime.now(UTC).isoformat()


def add(arguments: dict) -> str:
    """Return the sum of two numbers."""
    return str(arguments["a"] + arguments["b"])


def create_default_registry(
    workspace: Workspace, test_runner: TestRunner | None = None
) -> ToolRegistry:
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

    register_filesystem_tools(registry, workspace)

    if test_runner is not None:
        registry.register(create_run_tests_tool(test_runner))

    return registry
