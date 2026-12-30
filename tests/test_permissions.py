"""Exercise authorization through the production registry and runtime."""

from threading import get_ident
from unittest.mock import Mock

import pytest

from atlas_agent.permissions import PermissionMode, PermissionPolicy
from atlas_agent.tools.builtin import create_default_registry
from atlas_agent.tools.registry import Tool
from atlas_agent.tools.runtime import ToolCall, ToolRuntime
from atlas_agent.workspace import Workspace


@pytest.fixture
def workspace(tmp_path):
    (tmp_path / "main.py").write_bytes(b"old\r\n")
    return Workspace(tmp_path)


def edit(path="main.py"):
    return ToolCall(
        "edit", "edit_file", {"path": path, "old_text": "old", "new_text": "new"}
    )


@pytest.mark.parametrize("mode", list(PermissionMode))
def test_reads_and_computation_need_no_approval(workspace, mode):
    approve = Mock()
    runtime = ToolRuntime(
        create_default_registry(workspace), PermissionPolicy(workspace, mode), approve
    )
    results = runtime.execute_batch(
        [
            ToolCall("1", "add", {"a": 2, "b": 3}),
            ToolCall("2", "get_current_time", {}),
            ToolCall("3", "read_file", {"path": "main.py"}),
        ]
    )
    assert all(not result.is_error for result in results)
    assert results[0].content == "5"
    assert results[2].content == "old\r\n"
    approve.assert_not_called()


@pytest.mark.parametrize(
    ("mode", "answer", "allowed", "asked"),
    [
        (PermissionMode.READ_ONLY, True, False, False),
        (PermissionMode.DEFAULT, True, True, True),
        (PermissionMode.DEFAULT, False, False, True),
        (PermissionMode.ACCEPT_EDITS, False, True, False),
    ],
)
def test_edit_decisions(workspace, mode, answer, allowed, asked):
    approve = Mock(return_value=answer)
    runtime = ToolRuntime(
        create_default_registry(workspace), PermissionPolicy(workspace, mode), approve
    )
    call = edit()
    result = runtime.execute(call)
    assert result.is_error == (not allowed)
    if asked:
        approve.assert_called_once_with(call)
    else:
        approve.assert_not_called()
    expected = b"new\r\n" if allowed else b"old\r\n"
    assert (workspace.root / "main.py").read_bytes() == expected


@pytest.mark.parametrize("broken", [False, True])
def test_missing_or_failed_approval_denies_edit(workspace, broken):
    approve = Mock(side_effect=RuntimeError("unavailable")) if broken else None
    runtime = ToolRuntime(
        create_default_registry(workspace), PermissionPolicy(workspace), approve
    )
    assert runtime.execute(edit()).is_error
    assert workspace.read_file("main.py") == "old\r\n"


@pytest.mark.parametrize("mode", list(PermissionMode))
def test_approval_cannot_override_policy(workspace, mode):
    protected = workspace.root / ".env"
    protected.write_text("old")
    approve = Mock(return_value=True)
    handler = Mock()
    registry = create_default_registry(workspace)
    registry.register(Tool("custom", "Unclassified", {}, handler, is_read_only=True))
    runtime = ToolRuntime(registry, PermissionPolicy(workspace, mode), approve)
    results = runtime.execute_batch([edit(".env"), ToolCall("other", "custom", {})])
    assert all(result.is_error for result in results)
    approve.assert_not_called()
    handler.assert_not_called()
    assert protected.read_text() == "old"


def test_workspace_operations_stay_on_session_thread(workspace):
    registry = create_default_registry(workspace)
    read = registry.get("read_file")
    assert read is not None
    threads = []

    def observe(args):
        threads.append(get_ident())
        return workspace.read_file(args["path"])

    read.handler = observe
    read.is_concurrency_safe = True
    runtime = ToolRuntime(
        registry, PermissionPolicy(workspace, PermissionMode.ACCEPT_EDITS)
    )
    before, updated, after = runtime.execute_batch(
        [
            ToolCall("before", "read_file", {"path": "main.py"}),
            edit(),
            ToolCall("after", "read_file", {"path": "main.py"}),
        ]
    )
    assert not updated.is_error
    assert (before.content, after.content) == ("old\r\n", "new\r\n")
    assert threads == [get_ident(), get_ident()]
