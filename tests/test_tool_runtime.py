"""Offline checks for registration, dispatch and batch scheduling."""

from threading import Barrier, Event
from unittest.mock import Mock

import pytest
from jsonschema import SchemaError

from atlas_agent.permissions import Decision, PermissionPolicy
from atlas_agent.tools.builtin import create_default_registry
from atlas_agent.tools.registry import Tool, ToolRegistry
from atlas_agent.tools.runtime import ToolCall, ToolResult, ToolRuntime
from atlas_agent.workspace import Workspace


class RuntimeTestPolicy(PermissionPolicy):
    """Allow synthetic handlers only in this test module."""

    def evaluate(self, tool: Tool, arguments: dict) -> Decision:
        if tool.name in {"fail", "write"}:
            return Decision.ALLOW
        return super().evaluate(tool, arguments)


@pytest.fixture
def policy(tmp_path):
    return RuntimeTestPolicy(Workspace(tmp_path))


def test_registration_and_schema_exposure(policy):
    registry = ToolRegistry()
    tool = Tool("echo", "Echo arguments", {"type": "object"}, str)
    registry.register(tool)
    assert registry.get("echo") is tool
    assert registry.get("missing") is None
    assert ToolRuntime(registry, policy).schemas() == [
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
def test_invalid_arguments_never_reach_handler(arguments, policy):
    registry = create_default_registry(policy.workspace)
    tool = registry.get("add")
    assert tool is not None
    handler = Mock()
    tool.handler = handler
    result = ToolRuntime(registry, policy).execute(ToolCall("1", "add", arguments))
    assert result.is_error and "Validation error" in result.content
    handler.assert_not_called()


def test_batch_isolates_errors_and_preserves_call_ids(policy):
    registry = create_default_registry(policy.workspace)
    registry.register(
        Tool(
            "fail",
            "Fails",
            {},
            Mock(side_effect=ValueError("broken")),
            is_concurrency_safe=True,
        )
    )
    runtime = ToolRuntime(registry, policy)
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


def test_parallel_calls_overlap_and_keep_request_order(policy):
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
        Tool(
            "add",
            "Synchronize",
            {},
            synchronize,
            is_read_only=True,
            is_concurrency_safe=True,
        )
    )
    results = ToolRuntime(registry, policy).execute_batch(
        [
            ToolCall("a", "add", {"first": True}),
            ToolCall("b", "add", {"first": False}),
        ]
    )
    assert results == [ToolResult("a", "first"), ToolResult("b", "second")]


def test_exclusive_write_separates_reads(policy):
    value = "before"

    def write(_args):
        nonlocal value
        value = "after"
        return "updated"

    registry = ToolRegistry()
    registry.register(
        Tool(
            "get_current_time",
            "Read",
            {},
            lambda _: value,
            is_read_only=True,
            is_concurrency_safe=True,
        )
    )
    registry.register(Tool("write", "Write", {}, write, is_edit=True))
    results = ToolRuntime(registry, policy).execute_batch(
        [
            ToolCall("a", "get_current_time", {}),
            ToolCall("b", "write", {}),
            ToolCall("c", "get_current_time", {}),
        ]
    )
    assert results == [
        ToolResult("a", "before"),
        ToolResult("b", "updated"),
        ToolResult("c", "after"),
    ]
