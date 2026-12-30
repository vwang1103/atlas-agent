import json
import os
import re
import selectors
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from atlas_agent.sandbox.backends.unittest_report import DRIVER, ReportOutput
from atlas_agent.sandbox.contracts import (
    ExecutionResult,
    ExecutionStatus,
    SandboxConfig,
    SandboxError,
)
from atlas_agent.sandbox.output import BoundedOutput
from atlas_agent.sandbox.snapshot import WorkspaceSnapshot, create_snapshot
from atlas_agent.workspace import Workspace

_IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")


@dataclass(frozen=True)
class DockerConfig:
    """Trusted local context and its expected Unix socket."""

    executable: str = "docker"
    context: str = "desktop-linux"
    socket: Path = Path.home() / ".docker/run/docker.sock"

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", self.context):
            raise ValueError("Invalid Docker context name")
        if not self.socket.is_absolute():
            raise ValueError("Docker socket must be an absolute path")


class DockerTestRunner:
    """Prepare local test containers from trusted application configuration."""

    def __init__(
        self,
        workspace: Workspace,
        config: SandboxConfig,
        docker: DockerConfig = DockerConfig(),
    ):
        self.workspace = workspace
        self.config = config
        self.docker = docker

    @staticmethod
    def _docker_env() -> dict[str, str]:
        env = os.environ.copy()
        for key in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY"):
            env.pop(key, None)
        return env

    def _control(self, args: list[str]) -> str:
        """Bound Docker management calls separately from test execution."""
        try:
            result = subprocess.run(
                args,
                env=self._docker_env(),
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            )
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise SandboxError(
                "Docker management operation failed. Check context, daemon and image."
            ) from exc
        return result.stdout.strip()

    def _docker_args(self) -> list[str]:
        executable = shutil.which(self.docker.executable)
        if executable is None:
            raise SandboxError("Docker CLI not found")
        # Pin operations to the configured local socket even if the context changes.
        return [executable, "--host", f"unix://{self.docker.socket}"]

    def check_available(self) -> str:
        """Verify the local context and resolve a preinstalled image ID."""
        image = self.config.image
        if image.startswith("-") or any(c.isspace() or c == "\x00" for c in image):
            raise SandboxError("Invalid image reference")

        docker = self._docker_args()
        endpoint = self._control(
            [
                docker[0],
                "context",
                "inspect",
                "--format",
                "{{.Endpoints.docker.Host}}",
                self.docker.context,
            ]
        )
        if endpoint != docker[-1]:
            raise SandboxError("Docker context does not use the approved local socket")
        if not self.docker.socket.is_socket():
            raise SandboxError("Local Docker socket unavailable")
        image_id = self._control(
            [*docker, "image", "inspect", "--format", "{{.Id}}", image]
        )
        if not _IMAGE_ID.fullmatch(image_id):
            raise SandboxError("Invalid Docker image ID")
        return image_id

    @staticmethod
    def container_name() -> str:
        return f"atlas-test-{uuid4().hex}"

    def build_create_args(
        self, snapshot: WorkspaceSnapshot, name: str, image_id: str
    ) -> list[str]:
        """Build argv for a live snapshot supplied by create_snapshot()."""
        if not re.fullmatch(r"atlas-test-[0-9a-f]{32}", name):
            raise SandboxError("Invalid container name")
        if not _IMAGE_ID.fullmatch(image_id):
            raise SandboxError("Expected a resolved Docker image ID")

        root = snapshot.root.resolve()
        if (
            not root.is_dir()
            or self.workspace.root.is_relative_to(root)
            or any(c in str(root) for c in ',"\r\n')
        ):
            raise SandboxError("Invalid snapshot mount source")

        limits = self.config.limits
        return [
            *self._docker_args(),
            "create",
            f"--name={name}",
            f"--label=atlas.execution={name}",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "--user=65534:65534",
            f"--memory={limits.memory_mb}m",
            f"--memory-swap={limits.memory_mb}m",
            f"--cpus={limits.cpus}",
            f"--pids-limit={limits.max_processes}",
            f"--tmpfs=/tmp:rw,noexec,nosuid,nodev,size={limits.tmpfs_mb}m",
            "--log-driver=none",
            "--no-healthcheck",
            f"--mount=type=bind,source={root},target=/workspace,readonly",
            "--workdir=/workspace",
            "--entrypoint=python",
            image_id,
            "-I",
            "-B",
            "-c",
            DRIVER,
            name,
        ]

    def _start_and_capture(
        self, container_id: str, stdout: BoundedOutput, stderr: BoundedOutput
    ) -> None:
        """Drain both pipes even after their retention limits are reached."""
        deadline = time.monotonic() + self.config.limits.timeout_seconds
        process = subprocess.Popen(
            [*self._docker_args(), "start", "--attach", container_id],
            env=self._docker_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert process.stdout is not None and process.stderr is not None
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ, stdout)
                selector.register(process.stderr, selectors.EVENT_READ, stderr)
                while selector.get_map():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    for key, _ in selector.select(remaining):
                        chunk = os.read(key.fd, 65536)
                        if chunk:
                            key.data.append(chunk)
                        else:
                            selector.unregister(key.fileobj)
            try:
                process.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError from exc
        finally:
            process.stdout.close()
            process.stderr.close()
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

    def _inspect_state(self, container_id: str) -> tuple[ExecutionStatus, int]:
        raw = self._control(
            [
                *self._docker_args(),
                "container",
                "inspect",
                "--format",
                "{{json .State}}",
                container_id,
            ]
        )
        state = json.loads(raw)
        if not isinstance(state, dict) or state.get("Status") != "exited":
            raise SandboxError("Container did not reach the exited state")
        code = state.get("ExitCode")
        if type(code) is not int:
            raise SandboxError("Missing container exit code")
        if state.get("OOMKilled") is True:
            return ExecutionStatus.RESOURCE_LIMIT, code
        if state.get("Error"):
            raise SandboxError("Container execution failed")
        return ExecutionStatus.COMPLETED, code

    def _cleanup(self, name: str, container_id: str | None) -> None:
        """Recover ownership by unique label if creation was interrupted."""
        try:
            if container_id is None:
                container_id = self._control(
                    [
                        *self._docker_args(),
                        "ps",
                        "--all",
                        "--no-trunc",
                        "--filter",
                        f"label=atlas.execution={name}",
                        "--format",
                        "{{.ID}}",
                    ]
                )
                if not container_id:
                    return
            if not re.fullmatch(r"[0-9a-f]{64}", container_id):
                raise SandboxError("Ambiguous container identity")
            self._control(
                [*self._docker_args(), "rm", "--force", "--volumes", container_id]
            )
        except SandboxError as exc:
            raise SandboxError(
                f"Container cleanup could not be confirmed: {name}"
            ) from exc

    def _execute_snapshot(
        self,
        snapshot: WorkspaceSnapshot,
        image_id: str,
        name: str,
        stdout: BoundedOutput,
        stderr: BoundedOutput,
    ) -> tuple[ExecutionStatus, int]:
        command = self.build_create_args(snapshot, name, image_id)
        container_id = None
        try:
            created = self._control(command)
            if not re.fullmatch(r"[0-9a-f]{64}", created):
                raise SandboxError("Invalid container ID")
            container_id = created
            self._start_and_capture(container_id, stdout, stderr)
            return self._inspect_state(container_id)
        finally:
            self._cleanup(name, container_id)

    def run_tests(self) -> ExecutionResult:
        """Run the fixed suite in a fresh container without a host fallback."""
        started = time.monotonic()
        name = self.container_name()
        stdout = ReportOutput(self.config.limits.max_output_bytes, name)
        stderr = BoundedOutput(self.config.limits.max_output_bytes)
        exit_code = None
        try:
            image_id = self.check_available()
            with create_snapshot(self.workspace, self.config) as snapshot:
                status, exit_code = self._execute_snapshot(
                    snapshot, image_id, name, stdout, stderr
                )
        except TimeoutError:
            status = ExecutionStatus.TIMED_OUT
        except KeyboardInterrupt:
            status = ExecutionStatus.CANCELLED
        except (
            SandboxError,
            OSError,
            subprocess.SubprocessError,
            json.JSONDecodeError,
        ) as exc:
            status = ExecutionStatus.INFRA_ERROR
            stderr = BoundedOutput(self.config.limits.max_output_bytes)
            stderr.append(str(exc).encode("utf-8", errors="replace"))

        tests_run, tests_passed = stdout.finish()
        if status is not ExecutionStatus.COMPLETED:
            tests_run = tests_passed = None
        return ExecutionResult(
            tests_run=tests_run,
            tests_passed=tests_passed,
            status=status,
            exit_code=exit_code,
            stdout=stdout.text,
            stderr=stderr.text,
            duration_seconds=time.monotonic() - started,
            stdout_truncated=stdout.truncated,
            stderr_truncated=stderr.truncated,
        )
