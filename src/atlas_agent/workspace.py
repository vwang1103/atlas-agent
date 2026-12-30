import stat
from pathlib import Path


class Workspace:
    MAX_FILE_BYTES = 64 * 1024

    def __init__(self, root: Path):
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("Invalid workspace directory")

    def resolve_file(self, requested_path: str) -> Path:
        """Resolve and validate an existing workspace file."""
        relative = Path(requested_path)

        if relative.is_absolute():
            raise PermissionError("Absolute paths are prohibited")

        if ".." in relative.parts:
            raise PermissionError("Parent traversal prohibited")

        candidate = self.root
        for part in relative.parts:
            if part.startswith("."):
                raise PermissionError("Protected path")

            candidate = candidate / part

            if candidate.is_symlink():
                raise PermissionError("Symbolic links prohibited")

        resolved = candidate.resolve(strict=True)

        if not resolved.is_relative_to(self.root):
            raise PermissionError("Outside workspace")

        info = resolved.stat()

        if not stat.S_ISREG(info.st_mode):
            raise PermissionError("Expected a regular file")

        if info.st_nlink != 1:
            raise PermissionError("Hard-linked file prohibited")

        if info.st_size > self.MAX_FILE_BYTES:
            raise ValueError("File exceeds size limit")

        return resolved

    def read_file(self, path: str) -> str:
        """Read a bounded UTF-8 text file."""
        resolved = self.resolve_file(path)

        with resolved.open("rb") as file:
            data = file.read(self.MAX_FILE_BYTES + 1)

        if len(data) > self.MAX_FILE_BYTES:
            raise ValueError("File exceeds size limit")

        return data.decode("utf-8")

    def edit_file(
        self,
        path: str,
        old_text: str,
        new_text: str,
    ) -> str:
        """Replace exactly one occurrence in an existing UTF-8 file."""
        content = self.read_file(path)

        first = content.find(old_text)
        if not old_text or first == -1 or content.find(old_text, first + 1) != -1:
            raise ValueError("Expected exactly one matching occurrence")

        updated = content.replace(old_text, new_text, 1).encode("utf-8")

        if len(updated) > self.MAX_FILE_BYTES:
            raise ValueError("Updated file exceeds size limit")

        resolved = self.resolve_file(path)
        resolved.write_bytes(updated)

        return "File updated successfully"
