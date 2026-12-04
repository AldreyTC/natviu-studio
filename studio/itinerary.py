"""Builds the expedition itinerary from the eBird export (`MyEBirdData.csv`). Read-only.

Maintainer's decision (2026-12-04): the user types the itinerary in the interface or imports the
eBird export, giving a start and an end date. Each eBird checklist becomes a segment of the day,
from the time it started. The day folder takes the place with the most checklist time.

    python -m studio itinerary MyEBirdData.csv --start 2026-09-03 --end 2026-09-12
"""
import csv
import re
from collections import Counter, defaultdict
from datetime import datetime

from .i18n import _
from .organize import clean


def hour24(t: str) -> str:
    for fmt in ("%I:%M %p", "%H:%M"):
        try:
            return datetime.strptime(t.strip(), fmt).strftime("%H:%M")
        except ValueError:
            pass
    return ""


def short_name(place: str, words: int = 4) -> str:
    """'Park X--Trail Y (-6.1, -50.1)' becomes 'Park-X-Trail-Y'. Fit for folders and files."""
    s = re.sub(r"\(.*?\)|-?\d+[.,]\d+", " ", place)       # drop coordinates and parentheses
    s = re.sub(r"--+|[,;/]", " ", s)
    return clean("-".join(s.split()[:words])) or "Place"


def read_checklists(csv_path: str, start: str, end: str) -> dict:
    """The user's checklists between the dates: {date: [checklist, ...]} with time, place and duration."""
    lists = defaultdict(dict)
    for r in csv.DictReader(open(csv_path, encoding="utf-8-sig")):
        if not (start <= r["Date"] <= end):
            continue
        lists[r["Date"]].setdefault(r["Submission ID"], dict(
            time=hour24(r["Time"]) or "00:00", locId=r["Location ID"], place=r["Location"],
            region=r["State/Province"], duration=int(float(r["Duration (Min)"] or 0))))
    return {d: sorted(v.values(), key=lambda x: x["time"]) for d, v in sorted(lists.items())}


def build(csv_path: str, start: str, end: str) -> dict:
    """Itinerary in the expedition sheet format, plus the most common eBird region (e.g. BR-PA)."""
    lists = read_checklists(csv_path, str(start), str(end))
    regions = Counter(c["region"] for cs in lists.values() for c in cs)
    itinerary = []
    for date, cs in lists.items():
        time_at = Counter()
        for c in cs:
            time_at[c["place"]] += max(c["duration"], 1)
        segments = []
        for c in cs:
            place = short_name(c["place"])
            if not segments or segments[-1]["place"] != place:
                segments.append({"from": c["time"], "place": place, "hotspot": c["locId"]})
        segments[0]["from"] = "00:00"     # photos before the first checklist go to the first place
        itinerary.append(dict(date=date, kind="field", folder=short_name(time_at.most_common(1)[0][0], 3),
                              segments=segments))
    return dict(ebird_region=regions.most_common(1)[0][0] if regions else "", start=str(start),
                end=str(end), itinerary=itinerary)


def run(csv_path: str, start: str, end: str) -> int:
    import yaml
    r = build(csv_path, start, end)
    if not r["itinerary"]:
        print(_("No eBird checklist between {start} and {end}.", start=start, end=end))
        return 1
    print(yaml.safe_dump(r, allow_unicode=True, sort_keys=False, width=200), end="")
    return 0
