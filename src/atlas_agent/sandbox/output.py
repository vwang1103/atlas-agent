"""Bounded execution output capture."""

from dataclasses import dataclass, field


@dataclass
class BoundedOutput:
    limit: int
    truncated: bool = field(default=False, init=False)
    _buffer: bytearray = field(
        default_factory=bytearray,
        init=False,
        repr=False,
    )

    def __post_init__(self) -> None:
        if self.limit <= 0:
            raise ValueError("Output limit must be positive")

    def append(self, data: bytes) -> None:
        remaining = self.limit - len(self._buffer)
        if remaining > 0:
            self._buffer.extend(data[:remaining])
        if len(data) > remaining:
            self.truncated = True

    @property
    def text(self) -> str:
        return self._buffer.decode("utf-8", errors="replace")
