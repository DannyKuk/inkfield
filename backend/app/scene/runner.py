"""Run a Blender script headless (`--background`, no UI) with a timeout.

No shell: the command is an argument list. Blender runs in its own process group so a timeout
kills Blender and anything it spawned. Output goes to temp files and only the last
`MAX_OUTPUT_BYTES` of each stream are kept, so a chatty script cannot fill memory.

`run_blender` is synchronous; `run_blender_async` runs it in a worker thread for the server.
"""

import asyncio
import os
import shutil
import signal
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.settings import get_settings

MAX_OUTPUT_BYTES = 64 * 1024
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


def find_blender() -> str:
    """Path to the Blender executable: BLENDER_PATH if set, else `blender` on PATH."""
    configured = get_settings().blender_path
    if configured is not None:
        found = shutil.which(configured)
        if found:
            return found
        raise BlenderNotFound(
            f"Blender not found at BLENDER_PATH={configured}. "
            "Fix BLENDER_PATH in .env or unset it to use `blender` from PATH."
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


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()


def run_blender(
    script: Path,
    args: list[str] | None = None,
    timeout_s: float = 120.0,
    cwd: Path | None = None,
) -> BlenderResult:
    """Run `blender --background --factory-startup --python <script> -- <args>`.

    Raises BlenderNotFound, BlenderTimeout or BlenderFailed (non-zero exit, which includes a
    Python error in the script thanks to --python-exit-code 1).
    """
    exe = find_blender()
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
                start_new_session=True,  # own process group, so a timeout kills children too
            )
        except FileNotFoundError as e:
            raise BlenderNotFound(f"Could not start Blender at {exe}: {e}") from e
        try:
            proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            _kill_group(proc)
            raise BlenderTimeout(timeout_s, _tail(out), _tail(err)) from None
        except BaseException:
            _kill_group(proc)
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
    """Same as run_blender, without blocking the event loop."""
    return await asyncio.to_thread(run_blender, script, args, timeout_s, cwd)
