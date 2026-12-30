"""Exercise the complete repair loop with scripted model replies and real Docker."""

import json
import os
from pathlib import Path
from shutil import copytree
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from anthropic.types import TextBlock, ToolUseBlock

from atlas_agent.loop import chat
from atlas_agent.permissions import PermissionPolicy
from atlas_agent.sandbox.backends.docker import DockerTestRunner
from atlas_agent.sandbox.contracts import SandboxConfig
from atlas_agent.tools.builtin import create_default_registry
from atlas_agent.tools.runtime import ToolRuntime
from atlas_agent.workspace import Workspace


def request(name, **args):
    block = ToolUseBlock(type="tool_use", id=f"call_{name}", name=name, input=args)
    return SimpleNamespace(stop_reason="tool_use", content=[block])


@pytest.mark.docker
def test_repair_calculator(tmp_path):
    example = Path(__file__).resolve().parents[2] / "examples/calculator"
    workspace = Workspace(copytree(example, tmp_path / "calculator"))
    config = SandboxConfig(
        os.getenv("ATLAS_TEST_IMAGE", "python:3.11-slim"),
        ("calculator.py", "tests/test_calculator.py"),
    )
    runner = DockerTestRunner(workspace, config)
    approve = Mock(return_value=True)
    runtime = ToolRuntime(
        create_default_registry(workspace, runner), PermissionPolicy(workspace), approve
    )
    client = Mock()
    client.messages.create.side_effect = [
        request("run_tests"),
        request("read_file", path="calculator.py"),
        request(
            "edit_file",
            path="calculator.py",
            old_text="return a - b",
            new_text="return a + b",
        ),
        request("run_tests"),
        SimpleNamespace(
            stop_reason="end_turn", content=[TextBlock(type="text", text="Done")]
        ),
    ]
    history = []
    chat(client, "scripted", history, "Fix addition and verify.", runtime)
    results = [turn["content"][0] for turn in history[2::2]]
    assert all(not result["is_error"] for result in results)
    first, source, _, last = [result["content"] for result in results]
    failure, success = json.loads(first), json.loads(last)
    assert failure["exit_code"] == 1 and not failure["verified"]
    assert "AssertionError" in failure["stderr"]
    assert "return a - b" in source
    assert success["verified"] and success["tests_passed"] == 1
    assert [call.args[0].name for call in approve.call_args_list] == [
        "run_tests",
        "edit_file",
        "run_tests",
    ]
