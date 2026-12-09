"""TEST_SHARD splits the suite over CI jobs: every test in exactly one shard."""

import pytest

from tests.conftest import shard_of


@pytest.mark.parametrize("count", [1, 2, 4, 5])
def test_every_index_is_in_exactly_one_shard(count: int) -> None:
    for index in range(103):
        assert sum(shard_of(index, f"{n}/{count}") for n in range(1, count + 1)) == 1


def test_neighbours_go_to_different_shards() -> None:
    assert [n for n in range(1, 5) if shard_of(6, f"{n}/4")] == [3]
    assert [i for i in range(8) if shard_of(i, "2/4")] == [1, 5]


@pytest.mark.parametrize("shard", ["0/4", "5/4", "x/4", "1"])
def test_a_bad_shard_is_an_error(shard: str) -> None:
    with pytest.raises(ValueError):
        shard_of(0, shard)
