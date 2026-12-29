"""Sending any folder of finished photos to iNaturalist (phase 9: steps that depend on nothing).

For the photographer who already chose and edited the photos elsewhere: no expedition, no stars, no
Develop, no eBird checklist. The user points to a folder of JPEGs and Studio:
  1. plan(): reads the date and the GPS inside each file and groups the photos taken close in time
     into observations (rules/publish.yaml › inaturalist › folder). The user fixes the groups, names
     the species (or leaves it for the iNaturalist community) and, for photos with no GPS, says where
     they were taken.
  2. send(): the same calls as inaturalist.send (POST /observations, then /observation_photos).
What the user typed and what was already sent live in the data folder (<data>/inat_folders/), never
beside the photos: the folder is only read. A photo sent once is never sent again.
"""
from __future__ import annotations
import hashlib
import json
import os
import time
import urllib.parse
import uuid
from datetime import datetime
from pathlib import Path

from .i18n import _, language
from .paths import DATA

JPEG = (".jpg", ".jpeg")
MAX_PHOTOS = 2000


def rules() -> dict:
    from .inaturalist import rules as R
    return R()["folder"]


# ---------- what the user typed and what was sent (data folder) ----------

def _notes_file(folder: Path) -> Path:
    return DATA / "inat_folders" / (hashlib.sha1(str(folder).encode("utf-8")).hexdigest() + ".json")


def notes(folder: Path) -> dict:
    try:
        d = json.loads(_notes_file(folder).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("photos", {})          # name → {species, taxon_id, captive, cut}
    d.setdefault("sent", {})            # name → {obs, at, size}
    d.setdefault("place", None)         # {name, lat, lon, accuracy}: for photos with no GPS
    d.setdefault("date", "")            # yyyy-mm-dd: for photos with no date inside
    d.setdefault("checklist", "")       # eBird checklist of the folder's photos (S123…), unless a photo says another
    d.setdefault("sites", {})           # "ebird" | "wikiaves" → {name: {at, target, how}}: photos already there
    return d


def checklist_id(text) -> str:
    """The checklist's id from what the user pasted: "S123456789" or its eBird link. "" when there is none."""
    import re
    m = re.search(r"\bS\d{5,12}\b", str(text or ""))
    return m.group(0) if m else ""


def _save(folder: Path, d: dict) -> None:
    f = _notes_file(folder)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".part")
    tmp.write_text(json.dumps(dict(d, folder=str(folder)), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def _coord(v, lo: float, hi: float) -> float:
    x = float(v)
    if not lo <= x <= hi:
        raise ValueError("coordinate")
    return round(x, 6)


def save(folder: Path, body: dict) -> None:
    """The user's answers: per photo {species, taxon_id, captive, cut}, the folder's place and date."""
    d = notes(folder)
    for name, v in (body.get("photos") or {}).items():
        if not isinstance(v, dict) or "/" in name or "\\" in name:
            continue
        p = d["photos"].setdefault(name, {})
        if "species" in v:
            p["species"] = str(v["species"] or "").strip()[:120]
            tid = v.get("taxon_id")
            p["taxon_id"] = int(tid) if str(tid or "").isdigit() else None
            p["common"] = str(v.get("common") or "").strip()[:120] if p["species"] else ""
        if "checklist" in v:            # another eBird checklist for this observation; "" = the folder's
            p["checklist"] = checklist_id(v["checklist"])
        if "captive" in v:
            p["captive"] = bool(v["captive"])
        if "cut" in v:                  # "new": starts an observation; "join": joins the one before
            p["cut"] = v["cut"] if v["cut"] in ("new", "join") else ""
    if "place" in body:
        pl = body["place"]
        if pl:
            d["place"] = dict(name=str(pl.get("name") or "").strip()[:200], lat=_coord(pl["lat"], -90, 90),
                              lon=_coord(pl["lon"], -180, 180),
                              accuracy=max(1, min(int(pl.get("accuracy") or rules()["accuracy_place_m"]), 500000)))
        else:
            d["place"] = None
    if "checklist" in body:
        d["checklist"] = checklist_id(body["checklist"])
    if "date" in body:
        day = str(body["date"] or "")
        if day:
            datetime.strptime(day, "%Y-%m-%d")
        d["date"] = day
    _save(folder, d)


# ---------- the photos of the folder ----------

_EXIF: dict = {}


def read(p: Path) -> dict:
    """Date, time offset and GPS from inside the file (read-only), cached by modification time."""
    st = p.stat()
    hit = _EXIF.get(str(p))
    if hit and hit[0] == st.st_mtime:
        return hit[1]
    from .inventory import _gps
    try:
        import exifread
        with open(p, "rb") as f:
            t = exifread.process_file(f, details=False)
    except Exception:
        t = {}
    g = lambda *ks: next((str(t[k]) for k in ks if k in t), "")
    try:
        when = datetime.strptime(g("EXIF DateTimeOriginal", "Image DateTime")[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        when = None
    lat, lon = _gps(t)
    tz = g("EXIF OffsetTimeOriginal", "EXIF OffsetTime").strip()
    info = dict(when=when, tz=tz if len(tz) == 6 and tz[0] in "+-" else "",
                lat=lat if lat != "" else None, lon=lon if lon != "" else None, size=st.st_size)
    _EXIF[str(p)] = (st.st_mtime, info)
    return info


def photos(folder: Path) -> tuple:
    out = []
    with os.scandir(folder) as it:
        for e in it:
            if not e.name.startswith(".") and e.name.lower().endswith(JPEG) and e.is_file():
                out.append(e.name)
    out.sort(key=str.lower)
    return out[:MAX_PHOTOS], len(out)


def plan(folder: Path) -> dict:
    from .inaturalist import status
    from .publish import rules as pub_rules
    R = rules()
    d = notes(folder)
    names, total = photos(folder)
    rows = [dict(name=n, **read(folder / n)) for n in names]
    # photos with a date first, in the order they were taken; the ones with none at the end, by name
    rows.sort(key=lambda r: (r["when"] is None, r["when"] or datetime.min, r["name"].lower()))
    gap, most = float(R["group_seconds"]), int(R["photos_per_observation"])
    groups: list = []
    for r in rows:
        own = d["photos"].get(r["name"], {})
        prev = groups[-1][-1] if groups else None
        near = (prev is not None and r["when"] is not None and prev["when"] is not None
                and (r["when"] - prev["when"]).total_seconds() <= gap)
        cut = own.get("cut") or ""
        join = prev is not None and cut != "new" and (cut == "join" or (near and len(groups[-1]) < most))
        if join:
            groups[-1].append(r)
        else:
            groups.append([r])
    from . import publish as P
    waiting = {(i["site"], i.get("folder", ""), i.get("name", "")) for i in P.queue() if i.get("folder")}
    obs, no_place, no_date = [], 0, 0
    for i, g in enumerate(groups):
        first = g[0]
        own = d["photos"].get(first["name"], {})
        with_gps = next((r for r in g if r["lat"] is not None), None)
        if with_gps:
            where = dict(lat=with_gps["lat"], lon=with_gps["lon"], accuracy=int(R["accuracy_gps_m"]), source="gps", name="")
        elif d["place"]:
            where = dict(d["place"], source="typed")
        else:
            where = None
            no_place += 1
        timed = next((r for r in g if r["when"] is not None), None)
        if timed:
            when = timed["when"].isoformat(timespec="seconds") + timed["tz"]
            day, hhmm = f"{timed['when']:%Y-%m-%d}", f"{timed['when']:%H:%M}"
        elif d["date"]:
            when, day, hhmm = d["date"], d["date"], ""
        else:
            when, day, hhmm = "", "", ""
            no_date += 1
        sent_names = [r["name"] for r in g if r["name"] in d["sent"]]
        target = next((str(d["sent"][n].get("obs") or "") for n in sent_names), "") \
            or str(d["sent"].get("#" + first["name"], {}).get("obs") or "")
        names_g = [r["name"] for r in g]
        check = own.get("checklist") or d["checklist"]
        # eBird and WikiAves (through the browser extension): only a species the user named, never a captive animal
        why = "captive" if own.get("captive") else "" if own.get("species") else "species"
        site = {"ebird": dict(why=why or ("" if check else "checklist")), "wikiaves": dict(why=why)}
        for k, v in site.items():
            there = d["sites"].get(k, {})
            v.update(sent=sum(1 for n in names_g if n in there),
                     queued=sum(1 for n in names_g if (k, str(folder), n) in waiting))
        obs.append(dict(id=first["name"], photos=[r["name"] for r in g], species=own.get("species", ""),
                        common=own.get("common", ""), checklist=check, own_checklist=own.get("checklist", ""), sites=site,
                        taxon_id=own.get("taxon_id"), captive=bool(own.get("captive")), when=when, day=day, time=hhmm,
                        where=where, sent=len(sent_names) == len(g), sent_photos=len(sent_names), target=target,
                        ready=bool(where and when), first=i == 0))
    return dict(path=str(folder), name=folder.name or str(folder), observations=obs, photos=len(rows),
                more=max(0, total - len(rows)), place=d["place"], date=d["date"],
                no_place=no_place, no_date=no_date, status=status(), checklist=d["checklist"],
                wikiaves_today=P.wikiaves_today(),
                geoprivacy=pub_rules()["inaturalist"]["geoprivacy"], max_per_batch=int(pub_rules()["inaturalist"]["max_per_batch"]))


# ---------- names from iNaturalist (species and places) ----------

def taxa(q: str) -> list:
    """Species and groups whose name starts like q, in the interface language. Asked to iNaturalist."""
    from .inaturalist import _call
    q = q.strip()
    if len(q) < 2:
        return []
    locale = "pt-BR" if language() == "pt" else "en"
    r = _call("GET", "/taxa/autocomplete?" + urllib.parse.urlencode(dict(q=q[:80], per_page=8, locale=locale, is_active="true")), auth=False)
    return [dict(id=t["id"], sci=t.get("name", ""), common=t.get("preferred_common_name") or "", rank=t.get("rank", ""),
                 group=t.get("iconic_taxon_name") or "") for t in r.get("results", [])]


def places(q: str) -> list:
    """Places (town, park, state) by name, with the centre of each. Asked to iNaturalist."""
    from .inaturalist import _call
    q = q.strip()
    if len(q) < 3:
        return []
    r = _call("GET", "/places/autocomplete?" + urllib.parse.urlencode(dict(q=q[:80], per_page=8)), auth=False)
    out = []
    for p in r.get("results", []):
        try:
            lat, lon = (float(x) for x in str(p.get("location") or "").split(","))
        except ValueError:
            continue
        # how far the animal may be from the centre: half the side of a square with the place's area
        area = float(p.get("bbox_area") or 0)                       # in square degrees
        acc = int(max(float(rules()["accuracy_place_m"]), min((area ** 0.5) * 111000 / 2, 500000)))
        out.append(dict(name=p.get("display_name") or p.get("name") or "", lat=round(lat, 6), lon=round(lon, 6), accuracy=acc))
    return out


# ---------- sending ----------

def send(folder: Path, ids: list, progress=lambda *a, **k: None) -> dict:
    """Sends the observations the user ticked. Returns {sent, photos, failed, links}."""
    from . import inaturalist as I
    from .publish import rules as pub_rules
    if not I.status()["connected"]:
        raise PermissionError("no key")
    R = pub_rules()["inaturalist"]
    p = plan(folder)
    want = set(ids)
    todo = [o for o in p["observations"] if o["id"] in want and not o["sent"] and o["ready"]][: int(R["max_per_batch"])]
    pause = float(R["pause_seconds"])
    out = dict(sent=0, photos=0, failed=[], links=[])
    for i, o in enumerate(todo):
        label = o["species"] or _("Species not named")
        progress(i, len(todo), label)
        try:
            d = notes(folder)
            obs_id = int(o["target"]) if str(o["target"]).isdigit() else None
            if not obs_id:
                tid = o["taxon_id"]
                if not tid and o["species"]:
                    tid = I.taxon_id(o["species"])
                    time.sleep(pause)
                # a fixed uuid: if the reply is lost and this is sent again, iNaturalist keeps one observation
                same = uuid.uuid5(uuid.NAMESPACE_URL, f"natviu-studio:folder:{folder}:{o['id']}")
                w = o["where"]
                body = {"observation": {
                    "uuid": str(same), **({"species_guess": o["species"]} if o["species"] else {}),
                    **({"taxon_id": tid} if tid else {}), "observed_on_string": o["when"],
                    "latitude": w["lat"], "longitude": w["lon"], "positional_accuracy": w["accuracy"],
                    "geoprivacy": R["geoprivacy"], "captive_flag": bool(o["captive"]),
                    **({"place_guess": w["name"]} if w.get("name") else {})}}
                r = I._call("POST", "/observations", json.dumps(body).encode(), "application/json")
                r = (r.get("results") or [r])[0] if isinstance(r, dict) else r[0]
                obs_id = int(r["id"])
                # remembered at once: if a photo fails, the next try reuses this observation
                d["sent"].setdefault("#" + o["id"], dict(obs=obs_id))
                _save(folder, d)
                time.sleep(pause)
            for name in o["photos"]:
                d = notes(folder)
                if name in d["sent"]:
                    continue
                f = folder / name
                data, ctype = I._multipart({"observation_photo[observation_id]": obs_id}, name, I._jpeg(str(f), int(R["long_side"])))
                I._call("POST", "/observation_photos", data, ctype)
                d["sent"][name] = dict(obs=obs_id, at=f"{datetime.now():%Y-%m-%d %H:%M:%S}", size=f.stat().st_size)
                _save(folder, d)
                out["photos"] += 1
                time.sleep(pause)
            out["sent"] += 1
            out["links"].append(f"https://www.inaturalist.org/observations/{obs_id}")
        except PermissionError:
            raise
        except Exception as e:  # one failure does not stop the others; shown to the user
            out["failed"].append(dict(species=label, error=str(e)[:200]))
    progress(len(todo), len(todo), "")
    return out


def mark_sent(folder: Path, ids: list) -> int:
    """Observations the user had already published by hand: never offered again."""
    d = notes(folder)
    n = 0
    for o in plan(folder)["observations"]:
        if o["id"] in set(ids):
            for name in o["photos"]:
                if name not in d["sent"]:
                    d["sent"][name] = dict(obs="", at=f"{datetime.now():%Y-%m-%d %H:%M:%S}", how="by_hand")
                    n += 1
    _save(folder, d)
    return n


# ---------- eBird and WikiAves: the same queue the browser extension reads (publish.py) ----------

SITES = ("ebird", "wikiaves")


def _tag(folder: Path) -> str:
    return "folder:" + hashlib.sha1(str(folder).encode("utf-8")).hexdigest()[:12]


def approve(folder: Path, site: str, ids: list) -> int:
    """Puts the photos of the ticked observations in the extension's queue. Only observations with a
    species named by the user and not captive; eBird also needs the checklist. WikiAves: never more
    than what is left of today's limit."""
    from . import publish as P
    if site not in SITES:
        raise ValueError(site)
    d = notes(folder)
    there = d["sites"].get(site, {})
    want = set(ids)
    tag = _tag(folder)
    items = P.queue()
    queued = {i.get("name") for i in items if i["site"] == site and i.get("folder") == str(folder)}
    room = P.wikiaves_today()["left"] if site == "wikiaves" else None
    n = 0
    for o in plan(folder)["observations"]:
        if o["id"] not in want or o["sites"][site]["why"]:
            continue
        for name in o["photos"]:
            if name in there or name in queued:
                continue
            if room is not None and n >= room:
                break
            items.append(dict(id=f"{site}:{tag}:{name}", site=site, day=o["day"], key=Path(name).stem,
                              species=o["common"] or o["species"], sci=o["species"],
                              target=o["checklist"] if site == "ebird" else "", file=str(folder / name),
                              place=(o["where"] or {}).get("name", ""), time=o["time"], expedition=tag,
                              folder=str(folder), name=name))
            n += 1
    P._save_queue(items)
    return n


def site_done(item: dict, target: str = "", how: str = "extension") -> None:
    """The extension attached this photo (an item put in the queue by approve): remembered, out of the queue."""
    from . import publish as P
    folder = Path(item["folder"])
    d = notes(folder)
    d["sites"].setdefault(item["site"], {})[item["name"]] = dict(
        at=f"{datetime.now():%Y-%m-%d %H:%M:%S}", target=target or item.get("target", ""), how=how)
    _save(folder, d)
    P._save_queue([i for i in P.queue() if i["id"] != item["id"]])


def site_mark(folder: Path, site: str, ids: list) -> int:
    """Photos the user had already published there by hand: never offered again."""
    if site not in SITES:
        raise ValueError(site)
    d = notes(folder)
    there = d["sites"].setdefault(site, {})
    n = 0
    for o in plan(folder)["observations"]:
        if o["id"] in set(ids):
            for name in o["photos"]:
                if name not in there:
                    there[name] = dict(at=f"{datetime.now():%Y-%m-%d %H:%M:%S}", target="", how="by_hand")
                    n += 1
    _save(folder, d)
    return n


def site_drop(folder: Path, site: str) -> int:
    """Takes this folder's photos out of the queue without sending them."""
    from . import publish as P
    items = P.queue()
    keep = [i for i in items if not (i["site"] == site and i.get("folder") == str(folder))]
    P._save_queue(keep)
    return len(items) - len(keep)


def wikiaves_sent_today(today: str) -> int:
    """WikiAves photos the extension sent today from folders (publish.wikiaves_today adds them to the trips')."""
    n = 0
    base = DATA / "inat_folders"
    for f in base.glob("*.json") if base.is_dir() else []:
        try:
            there = json.loads(f.read_text(encoding="utf-8")).get("sites", {}).get("wikiaves", {})
        except (OSError, ValueError, AttributeError):
            continue
        n += sum(1 for v in there.values() if v.get("how") != "by_hand" and str(v.get("at") or "").startswith(today))
    return n
