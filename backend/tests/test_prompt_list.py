from scripts.make_prompt_list import NOT_FOUND, OUT, load_all, render, used_by


def test_prompt_list_is_up_to_date() -> None:
    assert OUT.read_text(encoding="utf-8") == render(), (
        "docs/prompts.md is out of date: cd backend && uv run python -m scripts.make_prompt_list"
    )


def test_every_prompt_has_a_purpose() -> None:
    assert [p.name for p in load_all() if not p.purpose] == []


def test_every_prompt_is_found_somewhere() -> None:
    assert [p.name for p in load_all() if used_by(p.name) == NOT_FOUND] == []
