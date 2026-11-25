"""Run a Blender script headless (`--background`, no UI) with a timeout.

No shell: the command is an argument list. Blender runs in its own process group so a timeout
kills Blender and anything it spawned. Output goes to temp files, only the last
`MAX_OUTPUT_BYTES` of each stream are kept, and the run fails if a stream exceeds
`MAX_OUTPUT_DISK_BYTES` on disk.

`run_blender` is synchronous; `run_blender_async` runs it in a worker thread for the server
(cancelling it kills Blender).
"""

import asyncio
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from app.settings import get_settings

MAX_OUTPUT_BYTES = 64 * 1024
MAX_OUTPUT_DISK_BYTES = 50 * 1024 * 1024  # a run is killed if one stream grows past this
_POLL_S = 0.1
_TAIL_IN_ERROR = 2000  # characters of stderr shown in a BlenderFailed message


class BlenderError(Exception):
    """Base class for everything the runner raises."""


class BlenderNotFound(BlenderError):
    pass


class BlenderTimeout(BlenderError):
    def __init__(self, timeout_s: float, stdout: str = "", stderr: str = ""):
        super().__init__(f"Blender did not finish within {timeout_s:g} s and was killed.")
        self.timeout_s = timeout_s
        self.stdout = stdout
        self.stderr = stderr


class BlenderOutputTooLarge(BlenderError):
    pass


class BlenderCancelled(BlenderError):
    pass


class BlenderFailed(BlenderError):
    def __init__(self, returncode: int, stdout: str, stderr: str):
        tail = (stderr.strip() or stdout.strip())[-_TAIL_IN_ERROR:]
        super().__init__(f"Blender exited with code {returncode}.\n{tail}")
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


@dataclass(frozen=True)
class BlenderResult:
    returncode: int
    stdout: str
    stderr: str


def _resolve(candidate: Path | str) -> str | None:
    """Executable for a name, file, directory or macOS .app bundle; None if not found."""
    p = Path(candidate)
    if p.is_dir():
        for inner in (p / "Contents" / "MacOS" / "Blender", p / "blender", p / "Blender"):
            if inner.is_file() and os.access(inner, os.X_OK):
                return str(inner)
        return None
    return shutil.which(candidate)


def find_blender() -> str:
    """Path to the Blender executable: BLENDER_PATH if set, else `blender` on PATH.

    BLENDER_PATH may be the executable, or a folder / macOS .app bundle containing it.
    """
    configured = get_settings().blender_path
    if configured is not None:
        found = _resolve(configured)
        if found:
            return found
        raise BlenderNotFound(
            f"Blender not found at BLENDER_PATH={configured}. Point it at the Blender "
            "executable (on macOS: /Applications/Blender.app/Contents/MacOS/Blender), "
            "or unset it to use `blender` from PATH."
        )
    found = shutil.which("blender")
    if found:
        return found
    raise BlenderNotFound(
        "Blender not found. Install it (https://www.blender.org/download/), put `blender` on "
        "PATH, or set BLENDER_PATH in .env to the Blender executable."
    )


def _tail(f, limit: int = MAX_OUTPUT_BYTES) -> str:
    f.flush()
    size = f.seek(0, os.SEEK_END)
    f.seek(max(0, size - limit))
    return f.read().decode("utf-8", errors="replace")


def _size(f) -> int:
    return os.fstat(f.fileno()).st_size


def _kill_group(proc: subprocess.Popen) -> None:
    if proc.returncode is not None:  # already reaped: its group id may belong to someone else
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:  # already gone, or a zombie group leader (PermissionError on macOS)
        pass
    try:
        proc.kill()
    except OSError:
        pass
    proc.wait()


def run_blender(
    script: Path,
    args: list[str] | None = None,
    timeout_s: float = 120.0,
    cwd: Path | None = None,
    _cancel: threading.Event | None = None,
) -> BlenderResult:
    """Run `blender --background --factory-startup --python <script> -- <args>`.

    Raises BlenderNotFound, BlenderTimeout, BlenderOutputTooLarge or BlenderFailed (non-zero
    exit, which includes a Python error in the script thanks to --python-exit-code 1).
    """
    exe = find_blender()
    if cwd is not None and not Path(cwd).is_dir():
        raise BlenderError(f"Working directory does not exist: {cwd}")
    cmd = [
        exe,
        "--background",
        "--factory-startup",
        "--python-exit-code",
        "1",
        "--python",
        str(script),
        "--",
        *(args or []),
    ]
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                cwd=cwd,
                start_new_session=True,  # own process group, so a kill reaches children too
            )
        except OSError as e:  # missing file, not executable, exec format error
            raise BlenderNotFound(
                f"Could not start Blender at {exe} (is BLENDER_PATH a real Blender?): {e}"
            ) from e
        deadline = time.monotonic() + timeout_s
        try:
            while True:
                try:
                    proc.wait(timeout=min(_POLL_S, max(0.0, deadline - time.monotonic())))
                    break
                except subprocess.TimeoutExpired:
                    pass
                if _cancel is not None and _cancel.is_set():
                    _kill_group(proc)
                    raise BlenderCancelled("Blender run was cancelled.")
                if _size(out) > MAX_OUTPUT_DISK_BYTES or _size(err) > MAX_OUTPUT_DISK_BYTES:
                    _kill_group(proc)
                    raise BlenderOutputTooLarge(
                        f"Blender wrote more than {MAX_OUTPUT_DISK_BYTES // 2**20} MB of output "
                        "and was killed."
                    )
                if time.monotonic() >= deadline:
                    _kill_group(proc)
                    raise BlenderTimeout(timeout_s, _tail(out), _tail(err))
        except BaseException:
            _kill_group(proc)  # returns at once if the run already killed and reaped it
            raise
        result = BlenderResult(proc.returncode, _tail(out), _tail(err))
    if result.returncode != 0:
        raise BlenderFailed(result.returncode, result.stdout, result.stderr)
    return result


async def run_blender_async(
    script: Path,
    args: list[str] | None = None,
    timeout_s: float = 120.0,
    cwd: Path | None = None,
) -> BlenderResult:
    """Same as run_blender, without blocking the event loop. Cancelling kills Blender."""
    cancel = threading.Event()
    task = asyncio.ensure_future(
        asyncio.to_thread(run_blender, script, args, timeout_s, cwd, cancel)
    )
    # asyncio.wait, not `await task`: cancelling us must not cancel the worker task, or we would
    # return while Blender still runs (the thread only stops when it sees `cancel`).
    try:
        await asyncio.wait({task})
    except asyncio.CancelledError:
        cancel.set()
        while not task.done():  # thread notices within ~0.1 s, kills Blender, and returns
            try:
                await asyncio.wait({task})
            except asyncio.CancelledError:
                pass  # cancelled again: keep waiting until Blender is dead
        if not task.cancelled():  # e.g. loop shutdown cancels every task
            task.exception()  # mark BlenderCancelled as retrieved: no "never retrieved" log
        raise
    return task.result()
