"""scripts/bootstrap.sh in a throwaway repo, with uv/npm/verify.sh replaced by stubs (no network)."""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _stub(path: Path, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def test_bootstrap_without_data_dir_leaves_no_private_catalog(tmp_path):
    repo = tmp_path / "repo"
    for part in ("backend", "frontend", "scripts"):
        (repo / part).mkdir(parents=True)
    shutil.copy2(ROOT / "scripts" / "bootstrap.sh", repo / "scripts" / "bootstrap.sh")
    _stub(repo / "scripts" / "verify.sh", f'touch "{tmp_path}/verified"')
    _stub(tmp_path / "bin" / "uv")
    _stub(tmp_path / "bin" / "npm")
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}"}

    result = subprocess.run(["bash", str(repo / "scripts" / "bootstrap.sh")], env=env, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "verified").is_file()
    # A file at this path is treated as the real course catalog by the app and by the tests.
    assert not (repo / "private_data" / "catalog.db").exists()
