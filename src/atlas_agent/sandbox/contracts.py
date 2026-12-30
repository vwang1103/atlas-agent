"""Backend-independent contracts for isolated test execution."""

from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite
from typing import Protocol


class ExecutionStatus(StrEnum):
    COMPLETED = "completed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"
    INFRA_ERROR = "infra_error"
    RESOURCE_LIMIT = "resource_limit"


@dataclass(frozen=True)
class ExecutionLimits:
    """Resource limits per run, with a separate byte budget for each stream."""

    timeout_seconds: float = 30.0
    memory_mb: int = 256
    cpus: float = 1.0
    max_processes: int = 64
    max_output_bytes: int = 16_384
    max_snapshot_bytes: int = 2 * 1024 * 1024
    max_snapshot_files: int = 100
    tmpfs_mb: int = 32

    def __post_init__(self) -> None:
        for name in ("timeout_seconds", "cpus"):
            value = getattr(self, name)
            if type(value) not in (int, float) or value <= 0 or not isfinite(value):
                raise ValueError(f"{name} must be a positive finite number")

        for name in (
            "memory_mb",
            "max_processes",
            "max_output_bytes",
            "max_snapshot_bytes",
            "max_snapshot_files",
            "tmpfs_mb",
        ):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True)
class SandboxConfig:
    """Trusted image, snapshot allowlist and resource limits."""

    image: str
    files: tuple[str, ...]
    limits: ExecutionLimits = field(default_factory=ExecutionLimits)

    def __post_init__(self) -> None:
        if not isinstance(self.image, str) or not self.image.strip():
            raise ValueError("A sandbox image is required")
        if not isinstance(self.limits, ExecutionLimits):
            raise TypeError("Invalid execution limits")
        if not isinstance(self.files, tuple) or not self.files:
            raise ValueError("A non-empty tuple of files is required")
        if len(self.files) > self.limits.max_snapshot_files:
            raise ValueError("Snapshot file count exceeds limit")
        if any(not isinstance(path, str) or not path.strip() for path in self.files):
            raise ValueError("Invalid snapshot file path")
        if len(set(self.files)) != len(self.files):
            raise ValueError("Duplicate snapshot files are prohibited")


@dataclass(frozen=True)
class ExecutionResult:
    """Outcome of one execution, with optional test counts."""

    status: ExecutionStatus
    exit_code: int | None
    stdout: str
    stderr: str
    duration_seconds: float
    stdout_truncated: bool = False
    stderr_truncated: bool = False
    tests_run: int | None = None
    tests_passed: int | None = None

    @property
    def succeeded(self) -> bool:
        return self.status is ExecutionStatus.COMPLETED and self.exit_code == 0

    @property
    def verified(self) -> bool:
        """Require a successful process and at least one confirmed passing test."""
        return (
            self.succeeded
            and self.tests_run is not None
            and self.tests_passed is not None
            and 0 < self.tests_passed <= self.tests_run
        )


class SandboxError(RuntimeError):
    """Sandbox setup or management failed."""


class TestRunner(Protocol):
    """Backend that runs a predefined test suite."""

    def run_tests(self) -> ExecutionResult: ...
