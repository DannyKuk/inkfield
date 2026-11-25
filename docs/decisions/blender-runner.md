# Blender runner

- `backend/app/scene/runner.py`: `run_blender(script, args, timeout_s)` runs `blender --background --factory-startup --python-exit-code 1 --python <script> -- <args>`. Argument list, no shell.
- Blender comes from `BLENDER_PATH`, else `blender` on PATH. Missing: `BlenderNotFound` naming both.
- Timeout kills the whole process group (Blender starts in its own session): `BlenderTimeout`. Non-zero exit, including a Python error in the script: `BlenderFailed` with the exit code and the tail of stderr.
- Output is kept as the last 64 KiB per stream.
- Sync function plus `run_blender_async` (runs it in a worker thread): simple, no second code path. Pipeline code in the server uses the async one.
- Tests: fake executables cover the error paths; the real-Blender test has the `blender` marker and skips when Blender is missing. Deselect with `-m "not blender"`.
