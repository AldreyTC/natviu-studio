"""Checks Organise for an event: the sheet the form saves and the folders of the plan.
No photo is read or moved.

    python tests/organize_event.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["STUDIO_DATA"] = tempfile.mkdtemp(prefix="studio-data-")

from fastapi import HTTPException  # noqa: E402

from studio import organize as O  # noqa: E402
from studio.app import server as S  # noqa: E402


def main() -> int:
    photos, parent = tempfile.mkdtemp(prefix="card-"), tempfile.mkdtemp(prefix="events-")
    body = dict(subject="event", country="Wedding", state="Ana and João", start="2026-12-19", end="2026-12-20",
                parent=parent, photos=[photos],
                itinerary=[dict(date="2026-12-19", segments=[dict(**{"from": "00:00"}, place="")]),
                           dict(date="2026-12-20", segments=[dict(**{"from": "00:00"}, place="Getting ready"),
                                                             dict(**{"from": "16:00"}, place="Ceremony"),
                                                             dict(**{"from": "19:30"}, place="Party")])])
    S.save_expedition(body)
    sheet = S.current_sheet()
    ok = sheet["subject"] == "event" and sheet["expedition"] == "Wedding_Ana-and-Joao_2026-12"
    ok &= [d["date"] for d in sheet["itinerary"]] == ["2026-12-19", "2026-12-20"]      # the empty day is kept

    def line(name, when):
        return dict(path=f"{photos}/{name}", duplicate_of="", datetime=when, source="camera", date_source="exif",
                    kind="raw", camera="A1", xmp="no", xmp_owner="")
    plan = O.build(sheet, [line("a.ARW", "2026-12-19T10:00:00"), line("b.ARW", "2026-12-20T09:00:00"),
                           line("c.ARW", "2026-12-20T16:30:00"), line("d.ARW", "2026-12-20T23:00:00"),
                           line("e.ARW", "2026-12-25T10:00:00")])
    got = [(Path(r["source"]).name, r["folder"], r["action"]) for r in plan]
    ok &= got == [("a.ARW", "Ana-and-Joao_Event_2026-12-19", "move"),
                  ("b.ARW", "Ana-and-Joao_Getting-ready_2026-12-20", "move"),
                  ("c.ARW", "Ana-and-Joao_Ceremony_2026-12-20", "move"),
                  ("d.ARW", "Ana-and-Joao_Party_2026-12-20", "move"),
                  ("e.ARW", "", "review")]
    if not ok:
        print(sheet["expedition"], got)
    try:                                   # an event still needs its name
        S.save_expedition(dict(body, state=""))
        ok = False
    except HTTPException:
        pass
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
