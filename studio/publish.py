"""Step 7: publishing the edited photos on eBird and WikiAves (phase 5).

plan(): what can go out from one day (rules/publish.yaml).
  - eBird: each of the user's checklists of the day with the photos taken during it (5★, developed,
    species confirmed and already on that checklist), at most 2 per species.
  - WikiAves (Brazil only): the same photos, at most 2 per species per day.
  Never: photos with the species not confirmed, other animals (groups.json), places marked as captive
  birds (sheet: captive_places), photos already sent (publish_log.csv).
approve(): the user's OK for a batch. The batch goes to <data>/publish_queue.json, where Studio's
  browser extension reads it (GET /api/publish/queue). The extension reports each photo it attached
  (POST /api/publish/done) and Studio writes it to <destination>/_studio/publish_log.csv.
Studio never logs in and never sees a password: the extension works inside the user's own browser.
"""
from __future__ import annotations
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import yaml

from .i18n import language
from .paths import DATA, RULES, WORK

LOG_FIELDS = ["when", "site", "day", "key", "species", "target", "file", "how"]
SITES = ("ebird", "wikiaves")


def rules() -> dict:
    return yaml.safe_load(open(RULES / "publish.yaml", encoding="utf-8"))


def read_json(f: Path, empty):
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else empty
    except ValueError:
        return empty


# ---------- what was already sent ----------

def log_file(sheet: dict) -> Path:
    return Path(sheet["destination"]) / WORK / "publish_log.csv"


def sent(sheet: dict) -> dict:
    """{(site, day, key): row} of every photo already published (or marked as sent by hand)."""
    f = log_file(sheet)
    if not f.exists():
        return {}
    return {(r["site"], r["day"], r["key"]): r for r in csv.DictReader(open(f, encoding="utf-8"))}


def log(sheet: dict, rows: list) -> None:
    f = log_file(sheet)
    f.parent.mkdir(parents=True, exist_ok=True)
    new = not f.exists()
    with open(f, "a", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, LOG_FIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        for r in rows:
            w.writerow(dict(r, when=f"{datetime.now():%Y-%m-%d %H:%M:%S}"))


# ---------- WikiAves' daily limit ----------

def wikiaves_per_day() -> int:
    """The user's limit (Publish screen, kept in settings.json), else the rule's."""
    try:
        own = json.loads((DATA / "settings.json").read_text(encoding="utf-8")).get("wikiaves_per_day")
    except (OSError, ValueError):
        own = None
    return int(own) if own else int(rules()["wikiaves"]["per_day"])


def wikiaves_today(when: datetime | None = None) -> dict:
    """WikiAves counts the photos sent per calendar day, whatever trip they come from: the photos
    the extension sent today (every expedition's log), plus the ones approved and still waiting.
    Photos marked "already sent by hand" do not count: they may have been sent on another day."""
    today = f"{when or datetime.now():%Y-%m-%d}"
    sent_today = 0
    logs = set()
    for f in (DATA / "expeditions").glob("*.yaml") if (DATA / "expeditions").is_dir() else []:
        try:
            exp = yaml.safe_load(f.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            continue
        if isinstance(exp, dict) and exp.get("destination"):     # an empty or broken file is skipped
            logs.add(Path(exp["destination"]) / WORK / "publish_log.csv")
    for f in logs:
        if f.is_file():
            with open(f, encoding="utf-8") as fh:
                sent_today += sum(1 for r in csv.DictReader(fh)
                                  if r.get("site") == "wikiaves" and r.get("how") != "by_hand"
                                  and (r.get("when") or "").startswith(today))
    from .inat_folder import wikiaves_sent_today
    sent_today += wikiaves_sent_today(today)                # the ones sent from "publish this folder"
    waiting = sum(1 for i in queue() if i["site"] == "wikiaves")
    limit = wikiaves_per_day()
    return dict(sent=sent_today, waiting=waiting, limit=limit, left=max(0, limit - sent_today - waiting))


# ---------- captive birds ----------

def captive(sheet: dict) -> set:
    return {str(p) for p in sheet.get("captive_places") or []}


# ---------- the photos of a day ----------

def _exported(sheet: dict, info: dict, target: str) -> Path | None:
    """The exported JPEG of one target (ebird, wikiaves), whatever the interface language was."""
    from .develop import rules as dev_rules
    _ed, ex = dev_rules()
    folder = ex["targets"][target]["folder"]
    names = set(folder.values()) if isinstance(folder, dict) else {folder}
    dest = Path(sheet["destination"])
    for rel in info.get("exported", {}).get("files", []):
        if any(rel.startswith(n + "/") for n in names):
            f = dest / rel
            return f if f.exists() else None
    return None


def candidates(sheet: dict, day: str) -> tuple[list, Counter]:
    """The day's photos fit for publishing, and why the others are not."""
    from . import develop as dv
    from .checklists import minutes
    from .identify import day_checklists
    from .organize import segment_at
    from .species import country_code, entry
    R = rules()
    out = Path(sheet["destination"]) / WORK / day
    ids = read_json(out / "ids.json", {})
    confirmed = read_json(out / "species.json", {})
    groups = read_json(out / "groups.json", {})
    auto = read_json(out / "ratings.json", {})
    review = read_json(out / "review.json", {"photos": {}}).get("photos", {})
    lists = day_checklists(day)
    cc = ids.get("country") or country_code(sheet, [c.get("region", "") for c in lists])
    itinerary = next((d for d in sheet.get("itinerary", []) if str(d["date"]) == day), None)
    tri = {Path(r["file"]).stem: r for r in csv.DictReader(open(out / "triage.csv", encoding="utf-8"))} \
        if (out / "triage.csv").exists() else {}
    data = dv.load(sheet, day)
    no = captive(sheet)
    why = Counter()
    photos = []
    for k in dv.to_develop(sheet, day, int(R["min_stars"])):
        r = tri.get(k, {})
        name = confirmed.get(k)
        if groups.get(k):
            why["not_bird"] += 1
            continue
        if not name and R.get("needs_confirmed", True):
            why["not_confirmed"] += 1
            continue
        e = entry(name, cc) if name else None
        if not e:
            why["not_confirmed"] += 1
            continue
        hhmm = (r.get("datetime") or "")[11:16]
        place = (segment_at(itinerary, hhmm) if itinerary and hhmm else {}).get("place") or r.get("place", "")
        if place in no:
            why["captive"] += 1
            continue
        info = data.get(k, {})
        files = {t: _exported(sheet, info, t) for t in SITES}
        if not any(files.values()):
            why["not_exported"] += 1
            continue
        stars = review.get(k, {}).get("stars")
        if stars is None:
            stars = next((v.get("stars") for f, v in auto.items() if Path(f).stem == k), 0)
        photos.append(dict(key=k, sci=e["sci"], name=name, place=place, time=hhmm, t=minutes(hhmm) if hhmm else None,
                           scene=str(ids.get("photos", {}).get(k, r.get("scene", ""))), stars=stars,
                           score=float(next((v.get("score") or 0 for f, v in auto.items() if Path(f).stem == k), 0) or 0),
                           files={t: str(f) if f else "" for t, f in files.items()}))
    return photos, why, cc, lists


def _best(ps: list, n: int) -> list:
    """The best n: more stars first, then a different scene from the ones already chosen, then quality."""
    ps = sorted(ps, key=lambda p: (-p["stars"], -p["score"]))
    picked = []
    for p in ps:
        if len(picked) < n and p["scene"] not in {q["scene"] for q in picked}:
            picked.append(p)
    for p in ps:
        if len(picked) < n and p not in picked:
            picked.append(p)
    return picked


def plan(sheet: dict, day: str) -> dict:
    from .species import translate
    R = rules()
    photos, why, cc, lists = candidates(sheet, day)
    done = sent(sheet)
    lang = language()
    show = lambda p, site, target="": dict(
        key=p["key"], species=translate(p["sci"], cc, lang) or p["name"], sci=p["sci"], place=p["place"],
        time=p["time"], stars=p["stars"], file=Path(p["files"][site]).name if p["files"][site] else "",
        sent=bool(done.get((site, day, p["key"]))), target=target)

    # eBird: photo → the checklist that covers it, if its species is on it
    E = R["ebird"]
    m = int(E["margin_minutes"])
    by_list = defaultdict(lambda: defaultdict(list))
    missing = defaultdict(set)
    for p in photos:
        if not p["files"]["ebird"]:
            continue
        c = next((c for c in lists if p["t"] is not None and
                  int(c["time"][:2]) * 60 + int(c["time"][3:5]) - m <= p["t"] <=
                  int(c["time"][:2]) * 60 + int(c["time"][3:5]) + int(float(c.get("duration_min") or 0)) + m), None)
        if not c:
            why["ebird_no_checklist"] += 1
            continue
        if E.get("species_on_checklist", True) and p["sci"] not in {s["sci"] for s in c.get("species", [])}:
            missing[c["subId"]].add(translate(p["sci"], cc, lang))
            why["ebird_species_not_on_checklist"] += 1
            continue
        by_list[c["subId"]][p["sci"]].append(p)
    ebird = []
    for c in lists:
        chosen = [show(p, "ebird", c["subId"]) for sp in by_list.get(c["subId"], {}).values()
                  for p in _best(sp, int(E["per_species_per_checklist"]))]
        if chosen or missing.get(c["subId"]):
            ebird.append(dict(subId=c["subId"], place=c["place"], time=c["time"],
                              url=f"https://ebird.org/checklist/{c['subId']}/media",
                              photos=sorted(chosen, key=lambda x: (x["species"], x["time"])),
                              missing=sorted(missing.get(c["subId"], set()))))

    # WikiAves: Brazil only, the best 2 of each species of the day
    W = R["wikiaves"]
    wikiaves = []
    if cc in W["countries"]:
        by_sp = defaultdict(list)
        for p in photos:
            if p["files"]["wikiaves"]:
                by_sp[p["sci"]].append(p)
        wikiaves = sorted((show(p, "wikiaves") for ps in by_sp.values() for p in _best(ps, int(W["per_species_per_day"]))),
                          key=lambda x: (x["species"], x["time"]))
    places = sorted({p.get("place") for d in sheet.get("itinerary", []) if str(d["date"]) == day
                     for p in d.get("segments", []) if p.get("place")})
    return dict(day=day, country=cc, ebird=ebird, wikiaves=wikiaves, wikiaves_country=cc in W["countries"],
                skipped=dict(why), places=[dict(place=p, captive=p in captive(sheet)) for p in places],
                per_day=wikiaves_per_day(), per_upload=int(W["per_upload"]), wikiaves_today=wikiaves_today())


# ---------- the batch the user approved (read by the browser extension) ----------

QUEUE = lambda: DATA / "publish_queue.json"


def queue() -> list:
    return read_json(QUEUE(), {"items": []})["items"]


def _save_queue(items: list) -> None:
    QUEUE().parent.mkdir(parents=True, exist_ok=True)
    QUEUE().write_text(json.dumps({"items": items}, ensure_ascii=False, indent=1), encoding="utf-8")


def approve(sheet: dict, day: str, site: str, keys: list) -> int:
    """Puts the chosen photos of the plan in the queue (only ones the plan offers and not sent yet).
    WikiAves: never more than what is left of today's limit (wikiaves_today)."""
    if site not in SITES:
        raise ValueError(site)
    p = plan(sheet, day)
    offer = ([x for c in p["ebird"] for x in c["photos"]] if site == "ebird" else p["wikiaves"])
    want = set(keys)
    photos, *_rest = candidates(sheet, day)
    files = {x["key"]: x["files"][site] for x in photos}
    items = [i for i in queue() if not (i["site"] == site and i["day"] == day and i["key"] in want)]
    room = None
    if site == "wikiaves":                  # the ones re-approved here are already counted as waiting
        room = wikiaves_today()["left"] + sum(1 for i in queue() if i["site"] == site and i["day"] == day and i["key"] in want)
    n = 0
    for x in offer:
        if room is not None and n >= room:
            break
        if x["key"] in want and not x["sent"]:
            items.append(dict(id=f"{site}:{day}:{x['key']}", site=site, day=day, key=x["key"], species=x["species"],
                              sci=x["sci"], target=x["target"], file=files[x["key"]], place=x["place"],
                              time=x["time"], expedition=sheet["expedition"]))
            n += 1
    _save_queue(items)
    return n


def done(sheet: dict, item_id: str, target: str = "", how: str = "extension") -> bool:
    """The extension attached this photo: log it and take it out of the queue."""
    items = queue()
    it = next((i for i in items if i["id"] == item_id), None)
    if not it:
        return False
    log(sheet, [dict(site=it["site"], day=it["day"], key=it["key"], species=it["sci"], target=target or it["target"],
                     file=Path(it["file"]).name, how=how)])
    _save_queue([i for i in items if i["id"] != item_id])
    return True


def mark_sent(sheet: dict, day: str, site: str, keys: list) -> int:
    """Photos the user had already published by hand: logged, so they are never offered again."""
    done_ = sent(sheet)
    rows = [dict(site=site, day=day, key=k, how="by_hand") for k in keys if (site, day, k) not in done_]
    if rows:
        log(sheet, rows)
    return len(rows)


def drop(item_ids: list) -> None:
    """Takes photos out of the queue without sending them."""
    _save_queue([i for i in queue() if i["id"] not in set(item_ids)])
