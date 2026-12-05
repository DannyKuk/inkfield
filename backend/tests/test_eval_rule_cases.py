"""The rule-cases eval: every test in the rules' files is placed, and the counts reach the log."""

import ast
from collections import Counter
from pathlib import Path

import pytest

from app.evals.results import validate_result
from tests.eval_rule_cases import BACKEND, Unclassified, classify, files, parse, rows, tally

JUNIT = """<testsuites><testsuite>
<testcase classname="tests.test_rules_objective" name="test_rule4_passes_with_low_cover"/>
<testcase classname="tests.test_rules_objective" name="test_rule4_fails_without_cover">
<failure/></testcase>
<testcase classname="tests.test_rule9_cases" name="test_rule9_case[a-case]"/>
<testcase classname="tests.test_rule9_cases" name="test_rule9_case[b-case]"><failure/></testcase>
<testcase classname="tests.test_rule9_cases" name="test_rule9_case[c-case]"><skipped/></testcase>
<testcase classname="tests.test_rules_geometry" name="test_wall_blocks_sight"/>
<testcase classname="tests.test_rules_duel" name="test_the_case_table[x]"/>
</testsuite></testsuites>"""


def test_the_counts_are_per_rule_and_a_failure_is_not_a_pass(tmp_path: Path) -> None:
    xml = tmp_path / "j.xml"
    xml.write_text(JUNIT)
    counts = tally(parse(xml))
    assert counts[4] == Counter(passed=1, failed=1)
    assert counts[9] == Counter(passed=1, failed=1, skipped=1)
    assert counts[8] == Counter(passed=1)
    assert sum(sum(c.values()) for c in counts.values()) == 6  # the geometry test is no case


def test_rows_are_valid_log_lines_two_per_rule(tmp_path: Path) -> None:
    xml = tmp_path / "j.xml"
    xml.write_text(JUNIT)
    out = rows(tally(parse(xml)), "demo", 1.5, "abc12345")
    assert len(out) == 22
    for row in out:
        validate_result(row)
    by = {(r["case"], r["metric"]): r for r in out}
    assert by["rule-4", "cases_passed"]["value"] == 1 and not by["rule-4", "cases_passed"]["passed"]
    assert by["rule-4", "cases_total"]["value"] == 2
    assert by["rule-8", "cases_passed"]["passed"]
    assert not by["rule-1", "cases_passed"]["passed"]  # no cases at all is not a pass


def test_a_test_nobody_placed_is_refused() -> None:
    with pytest.raises(Unclassified):
        classify("test_rules_timing", "test_something_new")
    assert classify("test_check_bounds", "test_a_full_pool_answers_busy_at_once") is None
    assert classify("test_rules_duel", "test_the_duel_check_is_fast_on_the_samples") is None


def test_every_test_in_the_rules_files_is_placed() -> None:
    for path in files():
        for node in ast.walk(ast.parse((BACKEND / path).read_text())):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                classify(Path(path).stem, node.name)
