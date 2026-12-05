from __future__ import annotations
"""Step 6: eBird checklists from the photos (phase 4).

compare(): each photo with a bird is either covered by one of the user's eBird checklists of the day
(its time falls inside the checklist, rules/checklists.yaml) or not. For the covered ones, Studio
lists the species photographed but missing from that checklist, so the user can add them on eBird.
The photos with no checklist are grouped into outings (by time gap and itinerary place): each one can
become a new checklist.

build_file(): the eBird import file (eBird Record Format: 19 columns, no header row, commas, no
quotes) for the chosen outings, in <destination>/_studio/<day>/. The user uploads it on eBird
(Submit › Import data); eBird then asks to confirm the location and any species it does not
recognise. Studio never sends anything to eBird by itself.

Species of a photo: the user's confirmation, else the suggestion fit for the file name (same rule as
the file names). Photos with the species pending are counted, never guessed. Photos of another group
(reptile, butterfly…, groups.py), chosen by the user or suggested by BioCLIP, are left out.
"""
import csv
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import yaml

from .i18n import _, language
from .identify import day_checklists
from .organize import segment_at
from .paths import DATA, RULES, WORK
from .species import country_code, entry, translate

# eBird Record Format, in this order (eBird help: "Upload spreadsheet data to eBird")
COLUMNS = ["Common Name", "Genus", "Species", "Number", "Species Comments", "Location Name", "Latitude",
           "Longitude", "Date", "Start Time", "State/Province", "Country Code", "Protocol",
           "Number of Observers", "Duration", "All observations reported?", "Effort Distance Miles",
           "Effort area acres", "Submission Comments"]


def rules() -> dict:
    return yaml.safe_load(open(RULES / "checklists.yaml", encoding="utf-8"))


def read_json(f: Path, empty):
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else empty
    except ValueError:
        return empty


def minutes(hhmm: str) -> int:
    h, m = hhmm[:5].split(":")
    return int(h) * 60 + int(m)


def region(sheet: dict) -> str:
    """The eBird region of the expedition (for example BR-PA): the sheet's, else the checklists'."""
    r = str(sheet.get("ebird_region") or "").strip().upper()
    if r:
        return r
    folder = DATA / "ebird_checklists"
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        for c in read_json(f, {}).get("checklists", []):
            if c.get("region"):
                return c["region"]
    return ""


def known_places() -> dict:
    """{eBird location ID: {name, lat, lon}} from the user's eBird data (all days)."""
    places = read_json(DATA / "ebird_places.json", {})
    folder = DATA / "ebird_checklists"
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        for c in read_json(f, {}).get("checklists", []):
            if c.get("locId") and c.get("lat") is not None:
                places.setdefault(c["locId"], dict(name=c["place"], lat=c["lat"], lon=c["lon"]))
    return places


def photo_gps() -> dict:
    """{photo key: (lat, lon)} from the inventory, for photos taken with GPS."""
    f = DATA / "inventory.csv"
    out = {}
    if f.exists():
        for r in csv.DictReader(open(f, encoding="utf-8")):
            if r.get("gps_lat") and r.get("gps_lon"):
                out[Path(r["path"]).stem] = (float(r["gps_lat"]), float(r["gps_lon"]))
    return out


def compare(sheet: dict, day: str) -> dict:
    from .rate import species_for
    R = rules()
    out = Path(sheet["destination"]) / WORK / day
    if not (out / "triage.csv").exists() or not (out / "ids.json").exists():
        return dict(day=day, ran=False)
    ids = read_json(out / "ids.json", {})
    confirmed = read_json(out / "species.json", {})
    lists = day_checklists(day)
    cc = ids.get("country") or country_code(sheet, [c.get("region", "") for c in lists])
    lang = language()
    itinerary = next((d for d in sheet.get("itinerary", []) if str(d["date"]) == day), None)
    tol = int(R["tolerance_minutes"])

    def checklist_at(t: int):
        for c in lists:
            start = minutes(c["time"])
            end = start + int(float(c.get("duration_min") or 0))
            if start - tol <= t <= end + tol:
                return c["subId"]
        return None

    not_bird = read_json(out / "groups.json", {})        # reptiles, butterflies…: never on eBird
    discarded = {k for k, v in read_json(out / "review.json", {}).get("photos", {}).items() if v.get("rejected")}
    photos, others = [], 0
    for r in csv.DictReader(open(out / "triage.csv", encoding="utf-8")):
        if r["bird"] != "yes" or not r["datetime"]:
            continue
        k = Path(r["file"]).stem
        sc = ids.get("scenes", {}).get(str(ids.get("photos", {}).get(k, "")), {})
        if k in discarded:
            continue
        if not_bird.get(k) or (not confirmed.get(k) and sc.get("group")):
            others += 1
            continue
        name, sure = species_for(k, ids, confirmed, lang)
        e = entry(name, cc) if name else None
        seg = segment_at(itinerary, r["datetime"][11:16]) if itinerary else {}
        try:
            n_birds = max(1, int(float(r.get("n_birds") or 1)))
        except ValueError:
            n_birds = 1
        photos.append(dict(key=k, t=minutes(r["datetime"][11:16]), time=r["datetime"][11:19], sp=e, sure=sure,
                           n=n_birds, place=seg.get("place", r.get("place", "")), hotspot=seg.get("hotspot", ""),
                           checklist=checklist_at(minutes(r["datetime"][11:16]))))
    photos.sort(key=lambda p: p["t"])

    def species_of(ps):
        by = {}
        for p in ps:
            if not p["sp"]:
                continue
            s = by.setdefault(p["sp"]["sci"], dict(sci=p["sp"]["sci"], en=p["sp"]["en"], name=translate(p["sp"]["sci"], cc, lang),
                                                   count=0, photos=0, best=p["key"], confirmed=True))
            s["count"] = max(s["count"], p["n"])
            s["photos"] += 1
            s["confirmed"] &= p["sure"]
        return sorted(by.values(), key=lambda s: s["name"])

    # the user's checklists: what the photos add to each one
    mine = []
    for c in lists:
        ps = [p for p in photos if p["checklist"] == c["subId"]]
        on = {e["sci"] for e in c.get("species", [])}
        sp = species_of(ps)
        mine.append(dict(subId=c["subId"], time=c["time"], duration=int(float(c.get("duration_min") or 0)),
                         place=c["place"], protocol=c.get("protocol", ""), species_count=len(on), photos=len(ps),
                         pending=sum(1 for p in ps if not p["sp"]),
                         photographed=len(sp), missing=[s for s in sp if s["sci"] not in on]))

    # photos with no checklist: outings
    gap = int(R["gap_minutes"])
    outings, cur = [], []
    for p in (p for p in photos if not p["checklist"]):
        if cur and (p["t"] - cur[-1]["t"] > gap or p["place"] != cur[-1]["place"]):
            outings.append(cur)
            cur = []
        cur.append(p)
    if cur:
        outings.append(cur)
    places = known_places()
    gps = photo_gps()
    built = read_json(out / "ebird_outings.json", {})
    new = []
    for ps in outings:
        oid = f"{day}_{ps[0]['time'][:5].replace(':', '')}"
        hs = ps[0]["hotspot"]
        where = [gps[p["key"]] for p in ps if p["key"] in gps]
        if where:
            lat, lon = (round(sum(x[0] for x in where) / len(where), 6), round(sum(x[1] for x in where) / len(where), 6))
            source = "gps"
        elif hs in places:
            lat, lon, source = places[hs]["lat"], places[hs]["lon"], "hotspot"
        else:
            lat = lon = None
            source = ""
        new.append(dict(id=oid, start=ps[0]["time"][:5], end=ps[-1]["time"][:5],
                        duration=max(1, ps[-1]["t"] - ps[0]["t"]), place=ps[0]["place"], hotspot=hs,
                        location=places.get(hs, {}).get("name") or ps[0]["place"].replace("-", " "),
                        lat=lat, lon=lon, location_source=source, photos=len(ps),
                        pending=sum(1 for p in ps if not p["sp"]), species=species_of(ps),
                        built=built.get(oid, "")))
    return dict(day=day, ran=True, country=cc, region=region(sheet), checklists=mine, outings=new,
                covered=sum(1 for p in photos if p["checklist"]), with_bird=len(photos), not_bird=others)


def clean(s, ascii_only: bool = True) -> str:
    """No commas, quotes or line breaks inside a field (the eBird format has no quoting); no accents
    unless the rule allows them."""
    s = re.sub(r"[,\"\r\n]+", " ", str(s if s is not None else "")).strip()
    if ascii_only:
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return s


def build_file(sheet: dict, day: str, ids: list) -> dict:
    """Writes the eBird import file for the chosen outings. Returns {file, checklists, rows}."""
    R = rules()
    view = compare(sheet, day)
    if not view.get("ran"):
        raise ValueError(_("Identify the day first."))
    chosen = [o for o in view["outings"] if o["id"] in ids and o["species"]]
    if not chosen:
        raise ValueError(_("Choose at least one outing with a named species."))
    reg = view["region"]
    if not re.fullmatch(r"[A-Z]{2}-[A-Z0-9]{1,3}", reg):
        raise ValueError(_("Studio does not know the eBird region of this expedition (for example BR-PA). "
                           "Import your eBird data or type the region in Organise."))
    cc, state = reg.split("-", 1)
    comment = R["comment"].get(language(), R["comment"]["en"]) if isinstance(R["comment"], dict) else R["comment"]
    date = datetime.strptime(day, "%Y-%m-%d").strftime("%m/%d/%Y")
    rows = []
    for o in chosen:
        for s in o["species"]:
            genus, _sp, rest = s["sci"].partition(" ")
            rows.append([s["en"], genus, rest, s["count"] if R["count"] == "max_in_one_photo" else "X", "",
                         o["location"], "" if o["lat"] is None else o["lat"], "" if o["lon"] is None else o["lon"],
                         date, o["start"], state, cc, R["protocol"], R["observers"], "", R["all_reported"], "", "",
                         comment])
    out = Path(sheet["destination"]) / WORK / day
    f = out / f"ebird_import_{day}_{datetime.now():%H%M%S}.csv"
    with open(f, "w", encoding="utf-8", newline="") as fh:
        for r in rows:
            fh.write(",".join(clean(x, R.get("ascii_only", True)) for x in r) + "\r\n")
    if f.stat().st_size > 1_000_000:
        raise ValueError(_("The file is larger than 1 MB, the eBird limit. Choose fewer outings."))
    built = read_json(out / "ebird_outings.json", {})
    for o in chosen:
        built[o["id"]] = f"{datetime.now():%Y-%m-%d %H:%M} {f.name}"
    (out / "ebird_outings.json").write_text(json.dumps(built, ensure_ascii=False, indent=1), encoding="utf-8")
    return dict(file=str(f), checklists=len(chosen), rows=len(rows))


def run(sheet_path: str, day: str, build: bool) -> int:
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    v = compare(sheet, day)
    if not v["ran"]:
        print(_("Identify the day first."))
        return 1
    for c in v["checklists"]:
        print(_("Checklist {id} {time} · {place}: {n} photos, {m} species photographed but missing",
                id=c["subId"], time=c["time"], place=c["place"], n=c["photos"], m=len(c["missing"])))
        for s in c["missing"]:
            print(f"    + {s['name']} ({s['sci']})")
    for o in v["outings"]:
        print(_("No checklist {start}–{end} · {place}: {n} photos, {s} species, {p} pending",
                start=o["start"], end=o["end"], place=o["place"], n=o["photos"], s=len(o["species"]), p=o["pending"]))
    if build and v["outings"]:
        try:
            r = build_file(sheet, day, [o["id"] for o in v["outings"]])
        except ValueError as e:
            print(e)
            return 1
        print(_("eBird file: {file} ({n} checklists)", file=r["file"], n=r["checklists"]))
    return 0
