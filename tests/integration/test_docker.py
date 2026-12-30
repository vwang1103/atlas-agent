"""Opt-in Docker checks with disposable workspaces."""

import os
from unittest.mock import patch

import pytest

from atlas_agent.sandbox.backends.docker import DockerTestRunner
from atlas_agent.sandbox.contracts import (
    ExecutionLimits,
    ExecutionStatus,
    SandboxConfig,
)
from atlas_agent.workspace import Workspace

pytestmark = pytest.mark.docker

ISOLATION = """
        self.assertNotEqual(os.getuid(), 0)
        self.assertFalse(os.path.exists('private'))
        self.assertRaises(OSError, os.open, 'new', os.O_CREAT | os.O_WRONLY)
        import errno, socket
        # UDP connect selects a route without transmitting a datagram.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            with self.assertRaises(OSError) as error:
                sock.connect(('192.0.2.1', 9))
            self.assertEqual(error.exception.errno, errno.ENETUNREACH)
"""


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("self.assertEqual(2 + 3, 5)", (0, 1, 1, True)),
        ("self.fail('intentional')", (1, 1, 0, False)),
        ("self.skipTest('skip')", (0, 1, 0, False)),
        ("", (0, 0, 0, False)),
        ("print('a'*200000); print('b'*200000,file=sys.stderr)", (0, 1, 1, True)),
        (ISOLATION, (0, 1, 1, True)),
        ("time.sleep(15)", None),
    ],
    ids=["pass", "fail", "skip", "empty", "output", "isolation", "timeout"],
)
def test_local_docker(tmp_path, body, expected):
    (tmp_path / "private").touch()
    (tmp_path / "tests").mkdir()
    path = "tests/test_example.py"
    source = f"""import os, sys, time, unittest
class Example(unittest.TestCase):
    def test_example(self):
        {body}
"""
    (tmp_path / path).write_text(source if body else "")
    config = SandboxConfig(
        os.getenv("ATLAS_TEST_IMAGE", "python:3.11-slim"),
        (path,),
        ExecutionLimits(timeout_seconds=10 if expected else 1, max_output_bytes=512),
    )
    runner = DockerTestRunner(Workspace(tmp_path), config)
    name = runner.container_name()
    with patch.object(runner, "container_name", return_value=name):
        result = runner.run_tests()
    assert not runner._control(
        [
            *runner._docker_args(),
            "ps",
            "-aq",
            "--filter",
            f"label=atlas.execution={name}",
        ]
    )
    if expected is None:
        assert result.status is ExecutionStatus.TIMED_OUT
        return
    assert result.status is ExecutionStatus.COMPLETED, result.stderr
    assert (
        result.exit_code,
        result.tests_run,
        result.tests_passed,
        result.verified,
    ) == expected, result.stderr
    if "200000" in body:
        assert result.stdout_truncated and result.stderr_truncated
        assert len(result.stdout) == len(result.stderr) == 512


def test_cancel_running_container(tmp_path, monkeypatch):
    from atlas_agent.sandbox.backends.unittest_report import ReportOutput

    (tmp_path / "tests").mkdir()
    path = "tests/test_cancel.py"
    (tmp_path / path).write_text(
        "import time\nprint('ready', flush=True)\ntime.sleep(15)\n"
    )
    config = SandboxConfig(
        os.getenv("ATLAS_TEST_IMAGE", "python:3.11-slim"),
        (path,),
        ExecutionLimits(timeout_seconds=8),
    )
    runner = DockerTestRunner(Workspace(tmp_path), config)
    name = runner.container_name()
    monkeypatch.setattr(runner, "container_name", lambda: name)

    def interrupt(self, data):
        raise KeyboardInterrupt

    monkeypatch.setattr(ReportOutput, "append", interrupt)
    assert runner.run_tests().status is ExecutionStatus.CANCELLED
    assert not runner._control(
        [
            *runner._docker_args(),
            "ps",
            "-aq",
            "--filter",
            f"label=atlas.execution={name}",
        ]
    )
