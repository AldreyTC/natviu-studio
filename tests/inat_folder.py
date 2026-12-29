"""Checks how "Send a folder to iNaturalist" groups photos into observations and remembers the
user's answers, with made-up files (no photo is read, nothing is sent).

    python tests/inat_folder.py
"""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["STUDIO_DATA"] = tempfile.mkdtemp(prefix="studio-data-")

from studio import inat_folder as F  # noqa: E402

SHOTS = {  # name → (time of the day or None, GPS or None)
    "a1.jpg": ("06:10:00", (-23.4336, -45.0838)), "a2.jpg": ("06:10:40", None),
    "b1.jpg": ("07:30:00", None), "b2.JPG": ("07:30:20", None), "c1.jpeg": ("09:00:00", None),
    "z-no-date.jpg": (None, None),
}


def fake_read(p: Path) -> dict:
    t, gps = SHOTS[p.name]
    return dict(when=datetime.fromisoformat(f"2026-12-20T{t}") if t else None, tz="-03:00" if t else "",
                lat=gps[0] if gps else None, lon=gps[1] if gps else None, size=1)


def main() -> int:
    F.read = fake_read
    folder = Path(tempfile.mkdtemp(prefix="studio-photos-"))
    for n in list(SHOTS) + ["notes.txt", ".hidden.jpg"]:
        (folder / n).write_bytes(b"x")
    before = sorted(p.name for p in folder.iterdir())
    p = F.plan(folder)
    got = [o["photos"] for o in p["observations"]]
    want = [["a1.jpg", "a2.jpg"], ["b1.jpg", "b2.JPG"], ["c1.jpeg"], ["z-no-date.jpg"]]
    ok = got == want and p["no_place"] == 3 and p["no_date"] == 1
    first = p["observations"][0]
    ok &= first["ready"] and first["where"]["source"] == "gps" and first["when"] == "2026-12-20T06:10:00-03:00"
    ok &= not any(o["ready"] for o in p["observations"][1:])
    # the user's answers: a place and a day for the folder, one group cut in two, two joined, a species
    F.save(folder, dict(place=dict(name="Ubatuba", lat=-23.43, lon=-45.08, accuracy=3000), date="2026-12-20",
                        photos={"b2.JPG": {"cut": "new"}, "c1.jpeg": {"cut": "join"},
                                "b1.jpg": {"species": "Ramphocelus bresilia", "taxon_id": 9083, "captive": True}}))
    p = F.plan(folder)
    got = [o["photos"] for o in p["observations"]]
    ok &= got == [["a1.jpg", "a2.jpg"], ["b1.jpg"], ["b2.JPG", "c1.jpeg"], ["z-no-date.jpg"]]
    ok &= all(o["ready"] for o in p["observations"]) and p["no_place"] == 0 and p["no_date"] == 0
    b = p["observations"][1]
    ok &= b["species"] == "Ramphocelus bresilia" and b["taxon_id"] == 9083 and b["captive"] and b["where"]["source"] == "typed"
    ok &= p["observations"][3]["when"] == "2026-12-20"
    # already sent by hand: never offered again; nothing was written beside the photos
    ok &= F.mark_sent(folder, ["b1.jpg"]) == 1 and F.plan(folder)["observations"][1]["sent"]
    ok &= sorted(x.name for x in folder.iterdir()) == before
    for bad in (dict(place=dict(lat=123, lon=0)), dict(date="20/12/2026")):
        try:
            F.save(folder, bad)
            ok = False
        except (KeyError, TypeError, ValueError):
            pass
    # eBird and WikiAves: only a species named by the user, never captive; eBird also needs the checklist
    from studio import publish as P
    ids = [o["id"] for o in F.plan(folder)["observations"]]
    ok &= F.approve(folder, "ebird", ids) == 0 and F.approve(folder, "wikiaves", ids) == 0      # b1 is captive, the rest has no name
    F.save(folder, dict(photos={"a1.jpg": {"species": "Turdus rufiventris", "common": "Rufous-bellied Thrush"}}))
    a = F.plan(folder)["observations"][0]
    ok &= a["sites"]["ebird"]["why"] == "checklist" and a["sites"]["wikiaves"]["why"] == ""
    ok &= F.plan(folder)["observations"][1]["sites"]["wikiaves"]["why"] == "captive"
    ok &= F.plan(folder)["observations"][2]["sites"]["wikiaves"]["why"] == "species"
    ok &= F.approve(folder, "ebird", ids) == 0
    F.save(folder, dict(checklist="https://ebird.org/checklist/S123456789?x=1"))
    ok &= F.plan(folder)["checklist"] == "S123456789"
    ok &= F.approve(folder, "ebird", ids) == 2 and F.approve(folder, "ebird", ids) == 0         # never queued twice
    q = P.queue()
    ok &= [(i["site"], i["name"], i["target"], i["species"], i["sci"]) for i in q] == [
        ("ebird", "a1.jpg", "S123456789", "Rufous-bellied Thrush", "Turdus rufiventris"),
        ("ebird", "a2.jpg", "S123456789", "Rufous-bellied Thrush", "Turdus rufiventris")]
    F.site_done(q[0], "S123456789")                         # what the extension reports
    x = F.plan(folder)["observations"][0]["sites"]["ebird"]
    ok &= x["sent"] == 1 and x["queued"] == 1 and len(P.queue()) == 1
    ok &= F.site_drop(folder, "ebird") == 1 and not P.queue()
    ok &= F.approve(folder, "ebird", ids) == 1              # only the photo not there yet
    ok &= F.approve(folder, "wikiaves", ids) == 2 and P.wikiaves_today()["waiting"] == 2
    F.site_done(next(i for i in P.queue() if i["site"] == "wikiaves"))
    ok &= P.wikiaves_today()["sent"] == 1                   # counts in the day's limit
    ok &= F.site_mark(folder, "wikiaves", ids[:1]) == 1
    ok &= sorted(x.name for x in folder.iterdir()) == before
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
