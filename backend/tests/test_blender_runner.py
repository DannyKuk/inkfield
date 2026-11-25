"""Blender runner tests: fake executables for the error paths, one real-Blender run."""

import asyncio
import os
import shutil
import time
from pathlib import Path

import pytest

from app.scene.runner import (
    BlenderFailed,
    BlenderNotFound,
    BlenderTimeout,
    find_blender,
    run_blender,
    run_blender_async,
)
from app.settings import get_settings


def _fake(tmp_path: Path, body: str) -> Path:
    exe = tmp_path / "fake-blender"
    exe.write_text(f"#!/bin/sh\n{body}\n")
    exe.chmod(0o755)
    return exe


@pytest.fixture
def use_blender(monkeypatch):
    def _use(path: Path | None):
        if path:
            monkeypatch.setenv("BLENDER_PATH", str(path))
        else:
            monkeypatch.delenv("BLENDER_PATH", raising=False)
        get_settings.cache_clear()

    yield _use
    get_settings.cache_clear()


def test_missing_blender_path_names_both_options(use_blender, monkeypatch, tmp_path):
    use_blender(None)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(BlenderNotFound, match="BLENDER_PATH") as e:
        find_blender()
    assert "PATH" in str(e.value)


def test_bad_blender_path(use_blender, tmp_path):
    use_blender(tmp_path / "nope")
    with pytest.raises(BlenderNotFound, match="BLENDER_PATH"):
        run_blender(tmp_path / "s.py")


def test_success_passes_arguments_and_captures_output(use_blender, tmp_path):
    use_blender(_fake(tmp_path, 'echo "args: $@"; echo oops >&2'))
    r = run_blender(tmp_path / "s.py", ["--out", "x y"])
    assert r.returncode == 0
    assert "--background" in r.stdout and "--factory-startup" in r.stdout
    assert "-- --out x y" in r.stdout
    assert "oops" in r.stderr


def test_failure_reports_exit_code_and_stderr_tail(use_blender, tmp_path):
    use_blender(_fake(tmp_path, "echo 'Traceback: boom' >&2; exit 3"))
    with pytest.raises(BlenderFailed, match="code 3") as e:
        run_blender(tmp_path / "s.py")
    assert "boom" in str(e.value)
    assert e.value.returncode == 3


def test_timeout_kills_the_whole_process_group(use_blender, tmp_path):
    pidfile = tmp_path / "child.pid"
    use_blender(_fake(tmp_path, f"sleep 30 &\necho $! > {pidfile}\nwait"))
    start = time.monotonic()
    with pytest.raises(BlenderTimeout, match="killed"):
        run_blender(tmp_path / "s.py", timeout_s=1)
    assert time.monotonic() - start < 10
    child = int(pidfile.read_text())
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(child, 0)


def test_output_is_bounded(use_blender, tmp_path):
    use_blender(_fake(tmp_path, "head -c 500000 /dev/zero | tr '\\0' x"))
    r = run_blender(tmp_path / "s.py")
    assert len(r.stdout) <= 64 * 1024


def test_async_variant(use_blender, tmp_path):
    use_blender(_fake(tmp_path, "echo hi"))
    r = asyncio.run(run_blender_async(tmp_path / "s.py"))
    assert "hi" in r.stdout


@pytest.mark.blender
def test_real_blender_runs_a_script(use_blender, tmp_path):
    use_blender(get_settings().blender_path)  # keep configured path, if any
    if not (get_settings().blender_path or shutil.which("blender")):
        pytest.skip("Blender not found (set BLENDER_PATH or put `blender` on PATH)")
    out = tmp_path / "out.txt"
    script = tmp_path / "s.py"
    script.write_text(
        "import sys, bpy\n"
        "path = sys.argv[sys.argv.index('--') + 1]\n"
        "open(path, 'w').write('.'.join(map(str, bpy.app.version)))\n"
    )
    run_blender(script, [str(out)], timeout_s=120)
    assert out.read_text().count(".") == 2

    bad = tmp_path / "bad.py"
    bad.write_text("raise RuntimeError('script error')\n")
    with pytest.raises(BlenderFailed, match="script error"):
        run_blender(bad, timeout_s=120)
