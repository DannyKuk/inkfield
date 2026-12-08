import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "env-check.sh"
SECRET = "LEAKSENTINEL"


def run(tmp_path: Path, text: str) -> tuple[int, str]:
    env_file = tmp_path / "fake.env"
    env_file.write_bytes(text.encode())
    done = subprocess.run(
        [str(SCRIPT), str(env_file)], capture_output=True, text=True, timeout=120, check=False
    )
    return done.returncode, done.stdout + done.stderr


def sections(out: str) -> tuple[str, str]:
    unused, missing = out.split("Required keys missing")
    return unused, missing


def test_normal_file_reports_one_unused_and_one_missing(tmp_path: Path) -> None:
    code, out = run(
        tmp_path, f"OLD_SETTING=1\nMODEL_MODE=replay\nOPENROUTER_API_KEY=\n# C={SECRET}\n"
    )
    unused, missing = sections(out)
    assert code == 1
    assert "  OLD_SETTING" in unused and "MODEL_MODE" not in unused
    assert "  OPENROUTER_API_KEY" in missing
    assert SECRET not in out


def test_clean_file_passes(tmp_path: Path) -> None:
    code, out = run(tmp_path, f"OPENROUTER_API_KEY={SECRET}\nFIX_ROUNDS=stub\n")
    assert code == 0 and SECRET not in out
    assert out.count("  none") == 2


@pytest.mark.parametrize(
    "text",
    [
        f'OPENROUTER_API_KEY=x\nNOTE="first line\n{SECRET}=second\nthird {SECRET}"\n',
        f"OPENROUTER_API_KEY=x\nsk-or-v1-{SECRET}==\n",
        f"OPENROUTER_API_KEY=x\nKEY value={SECRET}\n",
        f"OPENROUTER_API_KEY=x\nTWO WORDS={SECRET}\n",
        f"OPENROUTER_API_KEY=x\nNOTE='never closed {SECRET}\nMODEL=a\n",
        f"OPENROUTER_API_KEY=x\n{SECRET * 5}ABCDEFGHIJ=\n",
        f"OPENROUTER_API_KEY=x\nUNUSED_ONE={SECRET}\n",
        f"OPENROUTER_API_KEY=\n{SECRET}abc0123\n",
        f"OPENROUTER_API_KEY=x\nexport {SECRET}\n",
    ],
)
def test_never_prints_value_text(tmp_path: Path, text: str) -> None:
    _, out = run(tmp_path, text)
    assert SECRET not in out


def test_counts_unreadable_lines_without_showing_them(tmp_path: Path) -> None:
    code, out = run(tmp_path, f"OPENROUTER_API_KEY=x\nsk-or-v1-{SECRET}==\nKEY value={SECRET}\n")
    assert code == 1
    assert "2 line(s) could not be read" in out and SECRET not in out


@pytest.mark.parametrize(
    "value", ["", "''", '""', "   # comment", "\r", "'' # note"], ids=lambda v: repr(v)
)
def test_empty_values_count_as_missing(tmp_path: Path, value: str) -> None:
    _, out = run(tmp_path, f"OPENROUTER_API_KEY={value}\n")
    assert "  OPENROUTER_API_KEY" in sections(out)[1]


def test_crlf_file_with_a_value_is_filled(tmp_path: Path) -> None:
    code, out = run(tmp_path, "OPENROUTER_API_KEY=abc\r\nFIX_ROUNDS=stub\r\n")
    assert code == 0, out


def test_names_match_case_insensitively(tmp_path: Path) -> None:
    code, out = run(tmp_path, "openrouter_api_key=abc\nfix_rounds=stub\nMixed_Old=1\n")
    unused, missing = sections(out)
    assert "openrouter_api_key" not in unused and "fix_rounds" not in unused
    assert "  Mixed_Old" in unused
    assert "  none" in missing
    assert code == 1  # only for the unused key
