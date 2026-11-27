"""Blender runner tests: fake executables for the error paths, one real-Blender run."""

import asyncio
import os
import subprocess
import time
from pathlib import Path

import pytest

from app.scene import runner
from app.scene.runner import (
    BlenderError,
    BlenderFailed,
    BlenderNotFound,
    BlenderOutputTooLarge,
    BlenderTimeout,
    find_blender,
    run_blender,
    run_blender_async,
)
from app.settings import Settings, get_settings


def _fake(tmp_path: Path, body: str) -> Path:
    exe = tmp_path / "fake-blender"
    exe.write_text(f"#!/bin/sh\n{body}\n")
    exe.chmod(0o755)
    return exe


@pytest.fixture
def use_blender(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)  # never read a real .env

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


@pytest.mark.serial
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


def test_async_variant_raises_runner_errors(use_blender, tmp_path):
    use_blender(_fake(tmp_path, "echo boom >&2; exit 3"))
    with pytest.raises(BlenderFailed, match="boom"):
        asyncio.run(run_blender_async(tmp_path / "s.py"))
    use_blender(_fake(tmp_path, "sleep 30"))
    with pytest.raises(BlenderTimeout):
        asyncio.run(run_blender_async(tmp_path / "s.py", timeout_s=0.5))


@pytest.mark.blender
def test_real_blender_runs_a_script(use_blender, tmp_path):
    use_blender(os.environ.get("BLENDER_PATH") and Path(os.environ["BLENDER_PATH"]))
    try:
        find_blender()
    except BlenderNotFound as e:
        pytest.skip(f"Blender not found: {e}")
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


def test_non_program_blender_path(use_blender, tmp_path):
    bad = tmp_path / "blender"
    bad.write_bytes(b"\x00\x01 not a program")
    bad.chmod(0o755)
    use_blender(bad)
    with pytest.raises(BlenderNotFound, match="Could not start"):
        run_blender(tmp_path / "s.py")


def test_missing_cwd_is_its_own_error(use_blender, tmp_path):
    use_blender(_fake(tmp_path, "echo hi"))
    with pytest.raises(BlenderError, match="Working directory") as e:
        run_blender(tmp_path / "s.py", cwd=tmp_path / "nope")
    assert not isinstance(e.value, BlenderNotFound)


def test_app_bundle_directory_resolves_to_inner_executable(use_blender, tmp_path):
    macos = tmp_path / "Blender.app" / "Contents" / "MacOS"
    macos.mkdir(parents=True)
    exe = macos / "Blender"
    exe.write_text("#!/bin/sh\necho bundle\n")
    exe.chmod(0o755)
    use_blender(tmp_path / "Blender.app")
    assert "bundle" in run_blender(tmp_path / "s.py").stdout


@pytest.mark.serial
def test_cancel_kills_blender_and_child(use_blender, tmp_path):
    pidfile = tmp_path / "child.pid"
    use_blender(_fake(tmp_path, f"sleep 30 &\necho $! > {pidfile}\nwait"))

    async def go():
        task = asyncio.ensure_future(run_blender_async(tmp_path / "s.py", timeout_s=60))
        deadline = time.monotonic() + 20
        while not (pidfile.exists() and pidfile.read_text().strip()):
            assert time.monotonic() < deadline, "fake Blender never wrote the child pid file"
            await asyncio.sleep(0.05)
        child_pid = int(pidfile.read_text())
        start = time.monotonic()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return time.monotonic() - start, child_pid

    elapsed, child_pid = asyncio.run(go())
    assert elapsed < 3
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    with pytest.raises(ProcessLookupError):
        os.kill(child_pid, 0)


def test_cancel_logs_nothing(use_blender, tmp_path):
    use_blender(_fake(tmp_path, "sleep 30"))
    logged = []

    async def go():
        asyncio.get_running_loop().set_exception_handler(lambda loop, ctx: logged.append(ctx))
        task = asyncio.ensure_future(run_blender_async(tmp_path / "s.py", timeout_s=60))
        await asyncio.sleep(0.5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        import gc

        gc.collect()
        await asyncio.sleep(0.1)

    asyncio.run(go())
    assert logged == []


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_output_cap_kills_run_and_child(use_blender, monkeypatch, tmp_path, stream):
    monkeypatch.setattr(runner, "MAX_OUTPUT_DISK_BYTES", 1024 * 1024)
    pidfile = tmp_path / "child.pid"
    redirect = " >&2" if stream == "stderr" else ""
    use_blender(
        _fake(
            tmp_path,
            f"sleep 30 &\necho $! > {pidfile}\nyes x{redirect}",
        )
    )
    with pytest.raises(BlenderOutputTooLarge):
        run_blender(tmp_path / "s.py", timeout_s=30)
    child = int(pidfile.read_text())
    deadline = time.monotonic() + 5
    while not _not_running(child) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _not_running(child)


def _not_running(pid: int) -> bool:
    """True if the process is gone, or a zombie waiting for its new parent to reap it."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    ps = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return ps.stdout.strip()[:1] in ("", "Z")


@pytest.mark.parametrize("cancels", [1, 2])
def test_cancel_returns_only_after_blender_is_dead(use_blender, tmp_path, cancels):
    pids = tmp_path / "pids"
    use_blender(_fake(tmp_path, f"sleep 30 &\necho $$ $! > {pids}.tmp\nmv {pids}.tmp {pids}\nwait"))

    async def go():
        task = asyncio.ensure_future(run_blender_async(tmp_path / "s.py", timeout_s=60))
        for _ in range(100):
            if pids.exists():
                break
            await asyncio.sleep(0.05)
        task.cancel()
        for _ in range(cancels - 1):
            await asyncio.sleep(0)  # let the runner start cleaning up, then cancel again
            task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # Checked at once, no grace period: the runner must have killed and reaped Blender.
        blender, child = map(int, pids.read_text().split())
        with pytest.raises(ProcessLookupError):
            os.kill(blender, 0)
        assert _not_running(child)

    asyncio.run(go())
