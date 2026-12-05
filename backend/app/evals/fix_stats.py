"""Fix agent comparison statistics: goal-met gap against random with a seeded bootstrap."""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import mean

RESAMPLES = 2000
LEVEL = 0.90
SEED = 696  # per map: SEED + the map's number, so every interval is the same on every run


@dataclass(frozen=True)
class Gap:
    """The arm's goal-met rate minus random's, with the interval of that gap."""

    gap: float
    low: float
    high: float

    @property
    def better(self) -> bool:
        return self.low > 0


def rate(met: Sequence[bool]) -> float:
    return sum(met) / len(met)


def _resampled(met: Sequence[bool], rng: random.Random) -> float:
    return sum(rng.choices(met, k=len(met))) / len(met)


def bootstrap_gap(
    arm: Sequence[bool],
    base: Sequence[bool],
    *,
    seed: int,
    resamples: int = RESAMPLES,
    level: float = LEVEL,
) -> Gap | None:
    """Goal-met rate gap (arm minus base) and its `level` interval, resampling each side's runs
    with replacement; None when either side has no run."""
    if not arm or not base:
        return None
    rng = random.Random(seed)
    gaps = sorted(_resampled(arm, rng) - _resampled(base, rng) for _ in range(resamples))
    tail = (1 - level) / 2
    low = gaps[int(tail * resamples)]
    high = gaps[min(int((1 - tail) * resamples), resamples - 1)]
    return Gap(rate(arm) - rate(base), low, high)


def mean_cost(costs: Sequence[float]) -> float | None:
    """The mean of the runs' change costs; None when no run met the goal."""
    return mean(costs) if costs else None


def pooled_gap(
    arm: Mapping[str, Sequence[bool]],
    base: Mapping[str, Sequence[bool]],
    *,
    seed: int = SEED,
    resamples: int = RESAMPLES,
    level: float = LEVEL,
) -> Gap | None:
    """Goal-met rate over all runs on the maps both sides ran, arm minus base, with a `level`
    interval from resampling each map's runs on each side; None when no map is shared."""
    maps = sorted(m for m in arm if arm[m] and base.get(m))
    if not maps:
        return None
    rng = random.Random(seed)

    def total(sides: Mapping[str, Sequence[bool]], draw: bool) -> float:
        runs = [sides[m] if not draw else rng.choices(sides[m], k=len(sides[m])) for m in maps]
        return sum(sum(r) for r in runs) / sum(len(r) for r in runs)

    gaps = sorted(total(arm, True) - total(base, True) for _ in range(resamples))
    tail = (1 - level) / 2
    low = gaps[int(tail * resamples)]
    high = gaps[min(int((1 - tail) * resamples), resamples - 1)]
    return Gap(total(arm, False) - total(base, False), low, high)


@dataclass(frozen=True)
class SharedCost:
    """Mean change cost of the arm and of base over the maps where both met the goal."""

    arm: float
    base: float
    maps: tuple[str, ...]
    arm_runs: int
    base_runs: int

    @property
    def passed(self) -> bool:
        return self.arm <= self.base


def shared_cost(
    arm: Mapping[str, Sequence[float]], base: Mapping[str, Sequence[float]]
) -> SharedCost | None:
    """Mean cost over goal-met runs, only on maps where both sides met the goal at least once;
    None when there is no such map."""
    maps = tuple(sorted(m for m in arm if arm[m] and base.get(m)))
    if not maps:
        return None
    mine = [c for m in maps for c in arm[m]]
    theirs = [c for m in maps for c in base[m]]
    return SharedCost(mean(mine), mean(theirs), maps, len(mine), len(theirs))
