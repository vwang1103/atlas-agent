from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from jsonschema import Draft202012Validator, ValidationError

from atlas_agent.tools.registry import ToolRegistry


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class ToolResult:
    tool_call_id: str
    content: str
    is_error: bool = False


class ToolRuntime:
    def __init__(self, registry: ToolRegistry):
        self.tool_registry = registry

    def schemas(self) -> list[dict]:
        return self.tool_registry.schemas()

    def execute(self, call: ToolCall) -> ToolResult:
        tool = self.tool_registry.get(call.name)

        # Check if the tool exists in the registry
        if tool is None:
            return ToolResult(
                tool_call_id=call.id,
                content=f"Unknown tool: {call.name}",
                is_error=True,
            )

        # Validate the tool call arguments against the tool's schema
        try:
            validator = Draft202012Validator(tool.input_schema)
            validator.validate(call.arguments)
        except ValidationError as e:
            return ToolResult(
                tool_call_id=call.id,
                content=f"Validation error: {e.message}",
                is_error=True,
            )

        # Execute the tool's handler with the validated arguments
        try:
            output = tool.handler(call.arguments)
        except Exception as e:  # noqa: BLE001 - Report handler failures to the agent.
            return ToolResult(
                tool_call_id=call.id, content=f"Execution error: {e}", is_error=True
            )

        # Return the result of the tool execution
        return ToolResult(tool_call_id=call.id, content=str(output))

    def execute_batch(self, calls: list[ToolCall]) -> list[ToolResult]:
        """Execute compatible calls concurrently and preserve result order."""
        results: list[ToolResult] = []
        batch: list[ToolCall] = []

        def flush_batch():
            if not batch:
                return

            with ThreadPoolExecutor(max_workers=min(4, len(batch))) as pool:
                results.extend(pool.map(self.execute, batch))
            batch.clear()

        for call in calls:
            tool = self.tool_registry.get(call.name)

            if tool and tool.is_concurrency_safe:
                batch.append(call)
            else:
                # Finish pending parallel calls before exclusive execution.
                flush_batch()
                results.append(self.execute(call))

        # Execute any remaining concurrency-safe calls.
        flush_batch()
        return results
