import json
from unittest.mock import Mock

import pytest

from atlas_agent.permissions import PermissionMode, PermissionPolicy
from atlas_agent.sandbox.contracts import ExecutionResult, ExecutionStatus
from atlas_agent.tools.builtin import create_default_registry
from atlas_agent.tools.runtime import ToolCall, ToolRuntime
from atlas_agent.workspace import Workspace


@pytest.mark.parametrize(
    ("mode", "consent", "called"),
    [
        ("read-only", True, False),
        ("default", True, True),
        ("default", False, False),
        ("accept-edits", False, False),
        ("accept-edits", True, True),
    ],
)
def test_execution_is_opt_in_and_requires_approval(tmp_path, mode, consent, called):
    workspace = Workspace(tmp_path)
    assert create_default_registry(workspace).get("run_tests") is None
    runner = Mock()
    runner.run_tests.return_value = ExecutionResult(
        ExecutionStatus.COMPLETED, 0, "", "", 0, tests_run=0, tests_passed=0
    )
    approve = Mock(return_value=consent)
    runtime = ToolRuntime(
        create_default_registry(workspace, runner),
        PermissionPolicy(workspace, PermissionMode(mode)),
        approve,
    )
    assert runtime.execute(ToolCall("bad", "run_tests", {"command": "other"})).is_error
    approve.assert_not_called()
    runner.run_tests.assert_not_called()
    result = runtime.execute(ToolCall("id", "run_tests", {}))
    assert approve.call_count == int(mode != "read-only")
    assert result.is_error != called
    if called:
        runner.run_tests.assert_called_once_with()
        data = json.loads(result.content)
        assert data["succeeded"] and not data["verified"]
    else:
        runner.run_tests.assert_not_called()


def test_cli_inspection_and_consent_are_local(tmp_path, monkeypatch, capsys):
    from atlas_agent.sandbox.contracts import SandboxConfig
    from atlas_cli.main import request_approval, run_session

    config = SandboxConfig("python", ("main.py",))
    workspace = Workspace(tmp_path)
    runtime = ToolRuntime(
        create_default_registry(workspace, Mock()), PermissionPolicy(workspace)
    )
    client = Mock()
    answers = iter(["/sandbox", "quit", "", "yes", "y"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    run_session(client, "test", runtime, config)
    client.messages.create.assert_not_called()
    assert "main.py" in capsys.readouterr().out
    call = ToolCall("run", "run_tests", {})
    assert not request_approval(call)
    assert not request_approval(call, sandbox=config)
    assert not request_approval(call, sandbox=config)
    assert request_approval(call, sandbox=config)
