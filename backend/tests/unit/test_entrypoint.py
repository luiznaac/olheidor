"""The container entrypoint runs migrations before serving and aborts when they fail."""

from __future__ import annotations

import os
import pathlib
import stat
import subprocess

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_ENTRYPOINT = _REPO_ROOT / "deploy" / "entrypoint.sh"


def _stub(bin_dir: pathlib.Path, name: str, body: str) -> None:
    script = bin_dir / name
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_a_failed_migration_aborts_the_container_before_serving(tmp_path: pathlib.Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _stub(bin_dir, "nginx", f"touch {tmp_path / 'nginx-started'}")
    app_marker = tmp_path / "app-started"

    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "PAIR": "1",
        "MIGRATE_CMD": "exit 7",
        "APP_CMD": f"touch {app_marker}",
    }
    result = subprocess.run(["sh", str(_ENTRYPOINT)], env=env, check=False)

    assert result.returncode == 7
    assert not app_marker.exists()
    assert not (tmp_path / "nginx-started").exists()


def test_migration_runs_before_the_app_starts(tmp_path: pathlib.Path) -> None:
    log = tmp_path / "boot.log"
    env = {
        **os.environ,
        "PAIR": "0",
        "MIGRATE_CMD": f"echo migrate >> {log}",
        "APP_CMD": f"echo app >> {log}",
    }

    result = subprocess.run(["sh", str(_ENTRYPOINT)], env=env, check=False)

    assert result.returncode == 0
    assert log.read_text().splitlines() == ["migrate", "app"]
