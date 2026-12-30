"""Offline execution contracts and Docker lifecycle checks."""

import json
from dataclasses import replace
from unittest.mock import Mock

import pytest

from atlas_agent.sandbox.backends.docker import DockerTestRunner
from atlas_agent.sandbox.backends.unittest_report import ReportOutput
from atlas_agent.sandbox.contracts import (
    ExecutionLimits,
    ExecutionResult,
    ExecutionStatus,
    SandboxConfig,
    SandboxError,
)
from atlas_agent.sandbox.snapshot import create_snapshot
from atlas_agent.workspace import Workspace


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("cpus", float("nan")),
        ("timeout_seconds", 0),
        ("max_processes", True),
        ("max_output_bytes", -1),
    ],
)
def test_limits(key, bad):
    with pytest.raises(ValueError):
        ExecutionLimits(**{key: bad})


@pytest.mark.parametrize("status", list(ExecutionStatus))
def test_only_successful_completed_suites_verify(status):
    result = ExecutionResult(status, 0, "", "", 0, tests_run=1, tests_passed=1)
    assert result.verified == (status is ExecutionStatus.COMPLETED)
    assert not replace(result, exit_code=1).verified
    assert not replace(result, tests_passed=0).verified


def test_split_trailer_survives_output_limit():
    out = ReportOutput(4, "run")
    out.append(b"x" * 500 + b"\nru")
    out.append(b"n:3:2\n")
    assert out.finish() == (3, 2)
    assert out.text == "xxxx" and out.truncated


@pytest.fixture
def runner(tmp_path, monkeypatch):
    (tmp_path / "file.py").write_text("pass")
    backend = DockerTestRunner(
        Workspace(tmp_path), SandboxConfig("python", ("file.py",))
    )
    monkeypatch.setattr(
        backend, "_docker_args", lambda: ["docker", "--host", "unix:///local"]
    )
    return backend


def test_remote_context_rejected(runner, monkeypatch):
    control = Mock(return_value="ssh://remote")
    monkeypatch.setattr(runner, "_control", control)
    assert runner.run_tests().status is ExecutionStatus.INFRA_ERROR
    control.assert_called_once()


def test_create_restrictions(runner):
    with create_snapshot(runner.workspace, runner.config) as snapshot:
        args = runner.build_create_args(
            snapshot, runner.container_name(), "sha256:" + "a" * 64
        )
        assert {
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "--user=65534:65534",
            "--memory=256m",
            "--memory-swap=256m",
            "--cpus=1.0",
            "--pids-limit=64",
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=32m",
            "--log-driver=none",
            "--no-healthcheck",
            f"--mount=type=bind,source={snapshot.root.resolve()},target=/workspace,readonly",
        } <= set(args)
        assert "--privileged" not in args


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (KeyboardInterrupt(), ExecutionStatus.CANCELLED),
        (TimeoutError(), ExecutionStatus.TIMED_OUT),
    ],
)
def test_interrupted_run_removes_owned_container(runner, monkeypatch, error, expected):
    monkeypatch.setattr(runner, "check_available", lambda: "sha256:" + "a" * 64)
    control = Mock(return_value="b" * 64)
    monkeypatch.setattr(runner, "_control", control)
    monkeypatch.setattr(runner, "_start_and_capture", Mock(side_effect=error))
    assert runner.run_tests().status is expected
    assert control.call_args.args[0][-4:] == ["rm", "--force", "--volumes", "b" * 64]


def test_cleanup_failure_overrides_pass(runner, monkeypatch):
    monkeypatch.setattr(runner, "check_available", lambda: "sha256:" + "a" * 64)
    state = json.dumps({"Status": "exited", "ExitCode": 0})
    monkeypatch.setattr(
        runner, "_control", Mock(side_effect=["b" * 64, state, SandboxError("offline")])
    )
    monkeypatch.setattr(runner, "_start_and_capture", Mock())
    result = runner.run_tests()
    assert result.status is ExecutionStatus.INFRA_ERROR
    assert "cleanup" in result.stderr
