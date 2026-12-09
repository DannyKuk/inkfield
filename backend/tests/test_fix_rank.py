import json
import os
import time
from concurrent.futures import Future, wait
from contextlib import nullcontext
from dataclasses import dataclass, replace
from multiprocessing.shared_memory import SharedMemory
from pathlib import Path

import pytest

from app.bots import run
from app.fixes import cards as cards_module
from app.fixes import rank as rank_module
from app.fixes import round as round_module
from app.fixes import validate as validate_module
from app.fixes.actions import ActionRefused, apply_actions, parse_actions
from app.fixes.rank import BotProgress, BotRound, failing_must, gap, improves, meets_goal, rank
from app.fixes.validate import validated
from app.layout import Layout
from app.rules.base import check

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)
PAPER_CHECK = check(PAPER)


@dataclass(frozen=True)
class Scored:
    name: str
    failing: int
    gap: float
    cost: float

    @property
    def misses(self) -> int:
        # fair is a gap of 5 or less (the band is 45-55%); more than 15 is far and counts twice
        return self.failing + (self.gap > 5) + (self.gap > 15)


def order(*options):
    return [o.name for o in rank(list(options))]


def shown(current: Scored, *options: Scored) -> list[str]:
    """The cards: the options that improve on the current map, best first."""
    kept = [o for o in options if improves(o, current.misses, current.gap)]
    return [o.name for o in rank(kept)]


def test_r1_within_three_points_the_cheaper_option_wins():
    short = Scored("B 6 m", 2, 4, 2.5)
    long = Scored("B 15 m", 2, 2, 4.75)
    assert order(long, short) == ["B 6 m", "B 15 m"]


def test_r2_an_unfair_play_counts_as_one_more_failing_rule():
    p, q = Scored("P", 1, 10, 3), Scored("Q", 2, 1, 1.5)
    assert (p.misses, q.misses) == (2, 2)
    assert order(p, q) == ["Q", "P"]  # as many misses, and Q is fairer
    assert order(Scored("P", 1, 4, 3), q) == ["P", "Q"]  # a fair P has one miss fewer
    assert order(Scored("P", 1, 20, 3), q) == ["Q", "P"]  # far counts two: P has one miss more


def test_r3_more_than_three_points_less_fair_loses_to_a_dearer_option():
    p, q = Scored("P", 2, 2, 3), Scored("Q", 2, 9, 1.5)
    assert order(q, p) == ["P", "Q"]


def test_r4_an_option_must_be_three_points_fairer_to_be_shown():
    option = Scored("option", 2, 3, 1)
    assert not improves(option, current_misses=2, current_gap=5)
    assert improves(option, current_misses=2, current_gap=6)


def test_the_band_is_measured_from_the_best_gap_and_includes_three_points():
    best, edge, past = Scored("best", 1, 2, 9), Scored("edge", 1, 5, 1), Scored("past", 1, 5.5, 0)
    assert order(past, edge, best) == ["edge", "best", "past"]


def test_equally_fair_and_equally_cheap_go_by_the_smaller_gap():
    assert order(Scored("a", 1, 4, 3), Scored("b", 1, 2, 3)) == ["b", "a"]


def test_options_outside_the_band_follow_by_gap_and_groups_by_failing_count():
    options = [
        Scored("two-fair", 2, 0, 1),
        Scored("one-far", 1, 30, 1),
        Scored("one-near", 1, 10, 9),
        Scored("one-best", 1, 5, 2),
    ]
    assert order(*options) == ["one-best", "two-fair", "one-near", "one-far"]


def test_fewer_misses_improves_whatever_the_gap_and_more_never_does():
    assert improves(Scored("x", 0, 14, 1), current_misses=2, current_gap=5)
    assert not improves(Scored("x", 0, 40, 1), current_misses=2, current_gap=5)  # 0 + far
    assert not improves(Scored("x", 1, 14, 1), current_misses=2, current_gap=5)  # 1 + unfair
    assert not improves(Scored("x", 3, 0, 1), current_misses=2, current_gap=40)


# The case table in the fix-rounds decision: (failing must rules, gap in points, cost).


def test_f1_paper_round_3_as_re_tested_keeps_its_order():
    current = Scored("now", 2, 1.7, 0)
    p, q, r = Scored("P", 1, 3.5, 6), Scored("Q", 1, 1.6, 7), Scored("R", 1, 3.9, 10)
    assert shown(current, r, q, p) == ["P", "Q", "R"]


def test_f2_trading_a_must_rule_for_fairness_is_not_shown():
    current = Scored("now", 2, 1.7, 0)
    p, q = Scored("P", 1, 5.9, 6), Scored("Q", 1, 1.6, 7)
    assert shown(current, p, q) == ["Q"]


def test_f3_an_option_that_meets_the_goal_beats_a_cheaper_unfair_one():
    current = Scored("now", 0, 12, 0)
    p, q = Scored("P", 0, 4, 5), Scored("Q", 0, 6.5, 3)
    assert shown(current, q, p) == ["P", "Q"]


def test_f4_two_rules_fixed_at_fairness_cost_rank_after_one_fixed_fairly():
    current = Scored("now", 2, 1, 0)
    p, q = Scored("P", 0, 7, 3), Scored("Q", 1, 1, 3)
    assert shown(current, p, q) == ["Q", "P"]


def test_f5_as_many_misses_go_by_fairness():
    current = Scored("now", 2, 12, 0)
    p, q = Scored("P", 1, 9, 3), Scored("Q", 2, 2, 3)
    assert shown(current, p, q) == ["Q", "P"]


def test_f6_two_must_rules_fixed_outweigh_fairness():
    current = Scored("now", 2, 12, 0)
    p, q = Scored("P", 0, 6.5, 3), Scored("Q", 2, 2, 3)
    assert shown(current, q, p) == ["P", "Q"]


def test_f7_suggest_rules_never_rank():
    current = Scored("now", 0, 8, 0)
    p, q = Scored("P", 0, 2, 4), Scored("Q", 0, 2.5, 5)  # P fails suggest rule 7: not counted
    assert shown(current, q, p) == ["P", "Q"]


# The far-from-fair cases (rows 1 to 10 of the table), through the real rule: Option.misses reads
# goal_misses on a playtest. Each is (failing must rules, gap in points, cost).


def real_option(base, proposal, failing, gap_points, cost):
    share = 0.5 + gap_points / 100
    play = with_shares(base, share, share, share)
    return rank_module.Option(proposal, 0, [], PAPER, cost, failing, play)


def real_shown(base, current, **options):
    """The cards, best first, for the current map (failing, gap) and the named options."""
    now = real_option(base, 0, current[0], current[1], 0)
    made = {n: real_option(base, i, *o) for i, (n, o) in enumerate(options.items())}
    names = {o.proposal: n for n, o in made.items()}
    kept = [o for o in made.values() if improves(o, now.misses, now.gap)]
    return [names[o.proposal] for o in rank(kept)]


def test_far_row_1_two_rules_fixed_for_a_far_play_is_no_gain(base):
    option = real_option(base, 0, 3, 27.3, 1.7)
    assert option.misses == 5  # 3 + 2, as many as the current map's 5 + 0
    assert real_shown(base, (5, 0.6), move_a=(3, 27.3, 1.7)) == []


def test_far_row_2_fairer_option_first_when_both_miss_four(base):
    p, q = real_option(base, 0, 2, 32.5, 5.1), real_option(base, 1, 3, 9.3, 5.6)
    assert (p.misses, q.misses) == (4, 4)
    assert real_shown(base, (3, 27.4), P=(2, 32.5, 5.1), Q=(3, 9.3, 5.6)) == ["Q", "P"]


def test_far_row_3_far_to_far_still_improves_on_fewer_misses(base):
    # a limit of the rule: far on one side to far on the other counts the same
    assert real_shown(base, (3, 27.4), P=(2, 32.5, 5.1)) == ["P"]


def test_far_row_4_unfair_but_not_far_still_counts_one(base):
    assert real_option(base, 0, 0, 8, 2).misses == 1
    assert real_shown(base, (1, 0), fixes_rule_3=(0, 8, 2)) == []


def test_far_row_5_three_rules_for_a_far_play_still_shown_after_fewer_misses(base):
    options = {"fixes 3": (1, 25, 3), "fixes 2": (2, 4, 3)}
    assert [real_option(base, 0, *o[:2], 0).misses for o in options.values()] == [3, 2]
    assert real_shown(base, (4, 0), **options) == ["fixes 2", "fixes 3"]


def test_far_row_6_far_to_less_far_with_three_points_gained_is_shown(base):
    assert real_option(base, 0, 0, 36.4, 0).misses == real_option(base, 0, 0, 31.4, 0).misses == 2
    assert real_shown(base, (0, 36.4), B=(0, 31.4, 1)) == ["B"]
    assert real_shown(base, (0, 36.4), B=(0, 34.4, 1)) == []  # under 3 points fairer


def test_far_row_7_far_toward_fair_improves(base):
    assert real_option(base, 0, 0, 22.8, 0).misses == 2  # far
    assert real_option(base, 0, 0, 6.0, 0).misses == 1  # unfair, no longer far
    assert real_shown(base, (0, 22.8), B_up=(0, 6.0, 1)) == ["B_up"]


def test_far_row_9_suggest_rules_never_count_and_a_far_play_is_not_shown_for_them(base):
    # the option fixes only suggest rule 7: no failing must rule, and a far play of 18 points
    assert real_shown(base, (0, 0), fixes_suggest_7=(0, 18, 1)) == []


def test_ranking_keeps_the_input_order_for_ties():
    assert order(Scored("a", 1, 2, 3), Scored("b", 1, 2, 3)) == ["a", "b"]


@pytest.fixture(scope="module")
def base():
    return run(PAPER, rounds=10, seed=0, workers=1)


def with_shares(base, normal, swapped, pooled):
    return replace(
        base,
        normal=replace(base.normal, a_win_rate=normal),
        swapped=replace(base.swapped, a_win_rate=swapped),
        spawn_a_win_rate=pooled,
    )


def test_gap_is_the_worst_share_in_points(base):
    assert gap(with_shares(base, 0.52, 0.49, 0.505)) == pytest.approx(2)
    assert gap(with_shares(base, 0.5, 0.5, 0.5)) == 0
    assert gap(with_shares(base, 0.5, 0.35, 0.5)) == pytest.approx(15)


def test_gap_reads_the_playtest_stages_report_too(base):
    report = base.to_dict() | {"spawn_a_win_rate": 0.58}
    assert gap(report) == pytest.approx(max(gap(base), 8))


def test_a_share_with_no_decided_round_is_the_worst_gap(base):
    assert gap(with_shares(base, 0.5, None, 0.5)) == 50


def test_failing_must_rules_ignore_suggest_rules():
    assert failing_must(PAPER_CHECK) == 5


def move_b(to):
    return parse_actions(1, [{"action": "move_spawn", "spawn": "b", "to": to}])


FOUR = [move_b(p) for p in ([52.7, 18.7], [52.7, 20.7], [46.7, 16.7], [53.7, 16.7])]


def bot_round(base, **kw):
    kw = {"rounds_per_side": 12, "workers": 1} | kw
    return BotRound(PAPER, 1, base, PAPER_CHECK, **kw)


@pytest.fixture
def fake(base, monkeypatch):
    """Replaces the bots: each call gets the next `(failing, share)` of `script`, or a default."""
    calls: list[tuple[int, int]] = []
    script: list[tuple[int, float]] = []

    def play(layout_json, rounds, seed, failing=None):
        failing, share = script[len(calls)] if len(calls) < len(script) else (3, 0.5)
        calls.append((rounds, seed))
        return failing, with_shares(base, share, share, share)

    monkeypatch.setattr(rank_module, "_play", play)
    return calls, script


def test_options_and_variants_are_played_and_ranked(base):
    with bot_round(base) as bots:
        refusals = bots.test([move_b([52.7, 18.7]), move_b([64.7, 18.7])])
    assert refusals[0] is None and "move" in refusals[1]
    assert {o.proposal for o in bots.options} == {0}
    assert [o.version for o in bots.options] == list(range(len(bots.options)))
    assert len(bots.options) >= 2
    first = bots.options[0]
    assert first.cost == pytest.approx(2.5)
    assert first.failing == 3  # B 6 m right fixes rules 2 and 5
    assert first.playtest.normal.rounds == 12
    assert {o.playtest.normal.rounds for o in bots.options} == {12}


def test_a_proposal_that_changes_nothing_is_refused_and_not_played(base, fake):
    calls, _ = fake
    stay = move_b(list(PAPER.markers.spawn_b))
    same_size = parse_actions(3, [{"action": "resize_cover", "index": 0, "factor": 1.0}])
    with bot_round(base) as bots:
        assert bots.test([stay]) == ["changes nothing"]
    with BotRound(PAPER, 3, base, PAPER_CHECK, rounds_per_side=12, workers=1) as bots:
        assert bots.test([same_size]) == ["changes nothing"]
    assert calls == [] and bots.options == []


def test_an_empty_phase_reports_nothing(base, fake):
    seen: list[BotProgress] = []
    with bot_round(base) as bots:
        assert bots.test([move_b([64.7, 18.7])], seen.append) != [None]  # refused
        assert bots.retest(seen.append) == []
    assert seen == []


def test_a_layout_played_before_is_not_played_again(base, fake):
    calls, _ = fake
    with bot_round(base) as bots:
        bots.test([move_b([52.7, 18.7])])
        count = len(bots.options)
        refusals = bots.test([move_b([52.7, 18.7])])
    assert refusals == [None]
    assert len(bots.options) == len(calls) == count
    assert bots.proposals == 2


def test_the_bots_reuse_the_rules_results_of_validation_and_the_first_play(base, monkeypatch):
    with bot_round(base) as bots:
        monkeypatch.setattr(rank_module, "check", lambda *_: pytest.fail("ran the rules again"))
        bots.test([move_b([52.7, 18.7])])
        again = bots.retest()
        monkeypatch.undo()
        assert len(bots.options) >= 2
        for option in [*bots.options, *again]:
            assert option.failing == failing_must(check(option.layout))


def test_progress_reports_phase_option_and_rounds(base, fake):
    seen: list[BotProgress] = []
    with bot_round(base) as bots:
        bots.test([move_b([52.7, 18.7])], seen.append)
        n = len(bots.options)
        bots.retest(seen.append)
    testing = [p for p in seen if p.phase == "testing"]
    assert [p.bot_rounds_done for p in testing] == [24 * i for i in range(n + 1)]
    assert {p.bot_rounds_total for p in testing} == {24 * n}
    assert [p.option for p in testing] == [min(i + 1, n) for i in range(n + 1)]
    assert {p.options for p in testing} == {n}
    retest = [p for p in seen if p.phase == "retest"]
    assert (retest[0].option, retest[0].options, retest[0].bot_rounds_done) == (1, 1, 0)
    assert retest[-1].bot_rounds_done == retest[-1].bot_rounds_total == 24 * 4


def test_idle_workers_report_each_finished_part_not_only_each_option(base):
    seen: list[BotProgress] = []
    with bot_round(base, rounds_per_side=120, workers=8) as bots:
        bots.test([move_b([52.7, 18.7])], seen.append)
        options = len(bots.options)
    done = [p.bot_rounds_done for p in seen]
    total = 240 * options
    assert done == sorted(done) and done[0] == 0 and done[-1] == total
    assert {p.bot_rounds_total for p in seen} == {total}
    assert len(done) > options + 1  # parts of an option, between its start and its end
    assert all(p.option is None for p in seen)  # side by side: no single option is in play


def test_the_retest_uses_fresh_seeds_and_its_numbers_are_the_cards(base, fake):
    calls, script = fake
    with bot_round(base) as bots:
        bots.test([move_b([52.7, 18.7])])
        tested = len(calls)
        bots.current_misses, bots.current_gap = 99, 99.0  # every option improves on this map
        script[:] = [(3, 0.5)] * tested + [(3, 0.51)]
        cards = bots.retest()
    first_seeds, retest_seeds = {s for _, s in calls[:tested]}, {s for _, s in calls[tested:]}
    assert len(first_seeds) == len(retest_seeds) == 1 and not first_seeds & retest_seeds
    assert first_seeds == {bots._first_seed}
    assert [c.gap for c in cards] == [pytest.approx(1)]  # the retest's 0.51, not the first 0.5


def test_the_retest_plays_four_times_the_rounds_of_the_first_play(base, fake):
    calls, _ = fake
    with bot_round(base) as bots:
        bots.test([move_b([52.7, 18.7])])
        tested = len(calls)
        bots.current_misses, bots.current_gap = 99, 99.0
        bots.retest()
    assert {r for r, _ in calls[:tested]} == {12}
    assert {r for r, _ in calls[tested:]} == {48}


def test_options_play_1000_rounds_per_side_and_the_retest_4000():
    assert rank_module.ROUNDS_PER_SIDE == 1000
    assert rank_module.ROUNDS_PER_SIDE * rank_module.RETEST_FACTOR == 4000


def test_only_options_that_improve_on_the_current_map_are_kept(base, fake):
    calls, script = fake
    with bot_round(base) as bots:
        assert bots.test(FOUR[:3]) == [None, None, None]
        tested = len(calls)
        best = bots.best()
        assert len(best) == 3
        bots.current_misses, bots.current_gap = 5, 4.0  # 5 failing must rules, fair
        # Retest: one rule fewer and fair (kept), one rule fewer but unfair (as many misses, not
        # fairer), as many rules and 4 points fairer (kept).
        script[:] = [(5, 0.5)] * tested + [(4, 0.52), (4, 0.9), (5, 0.5)]
        cards = bots.retest()
    assert len(calls) == tested + 3
    assert [c.proposal for c in cards] == [best[0].proposal, best[2].proposal]


def test_the_cards_follow_the_retest_order_not_the_first_play(base, fake):
    calls, script = fake
    with bot_round(base) as bots:
        bots.test(FOUR[:3])
        tested = len(calls)
        best = bots.best()
        bots.current_misses, bots.current_gap = 99, 99.0  # all three improve
        # First play: all 5 failing, gap 0, so the cheapest leads. Retest: the first-ranked
        # comes out unfair and the last-ranked fairest, in the same failing group.
        script[:] = [(5, 0.5)] * tested + [(5, 0.7), (5, 0.55), (5, 0.51)]
        cards = bots.retest()
    assert [c.proposal for c in cards] == [best[2].proposal, best[1].proposal, best[0].proposal]
    assert [c.gap for c in cards] == [pytest.approx(g) for g in (1, 5, 20)]


def test_the_best_three_proposals_are_retested_with_their_best_version(base, fake):
    with bot_round(base) as bots:
        assert bots.test(FOUR) == [None] * 4
        best = bots.best()
    assert len(best) == 3
    assert len({o.proposal for o in best}) == 3
    ranked = bots.ranked()
    for option in best:
        assert [o for o in ranked if o.proposal == option.proposal][0] is option


def test_a_near_duplicate_proposal_gives_its_retest_place_to_the_next_idea(base, fake):
    near = [FOUR[0], move_b([52.9, 18.9]), FOUR[2], FOUR[3]]
    with bot_round(base) as bots:
        assert bots.test(near) == [None] * 4
        best = bots.best()
    ranked = [o.proposal for o in bots.ranked()]
    kept = [o.proposal for o in best]
    assert len(best) == 3 and {2, 3} <= set(kept)
    assert (0 in kept) != (1 in kept)  # one of the pair, the better ranked
    assert min((0, 1), key=ranked.index) in kept


def test_only_near_duplicates_leave_one_option_never_none(base, fake):
    only = [move_b([52.7 + d, 18.7]) for d in (0.0, 0.3, 0.6)]
    with bot_round(base) as bots:
        bots.test(only)
        best = bots.best()
    assert len(best) == 1 and best[0] is bots.ranked()[0]


def test_case_5_close_in_place_the_one_that_fixes_more_is_kept(base, fake, monkeypatch):
    calls, script = fake
    monkeypatch.setattr(rank_module, "variants", lambda *a, **k: [])
    near = [move_b([52.7, 18.7]), move_b([53.9, 18.7]), FOUR[2]]  # the first two are 1.2 m apart
    script[:] = [(4, 0.5), (2, 0.5), (4, 0.5)]  # the second fails fewer must rules
    with bot_round(base) as bots:
        assert bots.test(near) == [None] * 3
        kept = [o.proposal for o in bots.best()]
    assert kept == [1, 2]  # the better of the pair stays, the other is dropped


def test_case_10_six_shrinks_of_one_cover_leave_one_card(base, fake):
    shrinks = [
        parse_actions(3, [{"action": "resize_cover", "index": 1, "factor": f}])
        for f in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95)
    ]
    with BotRound(PAPER, 3, base, PAPER_CHECK, rounds_per_side=12, workers=1) as bots:
        assert bots.test(shrinks) == [None] * 6
        best = bots.best()
    assert len(best) == 1 and best[0] is bots.ranked()[0]


def test_calls_are_ranked_together(base, fake):
    calls, script = fake
    with bot_round(base) as bots:
        bots.test(FOUR[:1])
        first = len(bots.options)
        script[:] = [(3, 0.5)] * first + [(1, 0.6)]  # the second call's first option: fewer failing
        bots.test(FOUR[1:2])
    assert bots.ranked()[0].proposal == 1
    assert bots.proposals == 2


def test_goal_met_needs_no_failing_must_rule_and_a_fair_playtest(base, fake):
    fair = with_shares(base, 0.5, 0.5, 0.5)
    unfair = with_shares(base, 0.7, 0.5, 0.6)
    with bot_round(base) as bots:
        bots.test(FOUR[:1])
        option = bots.options[0]
    assert not bots.goal_met  # rules still fail on the paper sample
    assert meets_goal(replace(option, failing=0, playtest=fair))
    assert not meets_goal(replace(option, failing=0, playtest=unfair))
    assert not meets_goal(replace(option, failing=1, playtest=fair))


def test_the_worker_count_does_not_change_the_numbers(base):
    with bot_round(base, rounds_per_side=10, workers=1) as one:
        one.test([move_b([52.7, 18.7])])
    with bot_round(base, rounds_per_side=10, workers=2) as two:
        two.test([move_b([52.7, 18.7])])
    assert [(o.failing, o.playtest) for o in one.options] == [
        (o.failing, o.playtest) for o in two.options
    ]


@pytest.mark.parametrize(
    ("ticks", "share"),
    [
        (10, None),  # capped part way, parts over all the seeds
        (10, 0.1),  # capped, the parts cover too few: the rest plays on
        (10, 0.5),  # capped, the parts cover enough
        (10**6, None),  # never capped
    ],
)
def test_an_option_split_over_idle_workers_plays_as_one_worker(base, monkeypatch, ticks, share):
    """Also with the workers' openness counts of the map, as a round on a large map plays."""
    monkeypatch.setattr(rank_module, "MAX_TICKS_PER_ROUND", ticks)
    monkeypatch.setattr(rank_module, "_MIN_PART", 5)
    monkeypatch.setattr(rank_module, "_LARGE_MAP_CELLS", 0)
    layouts = [PAPER, Layout.model_validate(PAPER.model_dump() | {"walls": PAPER.walls[1:]})]
    played = []
    for workers in (1, 3):
        with bot_round(base, rounds_per_side=60, workers=workers) as bots:
            bots.warm()
            for counting in bots._counting:
                counting.result()
            assert (bots._counted is not None) == (workers > 1)
            if share is not None:
                bots._pairs = {lay.model_dump_json(): share for lay in layouts}
            played.append(bots._play("retest", layouts, 7, 60, None))
    assert played[0] == played[1]
    assert {r.capped for _, r in played[0]} == {ticks == 10}


def checked_in_a_worker(before, after, before_results=None, asked=None, removed=None, **kw):
    """`check_change`, refusing to run in the test's own process (the pool's runs it elsewhere)."""
    assert os.getpid() != int(os.environ["CHECKS_STAY_OUT_OF"]), "a check ran in the main process"
    return validate_module.check_change(before, after, before_results, asked, removed, **kw)


def test_on_a_large_map_validation_runs_in_the_pool_with_the_same_outcome(base, monkeypatch):
    """Refusals, versions and their rules as when validated in place; none checked in place."""
    monkeypatch.setattr(rank_module, "_LARGE_MAP_CELLS", 0)
    monkeypatch.setenv("CHECKS_STAY_OUT_OF", str(os.getpid()))
    monkeypatch.setattr(rank_module, "check_change", checked_in_a_worker)

    def move(by):
        return parse_actions(3, [{"action": "move_cover", "index": 0, "by": by}])

    grow = parse_actions(3, [{"action": "resize_cover", "index": 1, "factor": 1.2}])
    proposals = [move([1.0, 0.5]), move([30.0, 0.0]), grow, move([1.0, 0.5])]
    seen = []
    for workers in (2, 1):
        if workers == 1:
            monkeypatch.undo()
        with BotRound(PAPER, 3, base, PAPER_CHECK, rounds_per_side=10, workers=workers) as bots:
            assert bots._large == (workers > 1)
            refusals = bots.test(proposals)
            played = [(o.proposal, o.version, o.actions, o.layout, o.failing) for o in bots.options]
            rules = [[r.to_dict() for r in o.rules] for o in bots.options]
            seen.append((refusals, played, rules))
    assert seen[0] == seen[1]
    assert seen[0][0][0] is None and "moves" in seen[0][0][1] and seen[0][0][3] is None
    assert 0 in {o.proposal for o in bots.options} and len(bots.options) > 3
    for option in bots.options:
        assert option.rules == check(option.layout)


# Two covers 20 m apart: each card leaves one cover at (32, 31), so both make the same map.
TWO_COVERS = Layout.model_validate(
    {
        "version": 1,
        "size_m": [60.0, 40.0],  # move cap 12 m
        "walls": [],
        "covers": [
            {"points": [[x, 30], [x + 2, 30], [x + 2, 32], [x, 32]], "height": "low"}
            for x in (10, 30)
        ],
        "markers": {"spawn_a": [5.0, 20.0], "spawn_b": [55.0, 20.0], "objective": [30.0, 10.0]},
    }
)


def test_in_the_pool_a_map_two_cards_make_is_checked_for_each_cards_own_move(base, monkeypatch):
    monkeypatch.setattr(rank_module, "_LARGE_MAP_CELLS", 0)
    monkeypatch.setenv("CHECKS_STAY_OUT_OF", str(os.getpid()))
    monkeypatch.setattr(rank_module, "check_change", checked_in_a_worker)
    near, far = (
        parse_actions(
            5,
            [
                {"action": "remove_cover", "index": gone},
                {"action": "move_cover", "index": 1 - gone, "by": by},
            ],
        )
        for gone, by in ((0, [1.0, 0.0]), (1, [21.0, 0.0]))
    )
    results = check(TWO_COVERS)
    with BotRound(TWO_COVERS, 5, base, results, workers=2) as bots:
        assert bots._large
        checked = bots._checked([near, far], exact=True)
        after, _ = validated(TWO_COVERS, 5, near, results, checked)
        assert after == apply_actions(TWO_COVERS, 5, far)
        with pytest.raises(ActionRefused, match="cover 0 moves 21 m"):
            validated(TWO_COVERS, 5, far, results, checked)


def test_measured_and_cards_take_the_rules_from_validation(base, monkeypatch):
    with bot_round(base) as bots:
        bots.test([move_b([52.7, 18.7])])
    option = bots.options[0]
    monkeypatch.setattr(cards_module, "check", lambda *_: pytest.fail("ran the rules again"))
    assert round_module._measured(1, option)["check"] == [r.to_dict() for r in option.rules]
    assert cards_module.fixes(option, [2, 5]) == [2, 5]  # B 6 m right fixes rules 2 and 5
    monkeypatch.undo()
    assert cards_module.fixes(replace(option, rules=None), [2, 5]) == [2, 5]


@pytest.mark.parametrize("how", ["closed", "error inside", "closed while counting"])
def test_the_shared_counts_are_removed_when_the_round_closes(base, monkeypatch, how):
    monkeypatch.setattr(rank_module, "_LARGE_MAP_CELLS", 0)
    with pytest.raises(RuntimeError) if how == "error inside" else nullcontext():
        with bot_round(base, workers=2) as bots:
            bots.warm()
            name = bots._shared.name
            if how != "closed while counting":
                wait(bots._counting)
            if how == "error inside":
                raise RuntimeError("the round failed")
    with pytest.raises(FileNotFoundError):
        SharedMemory(name, track=False)


@pytest.mark.parametrize("why", ["failed", "cancelled"])
def test_without_the_counts_options_build_their_own_openness_maps(base, monkeypatch, why):
    monkeypatch.setattr(rank_module, "_LARGE_MAP_CELLS", 0)
    layouts = [PAPER, Layout.model_validate(PAPER.model_dump() | {"walls": PAPER.walls[1:]})]
    with bot_round(base, rounds_per_side=20, workers=1) as one:
        alone = one._play("retest", layouts, 7, 20, None)
    with bot_round(base, rounds_per_side=20, workers=3) as bots:
        bots.warm()
        wait(bots._counting)
        lost = Future()
        if why == "failed":
            lost.set_exception(RuntimeError("counting failed"))
        else:
            lost.cancel()
        bots._counting.append(lost)
        assert bots._counted is None
        assert bots._play("retest", layouts, 7, 20, None) == alone


def test_idle_workers_share_the_options_and_busy_ones_do_not():
    assert rank_module._splits(3, 8) == [3, 3, 2]
    assert rank_module._splits(8, 8) == [1] * 8 and rank_module._splits(15, 8) == [1] * 15


@pytest.mark.skipif(os.environ.get("CI") == "true", reason="timing depends on the machine")
@pytest.mark.budget
@pytest.mark.serial
def test_one_rounds_bot_work_on_the_paper_sample_stays_under_forty_seconds(base):
    """Two calls of 3 proposals with their variants at 1000 rounds per side, 3 re-tests at 4000."""
    spots = ([46.2, 16.2], [47.2, 18.7], [53.2, 22.2]), ([52.7, 16.7], [53.2, 19.7], [45.7, 15.2])
    start = time.perf_counter()
    with BotRound(PAPER, 1, base, PAPER_CHECK) as bots:
        for call in spots:
            assert bots.test([move_b(p) for p in call]) == [None] * 3
        assert len(bots.options) > 20
        bots.retest()
    assert time.perf_counter() - start < 40
