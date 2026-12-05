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


# Small words a name should not end with ("Trilha da", "Parque Estadual do")
LINKS = {"de", "da", "do", "das", "dos", "e", "del", "la", "las", "los", "el", "y", "of", "the", "and", "at", "in"}
# The specific part of a hotspot that says nothing on its own: keep the general part instead
GENERIC = {"area geral", "área geral", "general area", "geral", "general", "area general", "área general"}


def short_name(place: str, words: int = 5) -> str:
    """An eBird location name → a short place name fit for folders and files.

    Hotspots are written 'Region--Specific place' (also 'City—Place'): the specific part is kept
    ('PN X--Trilha A' becomes 'Trilha-A'), unless it is one word ('PA-450--Campos' stays whole) or
    generic ('área geral'). Locations eBird named from a map pin ('Place, City BR-PA -4.43, -56.27',
    'Hotel—City BR-PA (-1.4,-48.5)') keep their first part, without coordinates, region code or postal
    code. At most `words` words, never ending in 'de', 'da', 'do'…
    """
    s = re.sub(r"\(.*?\)", " ", place)                                         # parentheses
    s = re.sub(r"-?\d+[.,]\d+\s*,\s*-?\d+[.,]\d+|-?\d+\.\d{3,}", " ", s)       # coordinates
    pinned = bool(re.search(r"\b[A-Z]{2}-[A-Z]{1,3}\s*$", s.strip()))         # ends in a region code
    s = re.sub(r"\b[A-Z]{2}-[A-Z]{1,3}\s*$", " ", s.strip())                   # BR-PA
    s = re.sub(r"\b\d{5}-?\d{3}\b", " ", s)                                     # postal code
    if pinned:                                     # 'Place, City' or 'Place—City': the place
        s = next((x for x in re.split(r"\s*(?:—|–|,|;)\s*", s) if x.strip(" -")), s)
    s = re.sub(r"\s*[—–]\s*", "--", s)               # 'City—Place' reads like 'Region--Place'
    if "--" in s:
        general, _sep, specific = s.rpartition("--")
        specific = re.split(r"[,;]", specific)[0].strip(" -")
        if specific.lower() in GENERIC or not specific:
            s = general
        elif len(specific.split()) == 1:
            s = f"{general} {specific}"
        else:
            s = specific
    s = re.split(r"\s*[,;/]\s*", s.strip())[0]
    w = s.replace("--", " ").replace(" - ", " ").split()[:words]
    while len(w) > 1 and w[-1].lower() in LINKS:
        w.pop()
    return clean("-".join(w)) or "Place"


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
