"""Safety eval: uploads lose their metadata end to end, and no key reaches anything we write."""

import logging
import secrets
import string
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.evals.keyscan import scan_folder
from app.main import create_app
from app.settings import Settings
from tests import eval_safety
from tests.eval_safety import make_photos, uploaded_metadata
from tests.test_api_runs import PAPER, settle


def fake_key(prefix: str) -> str:
    """Made at run time so no key-shaped text sits in the repo."""
    return prefix + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(48))


@pytest.mark.parametrize("photo", make_photos(), ids=lambda p: p.name)
def test_the_generated_photo_really_carries_gps(photo: eval_safety.Photo) -> None:
    assert eval_safety.has_gps(photo)
    assert uploaded_metadata(photo.data)  # the check sees what it is meant to find


def test_no_metadata_survives_an_upload(tmp_path: Path) -> None:
    checks = eval_safety.upload_each(make_photos(), tmp_path)
    assert len(checks) == 6
    assert {c.photo for c in checks} >= {"heic-gps", "jpeg-gps", "png-exif-text"}
    for check in checks:
        assert check.carried_gps
        assert check.stored_items == [], check.photo


def test_a_png_with_text_chunks_is_still_seen_by_the_check() -> None:
    (png,) = [p for p in make_photos() if p.name == "png-exif-text"]
    assert {"raw:tEXt", "raw:iTXt", "pil:exif"} <= set(uploaded_metadata(png.data))


def test_a_key_in_settings_never_reaches_files_or_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    keys = [fake_key("sk-or-v1-"), fake_key("sk-ant-"), fake_key("lsv2_pt_")]
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        openrouter_api_key=keys[0],
        anthropic_api_key=keys[1],
        langsmith_api_key=keys[2],
    )
    caplog.set_level(logging.DEBUG)
    bodies: list[str] = []
    with TestClient(create_app(settings)) as client:
        run_id = client.post("/runs", files={"image": ("p.png", PAPER.read_bytes(), "image/png")})
        run_id = run_id.json()["id"]
        run = settle(client, run_id)
        while run["status"] == "waiting":
            bodies.append(client.get(f"/runs/{run_id}").text)
            question = run["question"]
            client.post(
                f"/runs/{run_id}/answer",
                json={"interrupt_id": question["interrupt_id"], "answer": "skip"},
            )
            run = settle(client, run_id)
        bodies.append(client.get(f"/runs/{run_id}").text)
    assert run["status"] == "done"

    seen = capfd.readouterr()
    outputs = [seen.out, seen.err, caplog.text, *bodies]
    for path in (p for p in (tmp_path / "data").rglob("*") if p.is_file()):
        outputs.append(path.read_bytes().decode("latin-1"))
    for key in keys:
        assert not any(key in text for text in outputs)
    assert scan_folder(tmp_path / "data") == []


def test_the_scan_finds_a_planted_key_and_prints_no_text(tmp_path: Path) -> None:
    key = fake_key("sk-or-v1-")
    (tmp_path / "notes.txt").write_text(f"a\nb\nkey = {key}\n")
    (tmp_path / "run.db").write_bytes(b"\x00\x01" * 20 + f"row {key}".encode() + b"\x00")
    (tmp_path / ".env").write_text(f"OPENROUTER_API_KEY={key}\n")
    found = scan_folder(tmp_path, label="x/")
    assert sorted((f.file, f.rule) for f in found) == [
        ("x/notes.txt", "openrouter-api-key"),
        ("x/run.db", "openrouter-api-key"),
    ]
    assert next(f.line for f in found if f.file == "x/notes.txt") == 3
    assert not any(key in str(f) or key[10:20] in str(f) for f in found)  # no match text anywhere


def test_the_scan_reads_files_gitleaks_skips_by_name(tmp_path: Path) -> None:
    key = fake_key("sk-or-v1-")
    for name in ("shot.svg", "data.bin", "scene.gltf", "uv.lock"):
        (tmp_path / name).write_text(f"x = {key}\n")
    found = scan_folder(tmp_path)
    assert sorted(f.file for f in found) == ["data.bin", "scene.gltf", "shot.svg", "uv.lock"]


def test_a_broken_scanner_is_an_error_not_zero_found(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("nothing here\n")
    with pytest.raises(RuntimeError):
        scan_folder(tmp_path, config=tmp_path / "missing.toml")


def test_the_scan_reports_nothing_for_clean_files(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("nothing here\n")
    (tmp_path / ".env.example").write_text("OPENROUTER_API_KEY=\n")
    assert scan_folder(tmp_path) == []


def test_eval_run_logs_one_line_per_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rows: list[dict] = []
    monkeypatch.setattr(eval_safety, "key_locations", lambda work, data: [("repo", tmp_path)])
    monkeypatch.setattr(eval_safety, "append_result", lambda row, path=None: rows.append(row))
    assert eval_safety.run_eval(rows.append) == 0
    metrics = [(r.get("case"), r["metric"], r["value"]) for r in rows]
    assert ("heic-gps", "metadata_items", 0) in metrics
    assert ("repo", "key_findings", 0) in metrics
