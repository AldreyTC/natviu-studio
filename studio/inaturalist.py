"""Publishing the edited photos on iNaturalist (phase 5, rules/publish.yaml › inaturalist).

Unlike eBird and WikiAves, iNaturalist has an official API for creating observations, so Studio sends
directly, with no browser extension:
  1. The user copies their key from inaturalist.org/users/api_token (logged in there). It lasts 24 hours.
     Studio keeps it in memory only: never on disk, never in a log.
  2. plan(): the day's photos fit for publishing (the same ones as eBird: publish.candidates), grouped
     into observations: one per species per eBird checklist, the best photo plus others of the same
     scene (the same bird). Each needs a place: the photo's GPS, else the checklist's place.
  3. send(): for each observation the user ticked, POST /v1/observations, then POST /v1/observation_photos
     for each photo. Each photo sent is written to publish_log.csv (site "inaturalist"), so nothing goes
     twice. An observation created whose photos failed is remembered (inat_pending.json) and reused.
"""
from __future__ import annotations
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import defaultdict
from pathlib import Path

from .i18n import _
from .paths import DATA

API = "https://api.inaturalist.org/v1"
SITE = "inaturalist"
AGENT = "NatviuStudio (+https://natviu.org/studio)"
_TOKEN = {"jwt": "", "login": "", "at": 0.0}


def rules() -> dict:
    from .publish import rules as R
    return R()["inaturalist"]


# ---------- the user's key ----------

def _call(method: str, path: str, body: bytes | None = None, ctype: str = "", auth: bool = True):
    req = urllib.request.Request(API + path, data=body, method=method, headers={"User-Agent": AGENT, "Accept": "application/json"})
    if ctype:
        req.add_header("Content-Type", ctype)
    if auth:
        if not _TOKEN["jwt"]:
            raise PermissionError(_("The iNaturalist key expired or was refused. Copy a new one from inaturalist.org/users/api_token and connect again: what was already sent will not go twice."))
        req.add_header("Authorization", _TOKEN["jwt"])
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        if e.code == 401:
            _TOKEN.update(jwt="", login="")
            raise PermissionError(_("The iNaturalist key expired or was refused. Copy a new one from inaturalist.org/users/api_token and connect again: what was already sent will not go twice.")) from e
        raise RuntimeError(f"iNaturalist {e.code}: {e.read()[:300].decode('utf-8', 'replace')}") from e


def connect(key: str) -> str:
    """Checks the key with iNaturalist and keeps it in memory. Returns the user's login name."""
    key = key.strip()
    if key.startswith("{"):                     # the page shows {"api_token":"..."}: accept it as pasted
        try:
            key = str(json.loads(key).get("api_token", ""))
        except (ValueError, AttributeError):
            pass
    if not key or len(key) > 4000 or any(c.isspace() for c in key):
        raise ValueError("bad key")
    _TOKEN.update(jwt=key, login="", at=time.time())
    try:
        me = _call("GET", "/users/me")
    except Exception:
        _TOKEN.update(jwt="", login="")
        raise
    res = me.get("results") or [{}]
    _TOKEN["login"] = res[0].get("login", "")
    return _TOKEN["login"]


def _expires(jwt: str) -> float | None:
    """When the key stops working, read from the key itself (it may have been copied hours ago)."""
    import base64
    try:
        part = jwt.split(".")[1]
        return float(json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["exp"])
    except (IndexError, ValueError, KeyError, TypeError):
        return None


def status() -> dict:
    exp = _expires(_TOKEN["jwt"]) if _TOKEN["jwt"] else None
    left = ((exp - time.time()) if exp else 24 * 3600 - (time.time() - _TOKEN["at"])) if _TOKEN["jwt"] else 0
    if _TOKEN["jwt"] and left <= 0:
        _TOKEN.update(jwt="", login="")
    return dict(connected=bool(_TOKEN["jwt"]), login=_TOKEN["login"], hours_left=max(0, round(left / 3600, 1)))


def disconnect() -> None:
    _TOKEN.update(jwt="", login="", at=0.0)


# ---------- what can go out ----------

def _tz() -> dict:
    """{photo key: "+hh:mm"} from the inventory, when the camera recorded its time offset."""
    import csv
    f = DATA / "inventory.csv"
    out = {}
    if f.exists():
        for r in csv.DictReader(open(f, encoding="utf-8")):
            if r.get("tz"):
                out[Path(r["path"]).stem] = r["tz"]
    return out


def _covering(lists: list, t: int | None, margin: int) -> dict | None:
    if t is None:
        return None
    for c in lists:
        try:
            s = int(c["time"][:2]) * 60 + int(c["time"][3:5])
        except (KeyError, ValueError):
            continue
        if s - margin <= t <= s + int(float(c.get("duration_min") or 0)) + margin:
            return c
    return None


def plan(sheet: dict, day: str) -> dict:
    from .checklists import photo_gps
    from .publish import candidates, rules as pub_rules, sent
    from .species import translate
    from .i18n import language
    R = rules()
    photos, why, cc, lists = candidates(sheet, day)
    done = sent(sheet)
    gps, tz = photo_gps(), _tz()
    margin = int(pub_rules()["ebird"]["margin_minutes"])
    lang = language()
    n = int(R["photos_per_observation"])
    groups = defaultdict(list)
    for p in photos:
        f = p["files"].get("ebird") or p["files"].get("wikiaves")
        if not f:
            continue
        c = _covering(lists, p["t"], margin)
        where = gps.get(p["key"])
        if where:
            lat, lon, acc = where[0], where[1], int(R["accuracy_gps_m"])
        elif c and c.get("lat") is not None:
            lat, lon, acc = c["lat"], c["lon"], int(R["accuracy_checklist_m"])
        else:
            why["inat_no_place"] += 1
            continue
        # one bird per observation: same species, same checklist (or, with no checklist, same scene)
        g = (p["sci"], c["subId"] if c else f"scene:{p['scene']}")
        groups[g].append(dict(p, file=f, lat=lat, lon=lon, acc=acc, subId=c["subId"] if c else "",
                              checklist_place=c["place"] if c else ""))
    obs = []
    for (sci, where), ps in groups.items():
        ps = sorted(ps, key=lambda p: (-p["stars"], -p["score"]))
        best = ps[0]
        pick = [best] + [p for p in ps[1:] if p["scene"] == best["scene"]][: n - 1]
        keys = [p["key"] for p in pick]
        when = f"{day}T{best['time']}:00" if best["time"] else day
        if best["time"] and tz.get(best["key"]):
            when += tz[best["key"]]
        is_sent = all((SITE, day, k) in done for k in keys)
        obs.append(dict(id=f"{day}:{sci}:{where}", sci=sci, species=translate(sci, cc, lang) or best["name"],
                        keys=keys, files=[p["file"] for p in pick], time=best["time"], when=when,
                        lat=best["lat"], lon=best["lon"], accuracy=best["acc"],
                        place=best["place"] or best["checklist_place"], subId=best["subId"],
                        sent=is_sent, target=next((done[(SITE, day, k)].get("target", "") for k in keys
                                                   if (SITE, day, k) in done), "")))
    obs.sort(key=lambda o: (o["time"] or "", o["species"]))
    return dict(day=day, observations=obs, skipped=dict(why), status=status(),
                geoprivacy=R["geoprivacy"], max_per_batch=int(R["max_per_batch"]))


# ---------- sending ----------

PENDING = lambda: DATA / "inat_pending.json"


def _pending() -> dict:
    try:
        return json.loads(PENDING().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _set_pending(oid: str, obs_id: int | None) -> None:
    d = _pending()
    if obs_id:
        d[oid] = obs_id
    else:
        d.pop(oid, None)
    PENDING().parent.mkdir(parents=True, exist_ok=True)
    PENDING().write_text(json.dumps(d, indent=1), encoding="utf-8")


_TAXA: dict = {}


def taxon_id(sci: str) -> int | None:
    """The iNaturalist taxon of a scientific name (exact match), cached for the session."""
    if sci in _TAXA:
        return _TAXA[sci]
    q = urllib.parse.urlencode(dict(q=sci, rank="species,subspecies", is_active="true", per_page=10))
    r = _call("GET", f"/taxa?{q}", auth=False)
    tid = next((t["id"] for t in r.get("results", []) if t.get("name", "").lower() == sci.lower()), None)
    _TAXA[sci] = tid
    return tid


def _jpeg(path: str, long_side: int) -> bytes:
    from PIL import Image
    with Image.open(path) as im:
        exif = im.info.get("exif")
        im = im.convert("RGB")
        im.thumbnail((long_side, long_side))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=92, **({"exif": exif} if exif else {}))
        return b.getvalue()


def _multipart(fields: dict, name: str, data: bytes) -> tuple[bytes, str]:
    k = uuid.uuid4().hex
    name = "".join(c for c in name if c not in '"\r\n')
    out = b""
    for f, v in fields.items():
        out += f'--{k}\r\nContent-Disposition: form-data; name="{f}"\r\n\r\n{v}\r\n'.encode()
    out += (f'--{k}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            f'Content-Type: image/jpeg\r\n\r\n').encode() + data + f"\r\n--{k}--\r\n".encode()
    return out, f"multipart/form-data; boundary={k}"


def send(sheet: dict, day: str, ids: list, progress=lambda *a, **k: None) -> dict:
    """Sends the observations the user ticked. Returns {sent, photos, failed, links}."""
    from .book import pretty
    from .publish import log, sent
    if not status()["connected"]:
        raise PermissionError("no key")
    R = rules()
    p = plan(sheet, day)
    want = set(ids)
    todo = [o for o in p["observations"] if o["id"] in want and not o["sent"]][: int(R["max_per_batch"])]
    pause = float(R["pause_seconds"])
    out = dict(sent=0, photos=0, failed=[], links=[])
    for i, o in enumerate(todo):
        progress(i, len(todo), o["species"])
        try:
            # a group that grew after it was sent keeps its observation; only the new photo goes
            obs_id = _pending().get(o["id"]) or (int(o["target"]) if str(o["target"]).isdigit() else None)
            if not obs_id:
                tid = taxon_id(o["sci"])
                time.sleep(pause)
                # a fixed uuid: if the reply is lost and this is sent again, iNaturalist keeps one observation
                same = uuid.uuid5(uuid.NAMESPACE_URL, f"natviu-studio:{sheet.get('name') or sheet.get('destination') or ''}:{o['id']}")
                body = {"observation": {
                    "uuid": str(same), "species_guess": o["sci"], **({"taxon_id": tid} if tid else {}),
                    "observed_on_string": o["when"], "latitude": o["lat"], "longitude": o["lon"],
                    "positional_accuracy": o["accuracy"], "geoprivacy": R["geoprivacy"],
                    "captive_flag": False, "place_guess": pretty(o["place"]) if o["place"] else None}}
                r = _call("POST", "/observations", json.dumps(body).encode(), "application/json")
                r = (r.get("results") or [r])[0] if isinstance(r, dict) else r[0]
                obs_id = int(r["id"])
                _set_pending(o["id"], obs_id)
                time.sleep(pause)
            already = sent(sheet)
            for key, f in zip(o["keys"], o["files"]):
                if (SITE, day, key) in already:
                    continue
                data, ctype = _multipart({"observation_photo[observation_id]": obs_id},
                                         Path(f).name, _jpeg(f, int(R["long_side"])))
                _call("POST", "/observation_photos", data, ctype)
                log(sheet, [dict(site=SITE, day=day, key=key, species=o["sci"], target=str(obs_id),
                                 file=Path(f).name, how="api")])
                out["photos"] += 1
                time.sleep(pause)
            _set_pending(o["id"], None)
            out["sent"] += 1
            out["links"].append(f"https://www.inaturalist.org/observations/{obs_id}")
        except PermissionError:
            raise
        except Exception as e:  # one failure does not stop the others; shown to the user
            out["failed"].append(dict(species=o["species"], error=str(e)[:200]))
    progress(len(todo), len(todo), "")
    return out
