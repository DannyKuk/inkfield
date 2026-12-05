"""The rule-cases eval: every test in the rules' files is placed, and the counts reach the log."""

import ast
from collections import Counter
from pathlib import Path

import pytest

from app.evals.results import validate_result
from tests.eval_rule_cases import (
    BACKEND,
    Unclassified,
    classify,
    collection_errors,
    failure_row,
    files,
    judge,
    parse,
    rows,
    tally,
)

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


def test_a_sight_test_that_checks_real_answers_counts_for_each_rule_it_runs(tmp_path: Path) -> None:
    flush = "test_rules_2_and_5_read_a_flush_marker_as_one_a_millimetre_off"
    noise = "test_sight_rules_are_the_same_after_float_noise"
    assert classify("test_rules_sight_flush", flush) == (2, 5)
    assert classify("test_rules_sight_noise", noise) == (2, 3, 5)
    assert classify("test_rules_sight_noise", "test_a_line_along_a_walls_face") == ()
    xml = tmp_path / "j.xml"
    xml.write_text(
        f"""<testsuites><testsuite>
<testcase classname="tests.test_rules_sight_flush" name="{flush}"/>
<testcase classname="tests.test_rules_sight_noise" name="{noise}[random-251-]"/>
<testcase classname="tests.test_rules_sight_noise" name="test_a_line_along_a_walls_face[1]"/>
</testsuite></testsuites>"""
    )
    counts = tally(parse(xml))
    assert [counts[n]["passed"] for n in (2, 3, 5)] == [2, 1, 2]
    assert sum(sum(c.values()) for c in counts.values()) == 5


COLLECTION_ERROR = """<testsuites><testsuite>
<testcase classname="tests.test_rules_objective" name="test_rule4_passes_with_low_cover"/>
<testcase classname="" name="tests.test_rules_shape"><error message="boom"/></testcase>
</testsuite></testsuites>"""


def test_a_file_that_fails_to_import_is_a_logged_failed_run(tmp_path: Path) -> None:
    xml = tmp_path / "j.xml"
    xml.write_text(COLLECTION_ERROR)
    assert collection_errors(xml) == ["tests.test_rules_shape"]
    assert len(parse(xml)) == 1  # the error entry is no test, and classify is not asked about it
    counts, why = judge(1, xml)
    assert counts is None and "collection error in tests.test_rules_shape" in why
    row = failure_row("demo", 2.0, "abc12345", why)
    assert validate_result(row)["metric"] == "run_failed"
    assert row["passed"] is False


def test_an_exit_code_other_than_0_or_1_or_no_report_is_a_failed_run(tmp_path: Path) -> None:
    xml = tmp_path / "j.xml"
    assert judge(0, xml) == (None, "pytest wrote no report")
    xml.write_text(JUNIT)
    assert judge(2, xml) == (None, "pytest exit code 2")
    assert judge(5, xml)[0] is None
    assert judge(1, xml)[0] is not None  # failing tests are the normal case here
    assert judge(0, xml)[0] is not None


def test_a_test_nobody_placed_is_refused() -> None:
    with pytest.raises(Unclassified):
        classify("test_rules_timing", "test_something_new")
    assert classify("test_check_bounds", "test_a_full_pool_answers_busy_at_once") == ()
    assert classify("test_rules_duel", "test_the_duel_check_is_fast_on_the_samples") == ()


def test_every_test_in_the_rules_files_is_placed() -> None:
    for path in files():
        for node in ast.walk(ast.parse((BACKEND / path).read_text())):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                classify(Path(path).stem, node.name)
