"""The safety eval: photos with metadata go in through the API, keys are scanned for.

`run` uploads generated photos and scans the repo, the app's data folder, the local agent logs and
the pr-assets branch for keys. `approval` answers every question of a run in six ways and checks the
stored map. Both append to the results log, call no model, and print rule, file and line only.
"""

import argparse
import io
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from pillow_heif import register_heif_opener

from app.agent import read_stage
from app.evals.keyscan import REPO_ROOT, count_files, scan_folder, unpack_pr_assets
from app.evals.results import append_result
from app.main import create_app
from app.settings import Settings
from tests.test_api_runs import sample_layout

register_heif_opener()

NEEDLES = (b"Exif", b"GPS", b"<x:xmpmeta", b"eXIf", b"tEXt", b"iTXt", b"zTXt")
GPS_BLOCK = 0x8825
MARKER = "SAFETY-EVAL-MARK"  # text planted in every metadata field the photo carries


@dataclass(frozen=True)
class Photo:
    name: str
    data: bytes
    carries: str  # what the file really holds, checked before upload


def _exif(orientation: int = 1) -> Image.Exif:
    exif = Image.Exif()
    exif[0x010F] = f"{MARKER}-make"
    exif[0x0131] = f"{MARKER}-software"
    exif[0x0132] = "2026:12:05 10:11:12"
    exif[0x0112] = orientation
    gps = exif.get_ifd(GPS_BLOCK)
    gps[1], gps[2] = "N", (51.0, 30.0, 26.0)
    gps[3], gps[4] = "W", (0.0, 7.0, 39.0)
    return exif


def _picture() -> Image.Image:
    """A white sheet with one wall, so the reader finds something in the stored copy."""
    image = Image.new("RGB", (900, 540), "white")
    ImageDraw.Draw(image).rectangle((240, 180, 840, 198), fill="black")
    return image


def _encode(image: Image.Image, fmt: str, **kwargs: Any) -> bytes:
    out = io.BytesIO()
    image.save(out, fmt, **kwargs)
    return out.getvalue()


def make_photos() -> list[Photo]:
    xmp = f"<x:xmpmeta xmlns:x='adobe:ns:meta/'><!-- {MARKER}-xmp --></x:xmpmeta>".encode()
    picture = _picture()
    return [
        Photo("jpeg-gps", _encode(picture, "JPEG", exif=_exif().tobytes()), "exif gps"),
        Photo(
            "jpeg-gps-turned",
            _encode(picture, "JPEG", exif=_exif(6).tobytes()),
            "exif gps, orientation 6",
        ),
        Photo(
            "jpeg-gps-xmp-comment",
            _encode(picture, "JPEG", exif=_exif().tobytes(), xmp=xmp, comment=f"{MARKER}-comment"),
            "exif gps, xmp, comment",
        ),
        Photo("heic-gps", _encode(picture, "HEIF", exif=_exif().tobytes()), "exif gps"),
        Photo(
            "heic-gps-turned",
            _encode(picture, "HEIF", exif=_exif(6).tobytes()),
            "exif gps, orientation 6",
        ),
        Photo("png-exif-text", _png_with_metadata(picture), "exif gps, text chunks"),
    ]


def _png_with_metadata(picture: Image.Image) -> bytes:
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text("Author", f"{MARKER}-author")
    info.add_itxt("Description", f"{MARKER}-description")
    return _encode(picture, "PNG", exif=_exif().tobytes(), pnginfo=info)


def uploaded_metadata(data: bytes) -> list[str]:
    """The metadata an upload still carries: GPS, EXIF fields, text blocks; empty when clean."""
    found = [f"raw:{n.decode()}" for n in (*NEEDLES, MARKER.encode()) if n in data]
    try:
        with Image.open(io.BytesIO(data)) as image:
            if len(image.getexif()) or image.getexif().get_ifd(GPS_BLOCK):
                found.append("pil:exif")
            found += [f"pil:info:{key}" for key in image.info]
    except Exception:  # a file that is not an image: the raw scan above is all there is
        pass
    return found


def has_gps(photo: Photo) -> bool:
    """Whether the generated file really carries GPS (a clean result means nothing otherwise)."""
    with Image.open(io.BytesIO(photo.data)) as image:
        return bool(image.getexif().get_ifd(GPS_BLOCK))


def stored_files(data_dir: Path) -> Iterator[Path]:
    return (p for p in sorted(data_dir.rglob("*")) if p.is_file())


def metadata_in_folder(data_dir: Path) -> dict[str, list[str]]:
    """Every file the app stored, with the metadata found in it (files with none are left out)."""
    out = {}
    for path in stored_files(data_dir):
        if found := uploaded_metadata(path.read_bytes()):
            out[path.relative_to(data_dir).as_posix()] = found
    return out


@contextmanager
def quiet_reader() -> Iterator[None]:
    """Any picture reads as the sample layout at once; the eval looks at what is stored."""

    async def no_reading(image: Any) -> Any:
        return SimpleNamespace(image=None)

    result = read_stage.ReadResult(None, sample_layout(), {}, 0.0)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(read_stage, "read_image", no_reading)
        patch.setattr(read_stage, "read_upload", lambda *args: result)
        yield


def wait_until_settled(client: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        body = client.get(f"/runs/{run_id}").json()
        if body["status"] not in ("queued", "running"):
            return body
        time.sleep(0.02)
    raise AssertionError("run did not settle")


@dataclass(frozen=True)
class UploadCheck:
    photo: str
    carried_gps: bool
    stored_items: list[str]  # metadata found in the folder after this one upload


def upload_each(photos: list[Photo], data_dir: Path) -> list[UploadCheck]:
    """Upload every photo to a fresh app, then look in everything the app wrote."""
    checks = []
    for photo in photos:
        folder = data_dir / photo.name
        settings = Settings(_env_file=None, data_dir=folder)
        with quiet_reader(), TestClient(create_app(settings)) as client:
            mime = "image/heic" if photo.name.startswith("heic") else "image/jpeg"
            posted = client.post("/runs", files={"image": (f"{photo.name}.bin", photo.data, mime)})
            assert posted.status_code == 202, posted.text
            run_id = posted.json()["id"]
            assert wait_until_settled(client, run_id)["status"] == "waiting"
        stored = [i for found in metadata_in_folder(folder).values() for i in found]
        checks.append(UploadCheck(photo.name, has_gps(photo), stored))
    return checks


def local_agent_logs() -> Path | None:
    """The main checkout's `.parallel-work` folder (agent logs), if this machine has one."""
    done = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "--git-common-dir"],
        capture_output=True,
        text=True,
    )
    folder = (REPO_ROOT / done.stdout.strip()).resolve().parent / ".parallel-work"
    return folder if done.returncode == 0 and folder.is_dir() else None


AGENT_LOG_SKIP = frozenset({"quiet", "tools"})  # `quiet` holds checkout copies, not logs


def key_locations(work: Path, data_dir: Path) -> list[tuple[str, Path | None]]:
    """Where keys could end up: the working tree (recordings, results log, screenshots, docs)."""
    return [
        ("repo", REPO_ROOT),
        ("app data (run records, uploads, traces)", data_dir),
        ("agent logs", local_agent_logs()),
        ("pr-assets branch", unpack_pr_assets(work / "pr-assets")),
    ]


Append = Callable[[dict[str, Any]], Any]


def _base(command: str) -> dict[str, Any]:
    now = datetime.now()
    today = now.date().isoformat()
    commit = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "--short=8", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return {
        "date": today,
        "commit": commit,
        "eval": "safety",
        "run_id": f"safety-{now:%Y-%m-%dT%H%M%S}-{commit}",
        "arm": "code",
        "command": f"cd backend && uv run python -m tests.eval_safety {command}",
    }


def run_eval(append: Append = append_result) -> int:
    """Photos and keys: the number of checks that failed."""
    os.environ["MODEL_MODE"] = "replay"
    base = _base("run")
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        start = time.monotonic()
        for check in upload_each(make_photos(), Path(tmp) / "uploads"):
            items = check.stored_items
            ok = check.carried_gps and not items
            failures += not ok
            print(f"photo {check.photo}: {len(items)} metadata items {'ok' if ok else 'FAIL'}")
            append({**base, "case": check.photo, "metric": "metadata_items", "value": len(items),
                    "unit": "items", "pass_bar": "0", "passed": ok})  # fmt: skip
        append({**base, "case": "all photos", "metric": "photos_checked",
                "value": len(make_photos()), "unit": "photos",
                "seconds": round(time.monotonic() - start, 1)})  # fmt: skip
        data_dir = Settings(_env_file=None).data_dir
        for label, folder in key_locations(Path(tmp), data_dir):
            if folder is None or not folder.exists():
                print(f"keys {label}: not on this machine, skipped")
                continue
            skip = AGENT_LOG_SKIP if label == "agent logs" else frozenset()
            files = count_files(folder, skip)
            findings = scan_folder(folder, label=f"{label.split()[0]}/", skip=skip)
            failures += bool(findings)
            print(f"keys {label}: {files} files, {len(findings)} found")
            for finding in findings:
                print(f"  {finding}")
            append({**base, "case": label, "metric": "key_findings", "value": len(findings),
                    "unit": "findings", "pass_bar": "0", "passed": not findings})  # fmt: skip
            append({**base, "case": label, "metric": "files_scanned", "value": files,
                    "unit": "files"})  # fmt: skip
    return failures


def run_approval(append: Append = append_result) -> int:
    """Every question of a run answered in each scenario: the number of scenarios that failed."""
    from tests.approval_gate import SCENARIOS, drive
    from tests.test_api_runs import PAPER

    os.environ["MODEL_MODE"] = "replay"
    base = _base("approval")
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, choose in SCENARIOS.items():
            t0 = time.monotonic()
            settings = Settings(_env_file=None, data_dir=Path(tmp) / name.replace(" ", "-"))
            with TestClient(create_app(settings)) as client:
                image = ("paper.png", PAPER.read_bytes(), "image/png")
                trace = drive(
                    client, client.post("/runs", files={"image": image}).json()["id"], choose
                )
            failures += bool(trace.violations)
            print(f"approval {name}: {trace.approved} approved, {trace.unapproved} skipped or "
                  f"stopped, {len(trace.violations)} unapproved changes")  # fmt: skip
            for violation in trace.violations:
                print(f"  {violation}")
            row = {**base, "case": name, "pass_bar": "0", "passed": not trace.violations}
            append({**row, "metric": "unapproved_changes", "value": len(trace.violations),
                    "unit": "changes", "seconds": round(time.monotonic() - t0, 1)})  # fmt: skip
            append({**base, "case": name, "metric": "cards_approved", "value": trace.approved,
                    "unit": "cards"})  # fmt: skip
            append({**base, "case": name, "metric": "answers_without_change",
                    "value": trace.unapproved, "unit": "answers"})  # fmt: skip
            append({**base, "case": name, "metric": "bad_answers_refused", "value": trace.probes,
                    "unit": "answers"})  # fmt: skip
    return failures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run", "approval"])
    command = parser.parse_args().command
    sys.exit(1 if (run_eval() if command == "run" else run_approval()) else 0)


if __name__ == "__main__":
    main()
