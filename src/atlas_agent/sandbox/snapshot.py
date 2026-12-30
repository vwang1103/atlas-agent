"""Create bounded, disposable workspace snapshots."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from atlas_agent.sandbox.contracts import SandboxConfig, SandboxError
from atlas_agent.workspace import Workspace


@dataclass(frozen=True)
class WorkspaceSnapshot:
    """Manifest of a temporary execution workspace."""

    root: Path
    files: tuple[str, ...]
    total_bytes: int


def _build_snapshot(
    workspace: Workspace,
    destination: Path,
    config: SandboxConfig,
) -> WorkspaceSnapshot:
    """Copy approved files into an empty snapshot directory."""
    limits = config.limits

    total_bytes = 0
    copied_files: list[str] = []
    seen: set[Path] = set()

    if len(config.files) > limits.max_snapshot_files:
        raise SandboxError("Snapshot file count exceeds limit")

    for requested_path in config.files:
        source = workspace.resolve_file(requested_path)
        relative = source.relative_to(workspace.root)
        if relative in seen:
            raise SandboxError(f"Duplicate snapshot path: {relative}")

        seen.add(relative)

        data = workspace.read_file(requested_path).encode("utf-8")
        total_bytes += len(data)

        if total_bytes > limits.max_snapshot_bytes:
            raise SandboxError("Snapshot size limit exceeded")

        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)

        with target.open("xb") as file:
            file.write(data)

        target.chmod(0o444)
        copied_files.append(relative.as_posix())

    # Allow the future non-root container user to traverse directories.
    for directory in destination.rglob("*"):
        if directory.is_dir():
            directory.chmod(0o755)

    destination.chmod(0o755)

    return WorkspaceSnapshot(
        root=destination,
        files=tuple(copied_files),
        total_bytes=total_bytes,
    )


@contextmanager
def create_snapshot(
    workspace: Workspace,
    config: SandboxConfig,
) -> Generator[WorkspaceSnapshot]:
    """Create a temporary snapshot and clean it up after use."""
    with TemporaryDirectory(prefix="atlas-snapshot-") as temporary:
        destination = Path(temporary) / "workspace"

        try:
            destination.mkdir()
            snapshot = _build_snapshot(
                workspace,
                destination,
                config,
            )
        except (OSError, ValueError) as exc:
            raise SandboxError(f"Failed to create workspace snapshot: {exc}") from exc

        yield snapshot
