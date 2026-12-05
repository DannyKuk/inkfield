"""Scan folders for keys with gitleaks; findings carry rule, file and line only."""

import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG = REPO_ROOT / ".gitleaks.toml"
SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    ".next",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
}
_ENV_FILE = re.compile(r"\.env(\..*)?$")
LEAK_EXIT = 2  # gitleaks uses 1 for its own errors
_PRINTABLE = re.compile(rb"[\x20-\x7e]{8,}")


@dataclass(frozen=True)
class Finding:
    rule: str
    file: str
    line: int

    def __str__(self) -> str:
        return f"{self.rule}: {self.file}:{self.line}"


def _is_env(path: Path) -> bool:
    return bool(_ENV_FILE.fullmatch(path.name)) and path.name != ".env.example"


def _files(root: Path, skip: frozenset[str] = frozenset()) -> list[Path]:
    return [
        p
        for p in sorted(root.rglob("*"))
        if p.is_file()
        and not p.is_symlink()
        and not (SKIP_DIRS | skip) & set(p.relative_to(root).parts)
        and not _is_env(p)
    ]


def count_files(root: Path, skip: frozenset[str] = frozenset()) -> int:
    return len(_files(root, skip))


def _stage(root: Path, out: Path, skip: frozenset[str]) -> dict[str, str]:
    """Copy each file under a neutral suffix (gitleaks skips some names); return staged -> real."""
    names: dict[str, str] = {}
    for src in _files(root, skip):
        rel = src.relative_to(root)
        data = src.read_bytes()
        staged = rel if rel.name == ".env.example" else rel.with_name(rel.name + ".scan")
        if b"\x00" in data[:8192]:  # binary: a database, an image's text chunks
            data = b"\n".join(_PRINTABLE.findall(data))
        dest = out / staged
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        names[staged.as_posix()] = rel.as_posix()
    return names


def scan_folder(
    root: Path, label: str = "", config: Path = CONFIG, skip: frozenset[str] = frozenset()
) -> list[Finding]:
    """Keys under `root`, never in `.env` files; a binary file's line is in its printable text."""
    with tempfile.TemporaryDirectory() as tmp:
        staged_root, report = Path(tmp) / "staged", Path(tmp) / "report.json"
        staged_root.mkdir()
        names = _stage(root, staged_root, skip)
        command = [
            "gitleaks", "dir", ".", "--config", str(config), "--no-banner",
            "--redact=100", "--log-level", "error", "--report-format", "json",
            "--report-path", str(report), "--exit-code", str(LEAK_EXIT),
        ]  # fmt: skip
        done = subprocess.run(command, capture_output=True, check=False, cwd=staged_root)
        if done.returncode not in (0, LEAK_EXIT) or not report.exists():
            raise RuntimeError(f"gitleaks failed with exit code {done.returncode}")
        found = json.loads(report.read_text())
    findings = []
    for item in found:
        rel = Path(item["File"]).as_posix().removeprefix("./")
        findings.append(Finding(item["RuleID"], label + names.get(rel, rel), item["StartLine"]))
    return findings


def unpack_pr_assets(into: Path) -> Path | None:
    """The `pr-assets` branch unpacked into `into`, or None when the repo has no such branch."""
    repo = ["git", "-C", str(REPO_ROOT)]
    fetched = subprocess.run([*repo, "fetch", "-q", "origin", "pr-assets"], capture_output=True)
    ref = "origin/pr-assets" if fetched.returncode == 0 else "pr-assets"
    archive = subprocess.run([*repo, "archive", ref], capture_output=True)
    if archive.returncode != 0:
        return None
    into.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "-x", "-C", str(into)], input=archive.stdout, check=True)
    return into
