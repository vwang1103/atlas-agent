"""Offline checks for registration, dispatch and batch scheduling."""

from threading import Barrier, Event
from unittest.mock import Mock

import pytest
from jsonschema import SchemaError

from atlas_agent.tools.builtin import create_default_registry
from atlas_agent.tools.registry import Tool, ToolRegistry
from atlas_agent.tools.runtime import ToolCall, ToolResult, ToolRuntime


def test_registration_and_schema_exposure():
    registry = ToolRegistry()
    tool = Tool("echo", "Echo arguments", {"type": "object"}, str)
    registry.register(tool)
    assert registry.get("echo") is tool
    assert registry.get("missing") is None
    assert ToolRuntime(registry).schemas() == [
        {
            "name": "echo",
            "description": "Echo arguments",
            "input_schema": tool.input_schema,
        }
    ]
    with pytest.raises(ValueError, match="already registered"):
        registry.register(Tool("echo", "Replacement", {}, str))
    assert registry.get("echo") is tool


def test_invalid_schema_rejected_before_registration():
    registry = ToolRegistry()
    with pytest.raises(SchemaError):
        registry.register(Tool("bad", "Invalid", {"type": "invalid"}, str))
    assert registry.get("bad") is None


@pytest.mark.parametrize(
    "arguments", [{"a": 1}, {"a": "1", "b": 2}, {"a": 1, "b": 2, "extra": 3}]
)
def test_invalid_arguments_never_reach_handler(arguments):
    registry = create_default_registry()
    tool = registry.get("add")
    assert tool is not None
    handler = Mock()
    tool.handler = handler
    result = ToolRuntime(registry).execute(ToolCall("1", "add", arguments))
    assert result.is_error and "Validation error" in result.content
    handler.assert_not_called()


def test_batch_isolates_errors_and_preserves_call_ids():
    registry = create_default_registry()
    registry.register(
        Tool(
            "fail",
            "Fails",
            {},
            Mock(side_effect=ValueError("broken")),
            is_concurrency_safe=True,
        )
    )
    runtime = ToolRuntime(registry)
    assert runtime.execute_batch([]) == []
    failed, total, missing = runtime.execute_batch(
        [
            ToolCall("1", "fail", {}),
            ToolCall("2", "add", {"a": 3, "b": 5}),
            ToolCall("3", "missing", {}),
        ]
    )
    assert failed == ToolResult("1", "Execution error: broken", is_error=True)
    assert total == ToolResult("2", "8")
    assert missing == ToolResult("3", "Unknown tool: missing", is_error=True)


def test_parallel_calls_overlap_and_keep_request_order():
    ready = Barrier(2, timeout=5)
    second_ready = Event()

    def synchronize(args):
        ready.wait()
        if args["first"]:
            assert second_ready.wait(timeout=5)
            return "first"
        second_ready.set()
        return "second"

    registry = ToolRegistry()
    registry.register(
        Tool("sync", "Synchronize", {}, synchronize, is_concurrency_safe=True)
    )
    results = ToolRuntime(registry).execute_batch(
        [
            ToolCall("a", "sync", {"first": True}),
            ToolCall("b", "sync", {"first": False}),
        ]
    )
    assert results == [ToolResult("a", "first"), ToolResult("b", "second")]


def test_exclusive_write_separates_reads():
    value = "before"

    def write(_args):
        nonlocal value
        value = "after"
        return "updated"

    registry = ToolRegistry()
    registry.register(
        Tool("read", "Read", {}, lambda _: value, is_concurrency_safe=True)
    )
    registry.register(Tool("write", "Write", {}, write, is_edit=True))
    results = ToolRuntime(registry).execute_batch(
        [
            ToolCall("a", "read", {}),
            ToolCall("b", "write", {}),
            ToolCall("c", "read", {}),
        ]
    )
    assert results == [
        ToolResult("a", "before"),
        ToolResult("b", "updated"),
        ToolResult("c", "after"),
    ]
