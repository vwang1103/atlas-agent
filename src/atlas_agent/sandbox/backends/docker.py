import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from atlas_agent.sandbox.contracts import SandboxConfig, SandboxError
from atlas_agent.sandbox.snapshot import WorkspaceSnapshot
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
    def _inspect(args: list[str]) -> str:
        env = os.environ.copy()
        for key in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY"):
            env.pop(key, None)
        try:
            result = subprocess.run(
                args,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            )
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise SandboxError(
                "Docker inspection failed. Check context, daemon and local image."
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
        endpoint = self._inspect(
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
        image_id = self._inspect(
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
            "--env=PYTHONPATH=/workspace:/workspace/src",
            "--entrypoint=python",
            image_id,
            "-B",
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-v",
        ]
