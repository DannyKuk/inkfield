"""Writes the sanity tests' mirrored map and its planted copy (only B covered) as layout files: sanity_maps.py <dir>."""

import sys
from pathlib import Path

from tests.test_bots_sanity import only_b_has_cover
from tests.test_bots_sim import mirrored

out = Path(sys.argv[1])
(out / "mirrored.layout.json").write_text(mirrored().model_dump_json())
(out / "planted-only-b-covered.layout.json").write_text(only_b_has_cover().model_dump_json())
