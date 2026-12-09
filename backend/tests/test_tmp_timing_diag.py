"""TEMP: the live-editing check's time against the reference on the runner, loaded and alone."""

import json
import os
from pathlib import Path

import pytest

from app.rules.base import check
from tests.test_rules_check import SAMPLES, sample
from tests.timing import best_cpu_seconds, reference_seconds


def _cpu() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return "unknown"


PIN_VARIANTS = {
    "default": None,
    "avx512_names": "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL "
    "AVX512_ICL AVX512_SPR",
    "skx_up": "AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL AVX512_SPR",
    "x86_v4": "X86_V4",
    "v4_icl_spr": "X86_V4 AVX512_ICL AVX512_SPR",
    "v3_up": "X86_V3 X86_V4 AVX512_ICL AVX512_SPR",
}


def test_tmp_pin_variants():
    import subprocess
    import sys

    import numpy as np
    from numpy._core._multiarray_umath import __cpu_dispatch__, __cpu_features__

    out = os.environ.get("REPLAY_MISS_DIR")
    if not out:
        return
    results = {
        "cpu": _cpu(),
        "numpy": np.__version__,
        "features": __cpu_features__,
        "dispatch": list(__cpu_dispatch__),
        "variants": {},
    }
    backend = Path(__file__).resolve().parents[1]
    for name, value in PIN_VARIANTS.items():
        env = {k: v for k, v in os.environ.items() if k != "NPY_DISABLE_CPU_FEATURES"}
        if value:
            env["NPY_DISABLE_CPU_FEATURES"] = value
        done = subprocess.run(
            [sys.executable, "-m", "tests.tmp_mirror_lengths"],
            cwd=backend,
            env=env,
            capture_output=True,
            text=True,
        )
        results["variants"][name] = {
            "code": done.returncode,
            "stdout": done.stdout,
            "stderr": done.stderr[-3000:],
        }
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / f"pins-{os.getpid()}.json").write_text(json.dumps(results, indent=1))


def test_tmp_raw_mirror_lengths():
    import numpy as np

    from app.layout import Layout
    from app.rules.base import RuleContext
    from app.rules.rays import Scene, longest_line
    from app.rules.rule_sightlines import map_bounds, sample_points

    out = os.environ.get("REPLAY_MISS_DIR")
    if not out:
        return
    fixtures = Path(__file__).parent / "fixtures"
    rows = []
    for name in [
        "planted-no-cover-a.layout.json",
        "eval_maps/06-no-cover-a.layout.json",
        "eval_edge/hard-spawns-close.layout.json",
    ]:
        lay = Layout.model_validate_json((fixtures / name).read_text())
        ctx = RuleContext(lay)
        scene, seen = Scene(lay, map_bounds(ctx)), set()
        for route_name, route in ctx.main_routes.items():
            spots = sample_points(route, ctx.section("sightlines")["sample_every_m"])
            fresh = [tuple(p) for p in spots.tolist() if tuple(p) not in seen]
            seen.update(fresh)
            found = longest_line(scene, np.array(fresh).reshape(-1, 2))
            rows.append(
                {
                    "map": name,
                    "route": route_name,
                    "length": repr(found[0]),
                    "start": found[1],
                    "end": found[2],
                }
            )
    Path(out).mkdir(parents=True, exist_ok=True)
    info = {
        "cpu": _cpu(),
        "flags": [
            f
            for f in ("avx512f", "avx2")
            if f in (Path("/proc/cpuinfo").read_text() if Path("/proc/cpuinfo").exists() else "")
        ],
        "numpy": np.__version__,
        "rows": rows,
    }
    (Path(out) / f"mirror-{os.getpid()}.json").write_text(json.dumps(info, indent=1))


def _log(kind: str, name: str, seconds: float, ref: float) -> None:
    out = os.environ.get("REPLAY_MISS_DIR")
    if not out:
        return
    Path(out).mkdir(parents=True, exist_ok=True)
    line = {
        "kind": kind,
        "name": name,
        "ms": seconds * 1000,
        "ref_ms": ref * 1000,
        "ratio": seconds / ref,
        "worker": os.environ.get("PYTEST_XDIST_WORKER"),
        "cpu": _cpu(),
    }
    with open(Path(out) / f"timing-{os.getpid()}.jsonl", "a") as f:
        f.write(json.dumps(line) + "\n")


@pytest.mark.parametrize("rep", range(8))
@pytest.mark.parametrize("name", SAMPLES)
def test_tmp_timing_loaded(name, rep):
    ref = reference_seconds()
    seconds, _ = best_cpu_seconds(check, lambda: sample(name))
    _log("loaded", name, seconds, ref)


@pytest.mark.serial
@pytest.mark.parametrize("name", SAMPLES)
def test_tmp_timing_alone(name):
    for _ in range(8):
        ref = reference_seconds()
        seconds, _ = best_cpu_seconds(check, lambda: sample(name))
        _log("alone", name, seconds, ref)
