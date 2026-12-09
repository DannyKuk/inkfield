"""The tests run numpy without its AVX-512 code, so the rules give the Mac's numbers on a runner."""

import os

from numpy._core._multiarray_umath import __cpu_features__

from tests.conftest import NUMPY_PIN


def test_numpy_runs_without_its_avx512_code():
    assert os.environ["NPY_DISABLE_CPU_FEATURES"] == NUMPY_PIN
    assert not [f for f in NUMPY_PIN.split() if __cpu_features__.get(f)]
