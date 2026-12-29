"""Checks the place of a day with no eBird checklist: saving it, and the weight its species get.
No model is loaded and nothing is downloaded.

    python tests/identify_region.py
"""
import math
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["STUDIO_DATA"] = tempfile.mkdtemp(prefix="studio-data-")

from studio import identify as I  # noqa: E402


def main() -> int:
    sheet = dict(destination=tempfile.mkdtemp(prefix="studio-work-"))
    day = "2026-12-20"
    ok = I.day_region(sheet, day) == ""
    I.set_day_region(sheet, day, "br-sp")
    ok &= I.day_region(sheet, day) == "BR-SP"
    I.set_day_region(sheet, day, "")
    ok &= I.day_region(sheet, day) == ""
    try:
        I.set_day_region(sheet, day, "../etc")
        ok = False
    except ValueError:
        pass
    species = [dict(code="a"), dict(code="b"), dict(code="c")]
    w = I.region_weights(species, {"a", "c", "zz"}, 5)
    ok &= [round(float(x), 6) for x in w] == [round(math.log(5), 6), 0.0, round(math.log(5), 6)]
    ok &= not I.region_weights(species, set(), 5).any()        # the state's list is not known: nothing changes
    ok &= not I.region_weights(species, {"zz"}, 5).any()
    ok &= not I.region_weights(species, {"a"}, 1).any()        # weight 1 turns the rule off
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
