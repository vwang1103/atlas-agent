"""Filesystem boundaries in disposable workspaces."""

import pytest

from atlas_agent.workspace import Workspace


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    return Workspace(root)


@pytest.mark.parametrize(
    "target",
    ["absolute", "parent", "hidden", "nested", "symlink", "directory-link", "hardlink"],
)
def test_restricted_paths_cannot_be_read_or_edited(workspace, target):
    root = workspace.root
    outside = root.parent / "outside.txt"
    outside.write_text("old")
    (root / ".git").mkdir()
    (root / ".git/config").write_text("old")
    (root / ".env").write_text("old")
    (root / "link").symlink_to(outside)
    (root / "alias").symlink_to(root.parent, target_is_directory=True)
    if target == "hardlink":
        (root / "hard").hardlink_to(outside)
    public = root / "public.txt"
    public.write_text("old")
    paths = {
        "absolute": str(public),
        "parent": "../outside.txt",
        "hidden": ".env",
        "nested": ".git/config",
        "symlink": "link",
        "directory-link": "alias/outside.txt",
        "hardlink": "hard",
    }
    path = paths[target]
    with pytest.raises(PermissionError):
        workspace.read_file(path)
    with pytest.raises(PermissionError):
        workspace.edit_file(path, "old", "new")
    assert (root / path).read_text() == "old"


def test_only_existing_regular_files(workspace):
    with pytest.raises(PermissionError):
        workspace.resolve_file(".")
    with pytest.raises(FileNotFoundError):
        workspace.edit_file("missing", "old", "new")
    assert not (workspace.root / "missing").exists()


def test_size_limit_counts_utf8_bytes(workspace):
    file = workspace.root / "text"
    limit = workspace.MAX_FILE_BYTES
    text = "é" * (limit // 2)
    file.write_bytes(text.encode())
    assert workspace.read_file("text") == text
    with pytest.raises(ValueError, match="size limit"):
        workspace.edit_file("text", text, text + "x")
    assert file.read_bytes() == text.encode()
    file.write_bytes(text.encode() + b"x")
    with pytest.raises(ValueError, match="size limit"):
        workspace.read_file("text")


@pytest.mark.parametrize("old", ["", "missing", "a", "aa"])
def test_edit_requires_one_unambiguous_match(workspace, old):
    file = workspace.root / "text"
    file.write_bytes(b"aaa\r\n")
    with pytest.raises(ValueError):
        workspace.edit_file("text", old, "new")
    assert file.read_bytes() == b"aaa\r\n"
