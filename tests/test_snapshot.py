from dataclasses import replace

import pytest

from atlas_agent.sandbox.contracts import SandboxConfig, SandboxError
from atlas_agent.sandbox.snapshot import create_snapshot
from atlas_agent.workspace import Workspace


def test_selective_fresh_snapshots_and_cleanup(tmp_path):
    (tmp_path / "src").mkdir()
    source = tmp_path / "src/demo.py"
    source.write_text("é")
    (tmp_path / "private").touch()
    cfg = SandboxConfig("python", ("src/demo.py",))
    workspace = Workspace(tmp_path)
    with create_snapshot(workspace, cfg) as snapshot:
        assert snapshot.files == cfg.files and snapshot.total_bytes == 2
        assert not (snapshot.root / "private").exists()
        source.write_text("updated")
        assert (snapshot.root / "src/demo.py").read_text() == "é"
    assert not snapshot.root.exists()
    with (
        pytest.raises(RuntimeError, match="caller"),
        create_snapshot(workspace, cfg) as fresh,
    ):
        assert (fresh.root / "src/demo.py").read_text() == "updated"
        raise RuntimeError("caller")
    assert not fresh.root.exists()


@pytest.mark.parametrize("second", ["../outside", ".env", "./first", "large"])
def test_snapshot_rejects_invalid_inputs(tmp_path, second):
    (tmp_path / "first").write_text("a")
    (tmp_path / ".env").touch()
    (tmp_path / "large").write_text("bb")
    cfg = SandboxConfig("python", ("first", second))
    cfg = replace(cfg, limits=replace(cfg.limits, max_snapshot_bytes=2))
    with pytest.raises(SandboxError), create_snapshot(Workspace(tmp_path), cfg):
        pytest.fail("Unexpected snapshot")
