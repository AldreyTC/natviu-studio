from __future__ import annotations
"""`studio ebird-import <sheet> <MyEBirdData.csv>`: splits the "My eBird Data" export by expedition day.

Writes <data>/ebird_checklists/<YYYY-MM-DD>.json (the day's checklists, with time, place, coordinates
and species) and <data>/ebird_places.json (coordinates of each place, to locate photos with GPS).
Read-only on the CSV.
"""
import csv
import json
from collections import defaultdict

import yaml

from .i18n import _
from .itinerary import hour24
from .paths import DATA


def run(sheet_path: str, csv_path: str) -> int:
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    start, end = str(sheet["start"]), str(sheet["end"])
    region = sheet.get("ebird_region", "")
    lists = defaultdict(dict)
    places = {}
    for r in csv.DictReader(open(csv_path, encoding="utf-8-sig")):
        if not (start <= r["Date"] <= end) or (region and r["State/Province"] != region):
            continue
        c = lists[r["Date"]].setdefault(r["Submission ID"], dict(
            subId=r["Submission ID"], region=r["State/Province"], time=hour24(r["Time"]), locId=r["Location ID"], place=r["Location"],
            lat=float(r["Latitude"]), lon=float(r["Longitude"]), protocol=r["Protocol"],
            duration_min=r["Duration (Min)"], species=[]))
        c["species"].append(dict(sci=r["Scientific Name"], name=r["Common Name"], count=r["Count"],
                                 has_media=bool(r["ML Catalog Numbers"])))
        places[r["Location ID"]] = dict(name=r["Location"], lat=float(r["Latitude"]), lon=float(r["Longitude"]))
    out = DATA / "ebird_checklists"
    out.mkdir(parents=True, exist_ok=True)
    for day, cs in sorted(lists.items()):
        cs = sorted(cs.values(), key=lambda x: x["time"])
        (out / f"{day}.json").write_text(json.dumps(dict(
            source="MyEBirdData.csv (the user's own export)", day=day, checklists=cs),
            ensure_ascii=False, indent=1), encoding="utf-8")
        print(_("{day}: {n} checklist(s), {s} species", day=day, n=len(cs),
                s=len({e["sci"] for c in cs for e in c["species"]})))
    (DATA / "ebird_places.json").write_text(json.dumps(places, ensure_ascii=False, indent=1), encoding="utf-8")
    print(_("{n} checklists on {d} days; {p} places", n=sum(len(v) for v in lists.values()), d=len(lists), p=len(places)))
    return 0
