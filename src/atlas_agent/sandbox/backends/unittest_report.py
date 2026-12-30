"""Small in-container unittest driver and bounded result trailer decoder."""

import re

from atlas_agent.sandbox.output import BoundedOutput

# Import the standard library before exposing project modules. The report
# describes cooperative test suites, not an attestation against malicious code.
DRIVER = r"""
import os
import sys
import unittest

class CountingResult(unittest.TextTestResult):
    passed = 0

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed += 1

tag = sys.argv.pop()
sys.path[:0] = ["/workspace", "/workspace/src"]
suite = unittest.defaultTestLoader.discover("tests")
result = unittest.TextTestRunner(verbosity=2, resultclass=CountingResult).run(suite)
sys.stdout.flush()
os.write(1, f"\n{tag}:{result.testsRun}:{result.passed}\n".encode())
sys.exit(0 if result.wasSuccessful() else 1)
"""


class ReportOutput(BoundedOutput):
    """Hold back only the last 128 bytes so truncation cannot lose the report."""

    def __init__(self, limit: int, tag: str):
        super().__init__(limit)
        self._tag = tag.encode()
        self._tail = b""

    def append(self, data: bytes) -> None:
        combined = self._tail + data
        super().append(combined[:-128])
        self._tail = combined[-128:]

    def finish(self) -> tuple[int | None, int | None]:
        match = re.search(
            rb"\n" + re.escape(self._tag) + rb":([0-9]{1,12}):([0-9]{1,12})\n\Z",
            self._tail,
        )
        super().append(self._tail[: match.start()] if match else self._tail)
        self._tail = b""
        if match:
            return int(match[1]), int(match[2])
        return None, None
