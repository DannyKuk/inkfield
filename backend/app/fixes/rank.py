"""Bots play a fix round's options, rank them, and re-test the best on fresh seeds."""

import math
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from dataclasses import dataclass, replace
from functools import partial
from multiprocessing.shared_memory import SharedMemory
from typing import Any, Protocol

import numpy as np

from app.bots import PlaytestResult, run
from app.bots.arena import OpenCounts, count_probes, probe_count
from app.bots.playtest import DEFAULT_WORKERS, Pairs, capped_prefix, play_pairs, summarise
from app.fixes.actions import (
    ActionRefused,
    FixAction,
    apply_actions,
    check_round,
    removed_covers,
)
from app.fixes.config import load_config
from app.fixes.cost import change_cost
from app.fixes.near import near_duplicate
from app.fixes.outcome import goal_is_met, goal_misses
from app.fixes.snap import RuleRuns, Snapped, Version, snap
from app.fixes.suggestion import TIERS, Aim
from app.fixes.validate import SpotRefused, check_change, validated
from app.fixes.variants import candidates, variants
from app.layout import Layout
from app.rules.base import RuleResult, check
from app.rules.grid import CELL_M, Grid

_CFG = load_config()["bots"]
ROUNDS_PER_SIDE: int = _CFG["rounds_per_side"]
RETEST_FACTOR: int = _CFG["retest_factor"]
MAX_TICKS_PER_ROUND: int = _CFG["max_ticks_per_round"]
SEED: int = _CFG["seed"]
RETEST_BEST: int = _CFG["retest_best"]
SAME_FAIRNESS_POINTS: float = _CFG["same_fairness_points"]
IMPROVE_POINTS: float = _CFG["improve_points"]
_EPS = 1e-9  # 3 points apart in a share of 0.5 must not miss the band by float noise
_SEED_STEP = 100  # per round, so no two rounds share seeds
_RETEST_OFFSET = 50  # the re-test's seeds differ from the first play's
_MIN_PART = 50  # pairs: a smaller part costs more in its arena than it saves
_ROOM = 1.1  # parts cover this much more than a first play predicts, so a re-test rarely runs on
_LARGE_MAP_CELLS = 100_000  # smaller maps: openness maps and validation are quick in place


class Scored(Protocol):
    misses: int  # failing must rules, plus one for an unfair play
    gap: float
    cost: float


@dataclass(frozen=True)
class Option:
    """One played version of a proposal: `version` 0 is the proposal as made."""

    proposal: int
    version: int
    actions: list[FixAction]
    layout: Layout
    cost: float
    failing: int  # failing must rules
    playtest: PlaytestResult
    rules: list[RuleResult] | None = None  # the rules' results on `layout`, from validation
    snapped: str | None = None  # what code moved off a refused spot, e.g. "2.7 m off cover 1, ..."

    @property
    def gap(self) -> float:
        return gap(self.playtest)

    @property
    def misses(self) -> int:
        return goal_misses(self.failing, self.playtest)


@dataclass(frozen=True)
class BotProgress:
    """Where the bots are: rounds are the phase's, `option` the one being played, or None when
    the options play side by side."""

    phase: str  # "testing" or "retest"
    option: int | None
    options: int
    bot_rounds_done: int
    bot_rounds_total: int


Progress = Callable[[BotProgress], None]


def gap(result: PlaytestResult | dict[str, Any]) -> float:
    """The worst of the three win shares' distance from 50%, in points; no decided round is 50.

    Takes a result or the playtest stage's report of one (a dict with the same share keys)."""
    if isinstance(result, dict):
        shares = (
            result["normal"]["a_win_rate"],
            result["swapped"]["a_win_rate"],
            result["spawn_a_win_rate"],
        )
    else:
        shares = (result.normal.a_win_rate, result.swapped.a_win_rate, result.spawn_a_win_rate)
    return max(50.0 if s is None else abs(s - 0.5) * 100 for s in shares)


def failing_must(results: list[RuleResult]) -> int:
    return sum(r.kind == "must" and not r.passed for r in results)


def rank(options: Sequence[Scored]) -> list:
    """Best first: fewest misses (failing must rules, one more if unfair), then the cheaper of
    the equally fair, then the fairer.

    Within a group of equal misses, options within `SAME_FAIRNESS_POINTS` of the best gap are
    equally fair and go by change cost, then gap; the rest follow by gap."""
    ordered: list = []
    for misses in sorted({o.misses for o in options}):
        group = [o for o in options if o.misses == misses]
        limit = min(o.gap for o in group) + SAME_FAIRNESS_POINTS + _EPS
        level = [o for o in group if o.gap <= limit]
        rest = [o for o in group if o.gap > limit]
        ordered += sorted(level, key=lambda o: (o.cost, o.gap))
        ordered += sorted(rest, key=lambda o: (o.gap, o.cost))
    return ordered


def improves(option: Scored, current_misses: int, current_gap: float) -> bool:
    """Fewer misses than the current map, or as many and clearly fairer."""
    if option.misses != current_misses:
        return option.misses < current_misses
    return option.gap <= current_gap - IMPROVE_POINTS + _EPS


def meets_goal(option: Option) -> bool:
    return goal_is_met(option.failing, option.playtest)


def _play(
    layout_json: str, rounds: int, seed: int, failing: int | None = None
) -> tuple[int, PlaytestResult]:
    """One option's failing must rules (checked here unless given) and playtest, in a pool process.

    Capped at MAX_TICKS_PER_ROUND a round on average, so rounds that time out can't run long."""
    layout = Layout.model_validate_json(layout_json)
    cap = 2 * rounds * MAX_TICKS_PER_ROUND
    if failing is None:
        failing = failing_must(check(layout))
    return failing, run(layout, rounds, seed, workers=1, max_ticks=cap)


Counted = tuple[str, str]  # the map's JSON and the shared memory its openness counts are in
_counts: tuple[Counted, OpenCounts] | None = None  # in a pool process: the round's map's


def _count_part(before_json: str, name: str, first: int, last: int) -> None:
    """Counts some probes' blockers of the map's openness maps into the shared counts."""
    layout = Layout.model_validate_json(before_json)
    part = count_probes(layout, first, last)
    shared = SharedMemory(name, track=False)
    try:
        shape = part.shape[1:]
        counts = np.ndarray((probe_count(shape), *shape), np.int16, buffer=shared.buf)
        counts[first:last] = part
        del counts
    finally:
        shared.close()


def _counted_ok(future: Future) -> bool:
    return future.done() and not future.cancelled() and future.exception() is None


def _counts_for(counted: Counted) -> OpenCounts:
    global _counts
    if _counts is None or _counts[0] != counted:
        before_json, name = counted
        layout = Layout.model_validate_json(before_json)
        shared = SharedMemory(name, track=False)
        try:
            shape = Grid.from_layout(layout).shape
            view = np.ndarray((probe_count(shape), *shape), np.int16, buffer=shared.buf)
            counts = view.copy()
            del view
        finally:
            shared.close()
        _counts = (counted, OpenCounts(layout, counts))
    return _counts[1]


def _play_part(
    layout_json: str,
    rounds: int,
    seed: int,
    part: tuple[int, int, float],
    failing: int | None,
    counted: Counted | None = None,
) -> tuple[int | None, Pairs]:
    """Pairs `start` to `stop` of `_play`'s capped run, stopping at `max_ticks` of their own, in
    a pool process; the first part checks the rules unless the failing count is given. With the
    round's map, the arena counts only the blockers the option changed for its openness map."""
    layout = Layout.model_validate_json(layout_json)
    start, stop, max_ticks = part
    if start == 0 and failing is None:
        failing = failing_must(check(layout))
    counts = _counts_for(counted) if counted else None
    return failing, play_pairs(layout, rounds, seed, start, stop, max_ticks, counts)


def _splits(n: int, workers: int) -> list[int]:
    """Parts per option: idle workers share the options' rounds, one option to a worker."""
    return [1] * n if n >= workers else [workers // n + (i < workers % n) for i in range(n)]


class BotRound:
    """The bots' work for one fix round: `test` the options of each model call, then `retest`.

    Proposals are numbered in the order given over all `test` calls. Options run in parallel
    processes, one option per process, so the result never depends on the worker count."""

    def __init__(
        self,
        before: Layout,
        round_no: int,
        current: PlaytestResult | dict[str, Any],
        before_results: list[RuleResult] | None = None,
        *,
        rounds_per_side: int = ROUNDS_PER_SIDE,
        workers: int | None = None,
        asked: Layout | None = None,
        aim: Aim | None = None,
    ):
        self.before = before
        self.aim = aim  # an extra round's: its keep rule replaces the goal and "improves"
        self.asked = before if asked is None else asked  # where the `outside` questions were asked
        self.round_no = round_no
        self.before_results = before_results if before_results is not None else check(before)
        self.current_misses = goal_misses(failing_must(self.before_results), current)
        self.current_gap = gap(current)
        self.rounds_per_side = rounds_per_side
        self.retest_rounds_per_side = rounds_per_side * RETEST_FACTOR
        self.workers = DEFAULT_WORKERS if workers is None else workers
        self.options: list[Option] = []
        self.proposals = 0
        self.last_refused: list[ActionRefused | None] = []  # per proposal of the latest `test`
        self.repeat_of: dict[int, int] = {}  # a proposal's layout already played: under which
        self._retested: set[int] = set()  # proposals a re-test already played
        self._failing: dict[str, int] = {}  # by layout JSON, from validation: no second check
        self._pairs: dict[str, float] = {}  # by layout JSON: pairs a play needed per round asked
        self._pool: ProcessPoolExecutor | None = None
        self._shared: SharedMemory | None = None  # the workers' openness counts of `before`
        self._counting: list[Future] = []
        self._runs = RuleRuns()  # the rules checks left for the round's snap searches
        cells = math.ceil(before.size_m[0] / CELL_M) * math.ceil(before.size_m[1] / CELL_M)
        self._snaps_off = cells >= _LARGE_MAP_CELLS  # a rules check there can take seconds
        self._large = self.workers > 1 and self._snaps_off

    def __enter__(self) -> BotRound:
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def close(self) -> None:
        if self._pool:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
        if self._shared:
            self._shared.close()
            self._shared.unlink()
            self._shared = None

    def warm(self) -> None:
        """On a large map, the workers share counting its blockers for the openness maps while
        the first model call runs; the first options wait for all the counts."""
        if self._shared or not self._large:
            return
        shape = Grid.from_layout(self.before).shape
        n = probe_count(shape)
        self._shared = SharedMemory(create=True, size=n * shape[0] * shape[1] * 2)
        pool, text = self._start(), self.before.model_dump_json()
        self._counting = [
            pool.submit(_count_part, text, self._shared.name, i * n // k, (i + 1) * n // k)
            for k in [min(n, self.workers)]
            for i in range(k)
        ]

    @property
    def _counted(self) -> Counted | None:
        """The counts for the workers once all are in, else None: options then build their own."""
        done = self._counting and all(_counted_ok(f) for f in self._counting)
        return (self.before.model_dump_json(), self._shared.name) if done else None  # type: ignore[union-attr]

    def _start(self) -> ProcessPoolExecutor:
        if self._pool is None:
            self._pool = ProcessPoolExecutor(self.workers)
        return self._pool

    @property
    def goal_met(self) -> bool:
        return self.goal_met_from(0)

    def goal_met_from(self, proposal: int) -> bool:
        """Did a proposal numbered `proposal` or later meet the goal (an extra round: its keep rule)
        on its first play?"""
        mine = [o for o in self.options if o.proposal >= proposal]
        if self.aim:
            return any(self.tier(o) < TIERS[None] for o in mine)
        return any(meets_goal(o) for o in mine)

    def tier(self, option: Option, retest: bool = False) -> int:
        """An extra round's order: options its keep rule takes that fix rule 8, then that make it
        clearly better, then the rest; 0 for every option of a normal round."""
        if self.aim is None:
            return 0
        rules = check(option.layout) if option.rules is None else option.rules
        judged = self.aim.judge(option.layout, rules, option.failing, option.playtest, retest)
        return TIERS[judged]

    @property
    def _first_seed(self) -> int:
        return SEED + self.round_no * _SEED_STEP

    @property
    def retested(self) -> frozenset[int]:
        """The proposals a re-test played."""
        return frozenset(self._retested)

    @property
    def large_map(self) -> bool:
        """A map where one rules check can take seconds: no snap, validation in the pool."""
        return self._snaps_off

    def test(
        self,
        proposals: list[list[FixAction]],
        on_progress: Progress | None = None,
        exact: bool = False,
    ):
        """Validate, vary and play the proposals; returns each one's refusal, None if it was played.

        A refused proposal is dropped whole, with its variants, unless `snap` moves its refused
        spots to valid ones: then the snapped proposal plays. Layouts already played in this
        round (the same change proposed twice) are not played again. `exact`: code's own
        proposals, played as given, with no variants, no snap and no overlap check."""
        refusals: list[str | None] = []
        errors: list[ActionRefused | None] = []
        todo: list[
            tuple[int, int, list[FixAction], Layout, float, list[RuleResult], str | None]
        ] = []
        played_as = {o.layout.model_dump_json(): o.proposal for o in self.options}
        before, round_no, before_results = self.before, self.round_no, self.before_results
        check = (
            self._checked(proposals, exact)
            if self._large
            else partial(self._check, overlaps=not exact)
        )
        found: list[tuple[list[Version], Snapped | None] | str] = []
        to_snap: dict[int, tuple[list[FixAction], SpotRefused]] = {}
        for k, actions in enumerate(proposals):
            try:
                first, rules = validated(before, round_no, actions, before_results, check)
                if first == before:
                    raise ActionRefused("changes nothing", "no_change", "it would change nothing")
            except SpotRefused as error:
                if not (self._snaps_off or exact):
                    to_snap[k] = (actions, error)
                found.append(str(error))
                errors.append(error)
                continue
            except ActionRefused as error:
                found.append(str(error))
                errors.append(error)
                continue
            vary = [] if exact else variants(before, round_no, actions, before_results, check=check)
            found.append(([(actions, first, rules), *vary], None))
            errors.append(None)
        for k, (got, vary) in self._snaps(to_snap).items():
            if isinstance(got, Snapped):
                found[k] = ([(got.actions, got.layout, got.rules), *vary], got)
                errors[k] = None
        for entry in found:
            number = self.proposals
            self.proposals += 1
            if isinstance(entry, str):
                refusals.append(entry)
                continue
            refusals.append(None)
            versions, moved = entry
            for version, (acts, layout, rules) in enumerate(versions):
                key = layout.model_dump_json()
                if key in played_as:
                    self.repeat_of.setdefault(number, played_as[key])
                else:
                    played_as[key] = number
                    self._failing[key] = failing_must(rules)
                    note = moved.note_for(acts) if moved else None
                    todo.append(
                        (number, version, acts, layout, change_cost(before, acts), rules, note)
                    )
        self.last_refused = errors
        layouts = [t[3] for t in todo]
        played = self._play("testing", layouts, self._first_seed, self.rounds_per_side, on_progress)
        self.options += [
            Option(n, v, acts, layout, cost, failing, result, rules, note)
            for (n, v, acts, layout, cost, rules, note), (failing, result) in zip(
                todo, played, strict=True
            )
        ]
        return refusals

    def _snaps(
        self, refused: dict[int, tuple[list[FixAction], SpotRefused]]
    ) -> dict[int, tuple[Snapped | str, list[Version]]]:
        """Each refused proposal's snap, and its variants that pass the snap's guards."""
        out: dict[int, tuple[Snapped | str, list[Version]]] = {}
        before, round_no, results = self.before, self.round_no, self.before_results
        for k, (acts, err) in refused.items():
            got = snap(before, round_no, acts, err, results, self.asked, self._runs)
            vary = []
            if isinstance(got, Snapped):
                keep = lambda a, r, got=got: got.accepts(before, a, r)  # noqa: E731
                vary = variants(
                    before, round_no, got.actions, results, check=self._check, keep=keep
                )
            out[k] = (got, vary)
        return out

    def _checked(
        self, proposals: list[list[FixAction]], exact: bool = False
    ) -> Callable[..., list[RuleResult]]:
        """Starts the rules check of every version the proposals may play in the pool, and
        returns a `check_change` that reads them; validation then picks the versions as before.

        Some are checked for nothing: variants of a refused proposal, or past the ones kept."""
        pool = self._start()
        futures: dict[tuple[str, frozenset[int]], Future] = {}
        args = (self.before, self.round_no)
        vary = [] if exact else [v for p in proposals for v in candidates(p, self.before)]
        for actions in [*proposals, *vary]:
            try:
                check_round(*args, actions)
                after = apply_actions(*args, actions)
            except Exception:  # validation raises it again where it matters
                continue
            # Two proposals can make the same map but remove different covers: checked apart.
            removed = removed_covers(actions)
            key = (after.model_dump_json(), removed)
            if key not in futures:
                futures[key] = pool.submit(
                    check_change,
                    self.before,
                    after,
                    self.before_results,
                    self.asked,
                    removed,
                    overlaps=not exact,
                )

        def check(before, after, before_results, removed=None) -> list[RuleResult]:
            future = futures.get((after.model_dump_json(), removed))
            if future is None or before is not self.before:
                return self._check(before, after, before_results, removed, overlaps=not exact)
            return future.result()

        return check

    def _check(
        self, before, after, before_results, removed=None, overlaps=True
    ) -> list[RuleResult]:
        return check_change(before, after, before_results, self.asked, removed, overlaps=overlaps)

    def ranked(self) -> list[Option]:
        return sorted(rank(self.options), key=self.tier)  # stable: rank's order within a tier

    def best(self) -> list[Option]:
        """The best version of each proposal not yet re-tested, best first, at most `RETEST_BEST`,
        skipping a proposal near-identical to a better one: its place goes to the next idea."""
        out: list[Option] = []
        seen: set[int] = set(self._retested)
        for option in self.ranked():
            if option.proposal in seen:
                continue
            seen.add(option.proposal)
            if not any(near_duplicate(option.actions, o.actions) for o in out):
                out.append(option)
            if len(out) == RETEST_BEST:
                break
        return out

    def retest(self, on_progress: Progress | None = None) -> list[Option]:
        """Play the best again, fresh seeds and more rounds; cards are those that improve, ranked.

        Each play already runs both arrangements of the sides, so the swapped numbers are fresh
        too. The numbers on the returned options are the re-test's, not the first play's."""
        best = self.best()
        self._retested |= {o.proposal for o in best}
        seed = self._first_seed + _RETEST_OFFSET
        rounds = self.retest_rounds_per_side
        played = self._play("retest", [o.layout for o in best], seed, rounds, on_progress)
        again = [
            replace(o, failing=failing, playtest=result)
            for o, (failing, result) in zip(best, played, strict=True)
        ]
        if self.aim:
            tiers = {id(o): self.tier(o, retest=True) for o in again}
            kept = [o for o in again if tiers[id(o)] < TIERS[None]]
            return sorted(rank(kept), key=lambda o: tiers[id(o)])
        return rank([o for o in again if improves(o, self.current_misses, self.current_gap)])

    def _play(
        self,
        phase: str,
        layouts: list[Layout],
        seed: int,
        rounds: int,
        on_progress: Progress | None,
    ) -> list[tuple[int, PlaytestResult]]:
        n, per_option = len(layouts), 2 * rounds

        def report(done: int) -> None:
            if on_progress:
                option = None if self.workers > 1 else min(done // per_option + 1, n)
                on_progress(BotProgress(phase, option, n, done, n * per_option))

        if not layouts:
            return []
        report(0)
        texts = [lay.model_dump_json() for lay in layouts]
        jobs = [(text, rounds, seed, self._failing.get(text)) for text in texts]
        results: list[tuple[int, PlaytestResult] | None] = [None] * n
        if self.workers <= 1:
            for i, job in enumerate(jobs):
                results[i] = _play(*job)
                report((i + 1) * per_option)
        else:
            self._start()
            for _, i, result in self._play_parts(jobs, layouts, report):
                results[i] = result
        for text, (failing, result) in zip(texts, results, strict=True):  # type: ignore[misc]
            self._failing[text] = failing  # a re-test of the same layout needs no second check
            if result.capped:
                self._pairs[text] = result.rounds / rounds
        return results  # type: ignore[return-value]

    def _play_parts(
        self,
        jobs: list[tuple[str, int, int, int | None]],
        layouts: list[Layout],
        on_games: Callable[[int], None] | None = None,
    ):
        """Yields (options finished, index, result) as options finish; idle workers split an
        option's seeds into consecutive parts, and the result is the one a single play gives.
        `on_games` gets the games played so far, all options together, after each finished part."""
        assert self._pool is not None
        rounds = jobs[0][1]
        cap = 2 * rounds * MAX_TICKS_PER_ROUND
        parts: list[list[Pairs | None]] = []
        ends: list[int] = []  # the last seed the parts cover, per option
        failing: list[int | None] = [None] * len(jobs)
        pending: dict[Future, tuple[int, int, int]] = {}  # option, part, pairs it plays
        played = [0] * len(jobs)  # pairs of finished parts, per option
        whole: set[int] = set()  # options whose result is out
        per_option = 2 * rounds

        def tick() -> None:
            if on_games:
                on_games(
                    sum(
                        per_option if i in whole else 2 * min(n, rounds)
                        for i, n in enumerate(played)
                    )
                )

        # The counting runs first on every worker, so this costs little; a cancelled one never ends.
        wait([f for f in self._counting if not f.cancelled()])
        counted = self._counted

        def submit(i: int, start: int, stop: int, max_ticks: float) -> None:
            text, _, seed, known = jobs[i]
            part = (start, stop, max_ticks)
            future = self._start().submit(_play_part, text, rounds, seed, part, known, counted)
            pending[future] = (i, len(parts[i]), stop - start)
            parts[i].append(None)

        for i, k in enumerate(_splits(len(jobs), self.workers)):
            share = self._pairs.get(jobs[i][0])
            end = rounds if share is None else min(rounds, math.ceil(share * rounds * _ROOM))
            k = max(1, min(k, end // _MIN_PART))
            parts.append([])
            ends.append(end)
            for j in range(k):
                submit(i, end * j // k, end * (j + 1) // k, cap)
        finished = 0
        while pending:
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                i, j, pairs = pending.pop(future)
                got, parts[i][j] = future.result()
                played[i] += pairs
                if j == 0:
                    failing[i] = got
                if any(p is None for p in parts[i]):
                    tick()
                    continue
                normal, swapped, ticks = capped_prefix(parts[i], cap)  # type: ignore[arg-type]
                if ticks < cap and ends[i] < rounds:  # the parts ran out before the cap
                    submit(i, ends[i], rounds, cap - ticks)
                    ends[i] = rounds
                    tick()
                    continue
                finished += 1
                whole.add(i)
                tick()
                result = summarise(layouts[i], jobs[i][2], rounds, normal, swapped)
                yield finished, i, (failing[i], result)
