from __future__ import annotations
"""Local server for the browser interface: `python -m studio serve`.

Listens only on 127.0.0.1. The photos never leave the computer: the browser asks this server for
thumbnails and the server reads the files from disk.

Two screens in phase 1:
- Organize: expedition sheet (card folder, dates, itinerary typed or imported from eBird), folder
  plan (simulation), run, undo. Uses inventory.py and organize.py, the same code as the command line.
- Library: days, places, thumbnails, large view, metadata, filters, stars. Writes only to
  <destination>/_studio/<day>/ (review.json, species.json, subject.json). Never touches a RAW or an .xmp.
"""
import csv
import io
import json
import os
import re
import subprocess
import sys
import threading
import traceback
from collections import Counter, OrderedDict
from datetime import date, datetime
from pathlib import Path

import yaml
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

from .. import i18n
from ..formats import RAW, exif_cr3
from ..i18n import _
from ..organize import clean, describe, segment_at
from ..paths import DATA, WORK

STATIC = Path(__file__).resolve().parent / "static"
EXPEDITIONS = DATA / "expeditions"
PHOTO_EXT = set(RAW) | {".jpg", ".jpeg"}
DAY_FOLDER = re.compile(r"_(\d{4}-\d{2}-\d{2})$")
SUBFOLDER = re.compile(r"RAW(-\d+)?|JPG")

app = FastAPI(title="Natviu Studio", docs_url=None, redoc_url=None, openapi_url=None)
PORT = 8765


# ---------- safety: only this computer's browser, only pages served by Studio ----------

@app.middleware("http")
async def local_only(request: Request, call_next):
    host = request.headers.get("host", "")
    if host not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
        return JSONResponse({"error": "host"}, status_code=403)   # blocks DNS rebinding
    if request.method != "GET" and request.headers.get("x-studio") != "1":
        return JSONResponse({"error": "origin"}, status_code=403)  # other sites cannot send this header
    return await call_next(request)


# ---------- settings and the current expedition ----------

def settings() -> dict:
    f = DATA / "settings.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        return {}


def save_settings(**changes) -> None:
    s = settings()
    s.update(changes)
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "settings.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")


def sheet_file(name: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name or ""):
        raise HTTPException(400, _("Invalid expedition name."))
    return EXPEDITIONS / f"{name}.yaml"


def current_sheet() -> dict | None:
    name = settings().get("current")
    if not name or not sheet_file(name).exists():
        return None
    return yaml.safe_load(sheet_file(name).read_text(encoding="utf-8"))


def need_sheet() -> dict:
    s = current_sheet()
    if not s:
        raise HTTPException(400, _("Choose or create an expedition first."))
    return s


def plain(x):
    """YAML dates → text, so the browser receives plain JSON."""
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items()}
    if isinstance(x, list):
        return [plain(v) for v in x]
    if isinstance(x, (date, datetime)):
        return x.isoformat()
    return x


# ---------- one long task at a time (reading the card, moving files) ----------

JOB = {"kind": "", "running": False, "done": 0, "total": 0, "error": "", "result": None}
_job_lock = threading.Lock()


def start_job(kind: str, work) -> dict:
    with _job_lock:
        if JOB["running"]:
            raise HTTPException(409, _("Another task is still running. Wait for it to finish."))
        JOB.update(kind=kind, running=True, done=0, total=0, error="", result=None)

    def progress(done, total):
        JOB["done"], JOB["total"] = done, total

    def target():
        try:
            JOB["result"] = work(progress)
        except Exception as e:  # shown to the user; details in the terminal
            traceback.print_exc()
            JOB["error"] = f"{type(e).__name__}: {e}"
        finally:
            JOB["running"] = False

    threading.Thread(target=target, daemon=True).start()
    return dict(JOB)


@app.get("/api/job")
def job():
    return JOB


# ---------- general ----------

@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/state")
def state():
    names = sorted(p.stem for p in EXPEDITIONS.glob("*.yaml")) if EXPEDITIONS.exists() else []
    s = current_sheet()
    return {"language": i18n.language(), "strings": i18n.catalog() if i18n.language() != "en" else {},
            "expeditions": names, "current": settings().get("current") if s else None,
            "sheet": plain(s) if s else None, "job": JOB, "platform": sys.platform}


@app.post("/api/language")
def set_language(body: dict = Body(...)):
    lang = body.get("language")
    if lang not in i18n.LANGUAGES:
        raise HTTPException(400, "language")
    i18n.set_language(lang)
    save_settings(language=lang)
    return state()


@app.post("/api/pick")
def pick(body: dict = Body(...)):
    """Opens the system's own folder or file chooser and returns the path (or null if cancelled)."""
    kind = body.get("kind", "folder")
    prompt = _("Choose the folder") if kind == "folder" else _("Choose the file")
    if sys.platform == "darwin":
        what = "choose folder" if kind == "folder" else "choose file"
        script = f'POSIX path of ({what} with prompt "{prompt}")'
        cmd = ["osascript", "-e", 'tell application "System Events" to activate', "-e", script]
    else:
        fn = "askdirectory" if kind == "folder" else "askopenfilename"
        code = ("import tkinter as t, tkinter.filedialog as f; r=t.Tk(); r.withdraw(); "
                f"r.attributes('-topmost', True); print(f.{fn}(title={prompt!r}) or '')")
        cmd = [sys.executable, "-c", code]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=600).stdout.strip()
    except Exception:
        out = ""
    return {"path": out.rstrip("/") if len(out) > 1 else out or None}


# ---------- Organize ----------

@app.post("/api/itinerary/ebird")
def itinerary_from_ebird(body: dict = Body(...)):
    from ..itinerary import build
    f = Path(body.get("csv") or "")
    if not f.is_file():
        raise HTTPException(400, _("eBird file not found."))
    try:
        r = build(str(f), body["start"], body["end"])
    except KeyError:
        raise HTTPException(400, _("This file does not look like the eBird export (MyEBirdData.csv)."))
    if not r["itinerary"]:
        raise HTTPException(400, _("No eBird checklist between {start} and {end}.", start=body["start"], end=body["end"]))
    return r


@app.post("/api/expedition")
def save_expedition(body: dict = Body(...)):
    """Creates or updates the expedition sheet from the Organize form."""
    missing = {"country": _("Fill in the country."), "state": _("Fill in the state."),
               "start": _("Fill in the first day."), "end": _("Fill in the last day."),
               "parent": _("Choose where to keep the expedition.")}
    for k, msg in missing.items():
        if not str(body.get(k) or "").strip():
            raise HTTPException(400, msg)
    start, end = str(body["start"]), str(body["end"])
    if end < start:
        raise HTTPException(400, _("The end date comes before the start date."))
    photos = [p for p in body.get("photos", []) if p]
    if not photos:
        raise HTTPException(400, _("Choose the folder with the photos."))
    for p in photos + [body["parent"]]:
        if not Path(p).is_dir():
            raise HTTPException(400, _("Folder not found: {path}", path=p))
    name = f"{clean(body['country'])}_{clean(body['state'])}_{start[:7]}"
    itinerary = []
    for d in body.get("itinerary", []):
        segs = [dict(**{"from": str(s.get("from") or "00:00")}, place=clean(s.get("place", "")),
                     hotspot=s.get("hotspot", "")) for s in d.get("segments", []) if s.get("place")]
        if not segs:
            continue
        segs.sort(key=lambda s: s["from"])
        segs[0]["from"] = "00:00"
        itinerary.append(dict(date=str(d["date"]), kind="field",
                              folder=clean(d.get("folder") or segs[0]["place"]), segments=segs))
    if not itinerary:
        raise HTTPException(400, _("The itinerary is empty: give at least one place for one day."))
    old = yaml.safe_load(sheet_file(name).read_text(encoding="utf-8")) if sheet_file(name).exists() else {}
    sheet = dict(old)
    sheet.update(
        expedition=name, title=body.get("title") or old.get("title") or name,
        country=body["country"].strip(), state=body["state"].strip(),
        state_code=body.get("state_code", old.get("state_code", "")),
        ebird_region=body.get("ebird_region") or old.get("ebird_region", ""),
        start=start, end=end, clock_offset_seconds=int(body.get("clock_offset_seconds") or 0),
        destination=str(Path(body["parent"]) / name),
        species_list=old.get("species_list", ""),
        sources=dict(photos=photos, camera_videos=old.get("sources", {}).get("camera_videos", []),
                     phone=old.get("sources", {}).get("phone", [])),
        ignore=old.get("ignore", []), itinerary=itinerary, ebird_csv=body.get("ebird_csv") or old.get("ebird_csv", ""))
    EXPEDITIONS.mkdir(parents=True, exist_ok=True)
    sheet_file(name).write_text(yaml.safe_dump(sheet, allow_unicode=True, sort_keys=False, width=200),
                                encoding="utf-8")
    save_settings(current=name)
    return state()


@app.post("/api/expedition/open")
def open_expedition(body: dict = Body(...)):
    if not sheet_file(body.get("name", "")).exists():
        raise HTTPException(404, _("Expedition not found."))
    save_settings(current=body["name"])
    return state()


@app.post("/api/simulate")
def simulate():
    sheet = need_sheet()

    def work(progress):
        from ..inventory import make
        from ..organize import simulate as plan_it
        make(sheet, DATA / "inventory.csv", 6, progress)
        plan_it(sheet)
        if sheet.get("ebird_csv") and Path(sheet["ebird_csv"]).is_file():
            from ..ebird_import import run as split_checklists
            split_checklists(str(sheet_file(sheet["expedition"])), sheet["ebird_csv"])
        (DATA / "folder_plan_for.txt").write_text(sheet["expedition"], encoding="utf-8")
        return {"expedition": sheet["expedition"]}

    return start_job("simulate", work)


def plan_rows() -> list[dict]:
    f = DATA / "folder_plan.csv"
    return list(csv.DictReader(open(f, encoding="utf-8"))) if f.exists() else []


def plan_owner() -> str:
    f = DATA / "folder_plan_for.txt"
    return f.read_text(encoding="utf-8").strip() if f.exists() else ""


@app.get("/api/plan")
def plan():
    sheet = need_sheet()
    rows = plan_rows()
    if not rows or plan_owner() != sheet["expedition"]:
        return {"exists": False}
    folders = OrderedDict()
    for r in sorted(rows, key=lambda r: (r["day"], r["folder"])):
        if r["action"] != "move" or not r["folder"]:
            continue
        g = folders.setdefault(r["folder"], dict(day=r["day"], folder=r["folder"], sources=[], places=[],
                                                 photos=0, videos=0, sidecars=0))
        cam = Path(r["source"]).parent.name
        if cam not in g["sources"]:
            g["sources"].append(cam)
        if r["place"] and r["place"] not in g["places"]:
            g["places"].append(r["place"])
        if r["source"].lower().endswith((".xmp", ".xml")):
            g["sidecars"] += 1
        elif r["kind"] == "video":
            g["videos"] += 1
        else:
            g["photos"] += 1
    review = Counter(r["reason"].split(":")[0] for r in rows if r["action"] == "review")
    files = [dict(source=r["source"], destination=r["destination"], action=r["action"],
                  reason=describe(r["reason"]) if r["reason"] else "") for r in rows]
    from ..formats import has_raw_sibling
    dests = {r["source"]: r["destination"] for r in rows if r["action"] == "move"}
    apart = sum(1 for o in dests if o.lower().endswith(".xmp") and not has_raw_sibling(o, dests))
    return {"exists": True, "folders": list(folders.values()),
            "review": [dict(code=c, text=describe(c), n=n) for c, n in review.most_common()],
            "moves": len(dests), "waiting": sum(1 for o in dests if Path(o).exists()), "to_review": sum(review.values()), "xmp_apart": apart,
            "destination": sheet["destination"], "files": files}


@app.get("/api/plan.csv")
def plan_csv():
    f = DATA / "folder_plan.csv"
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, filename="folder_plan.csv", media_type="text/csv")


@app.post("/api/run")
def run_plan():
    sheet = need_sheet()
    if plan_owner() != sheet["expedition"] or not plan_rows():
        raise HTTPException(400, _("Simulate the plan first."))

    def work(progress):
        from ..organize import execute
        done, skipped, log = execute(progress)
        return {"moved": done, "skipped": skipped[:50], "n_skipped": len(skipped), "log": log.name}

    return start_job("run", work)


def logs() -> list[Path]:
    return sorted(DATA.glob("organize_log_*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)


@app.get("/api/logs")
def list_logs():
    out = []
    for p in logs():
        lines = list(csv.DictReader(open(p, encoding="utf-8")))
        here = sum(1 for r in lines if Path(r["destination"]).exists())
        out.append(dict(name=p.name, files=len(lines), still_moved=here,
                        when=datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")))
    return out


@app.post("/api/undo")
def undo(body: dict = Body(...)):
    p = DATA / body.get("log", "")
    if p not in logs():
        raise HTTPException(404, _("Log not found."))

    def work(progress):
        from ..organize import put_back
        n, skipped = put_back(p, progress)
        return {"put_back": n, "n_skipped": len(skipped), "skipped": skipped[:50]}

    return start_job("undo", work)


# ---------- Library ----------

def photo_key(p: Path) -> str:
    """Same name rule as the other steps (triage.key): RAW-2/ATC1.ARW is 'ATC1-2'."""
    m = re.fullmatch(r"RAW-(\d+)", p.parent.name)
    return p.stem + (f"-{m.group(1)}" if m else "")


def day_folders(sheet: dict) -> dict:
    dest = Path(sheet["destination"])
    days = {}
    if dest.is_dir():
        for d in sorted(dest.iterdir()):
            m = DAY_FOLDER.search(d.name)
            if d.is_dir() and m and not d.name.startswith(("_", ".")):
                days.setdefault(m.group(1), []).append(d)
    return days


def day_files(sheet: dict, day: str) -> dict:
    """{key: path} of the photos of one day (RAW first; a JPEG with a RAW of the same name is skipped)."""
    files = {}
    for folder in day_folders(sheet).get(day, []):
        for sub in sorted(folder.iterdir()):
            if not (sub.is_dir() and SUBFOLDER.fullmatch(sub.name)):
                continue
            for p in sorted(sub.iterdir()):
                if p.suffix.lower() in PHOTO_EXT and not p.name.startswith("."):
                    k = photo_key(p)
                    if k not in files or (files[k].suffix.lower() in (".jpg", ".jpeg") and p.suffix.lower() in RAW):
                        files[k] = p
    return files


_exif_cache: dict = {}


def exif(p: Path) -> dict:
    """A few EXIF fields, read once per file (read-only)."""
    st = p.stat()
    hit = _exif_cache.get(str(p))
    if hit and hit[0] == st.st_mtime:
        return hit[1]
    try:
        if p.suffix.lower() == ".cr3":
            t = exif_cr3(p)
        else:
            import exifread
            with open(p, "rb") as f:
                t = exifread.process_file(f, details=False)
    except Exception:
        t = {}
    g = lambda *ks: next((str(t[k]) for k in ks if k in t), "")
    info = dict(datetime=g("EXIF DateTimeOriginal", "Image DateTime"),
                model=g("Image Model"), make=g("Image Make"), lens=g("EXIF LensModel"),
                focal=g("EXIF FocalLength"), fnumber=g("EXIF FNumber"), exposure=g("EXIF ExposureTime"),
                iso=g("EXIF ISOSpeedRatings", "EXIF PhotographicSensitivity"))
    try:
        info["datetime"] = datetime.strptime(info["datetime"][:19], "%Y:%m:%d %H:%M:%S").isoformat()
    except ValueError:
        info["datetime"] = ""
    if info["fnumber"] and "/" in info["fnumber"]:
        a, b = info["fnumber"].split("/")
        info["fnumber"] = f"{float(a) / float(b):.1f}".rstrip("0").rstrip(".")
    if info["focal"] and "/" in info["focal"]:
        a, b = info["focal"].split("/")
        info["focal"] = f"{float(a) / float(b):.0f}"
    _exif_cache[str(p)] = (st.st_mtime, info)
    return info


def xmp_stars(p: Path) -> str:
    for ext in (".xmp", ".XMP"):
        x = p.with_suffix(ext)
        if x.exists():
            m = re.search(r'xmp:Rating(?:="|>)(-?\d)', x.read_text(errors="replace"))
            return m.group(1) if m else ""
    return ""


def read_json(f: Path, empty):
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else empty
    except ValueError:
        return empty


@app.get("/api/library")
def library():
    sheet = need_sheet()
    places = {str(d["date"]): d.get("folder", "") for d in sheet.get("itinerary", [])}
    out = []
    for day, folders in day_folders(sheet).items():
        out.append(dict(day=day, folders=[f.name for f in folders], place=places.get(day, "")))
    return {"days": out, "destination": sheet["destination"]}


@app.get("/api/library/{day}")
def library_day(day: str):
    sheet = need_sheet()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise HTTPException(400)
    work = Path(sheet["destination"]) / WORK / day
    review = read_json(work / "review.json", {"photos": {}}).get("photos", {})
    species = read_json(work / "species.json", {})
    subject = read_json(work / "subject.json", {})
    auto = read_json(work / "ratings.json", {})
    by_dest = {r["destination"]: r for r in plan_rows() if r["action"] == "move"}
    itinerary = {str(d["date"]): d for d in sheet.get("itinerary", [])}
    photos = []
    for k, p in day_files(sheet, day).items():
        row = by_dest.get(str(p))
        when = row["datetime"] if row and row["datetime"] else exif(p)["datetime"]
        place = row["place"] if row and row["place"] else ""
        if not place and day in itinerary and when:
            place = segment_at(itinerary[day], when[11:16])["place"]
        rv = review.get(k, {})
        if "stars" in rv:
            stars, origin = rv["stars"], "you"
        elif p.name in auto:
            stars, origin = auto[p.name]["stars"], "automatic"
        else:
            x = xmp_stars(p)
            stars, origin = (int(x), "xmp") if x not in ("", "-1") else (None, "")
        photos.append(dict(key=k, name=p.name, folder=p.parent.parent.name, time=when[11:19] if when else "",
                           datetime=when, place=place, stars=stars, origin=origin,
                           rejected=bool(rv.get("rejected")), landscape=subject.get(k, {}).get("kind") == "landscape",
                           species=species.get(k, "")))
    photos.sort(key=lambda x: (x["datetime"] or "9", x["key"]))
    return {"day": day, "photos": photos}


def _find(day: str, key: str) -> Path:
    sheet = need_sheet()
    p = day_files(sheet, day).get(key)
    if not p:
        raise HTTPException(404, _("Photo not found."))
    return p


@app.get("/api/library/{day}/{key}/info")
def photo_info(day: str, key: str):
    p = _find(day, key)
    x = dict(exif(p))
    x.update(path=str(p), size_mb=round(p.stat().st_size / 1e6, 1),
             xmp="studio" if p.with_suffix(".xmp").exists() and "Natviu" in p.with_suffix(".xmp").read_text(errors="replace")
             else ("user" if p.with_suffix(".xmp").exists() or p.with_suffix(".XMP").exists() else ""))
    return x


def _upright(img: Image.Image, flip: int) -> Image.Image:
    t = {3: Image.ROTATE_180, 5: Image.ROTATE_90, 6: Image.ROTATE_270}.get(flip)
    return img.transpose(t) if t is not None else img


def _open_view(p: Path) -> Image.Image:
    if p.suffix.lower() in (".jpg", ".jpeg"):
        return ImageOps.exif_transpose(Image.open(p)).convert("RGB")
    import rawpy
    with rawpy.imread(str(p)) as r:
        flip = r.sizes.flip
        t = r.extract_thumb()
        if t.format == rawpy.ThumbFormat.JPEG:
            img = Image.open(io.BytesIO(t.data)).convert("RGB")
        else:
            img = Image.fromarray(t.data)
    return _upright(img, flip)


@app.get("/api/thumb/{day}/{key}")
def thumb(day: str, key: str, size: str = "s"):
    """Thumbnail (s, 400 px) or large view (l, 1600 px) from the preview inside the RAW. Cached in _studio."""
    p = _find(day, key)
    side = 1600 if size == "l" else 400
    cache = Path(need_sheet()["destination"]) / WORK / day / "view" / f"{key}_{side}.jpg"
    if not cache.exists() or cache.stat().st_mtime < p.stat().st_mtime:
        img = _open_view(p)
        img.thumbnail((side, side))
        cache.parent.mkdir(parents=True, exist_ok=True)
        img.save(cache, quality=82 if side == 400 else 88)
    return FileResponse(cache, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.post("/api/library/{day}/{key}")
def mark(day: str, key: str, body: dict = Body(...)):
    """Stars, reject, landscape and species chosen by the user. Writes only inside _studio/<day>/."""
    _find(day, key)
    work = Path(need_sheet()["destination"]) / WORK / day
    work.mkdir(parents=True, exist_ok=True)
    if "stars" in body or "rejected" in body:
        rv = read_json(work / "review.json", {"photos": {}})
        it = rv.setdefault("photos", {}).setdefault(key, {})
        if "stars" in body:
            s = body["stars"]
            if s is None:
                it.pop("stars", None)
            elif isinstance(s, int) and 0 <= s <= 5:
                it["stars"] = s
            else:
                raise HTTPException(400, "stars")
        if "rejected" in body:
            it["rejected"] = bool(body["rejected"])
        (work / "review.json").write_text(json.dumps(rv, ensure_ascii=False, indent=1), encoding="utf-8")
    if "landscape" in body:
        sj = read_json(work / "subject.json", {})
        it = sj.setdefault(key, {})
        if body["landscape"]:
            it["kind"] = "landscape"
        else:
            it.pop("kind", None)
            if not it:
                sj.pop(key)
        (work / "subject.json").write_text(json.dumps(sj, ensure_ascii=False, indent=1), encoding="utf-8")
    if "species" in body:
        sp = read_json(work / "species.json", {})
        name = str(body["species"] or "").strip()
        if name:
            sp[key] = name
        else:
            sp.pop(key, None)
        (work / "species.json").write_text(json.dumps(sp, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


def serve(port: int = 8765, open_browser: bool = True) -> int:
    import uvicorn
    import webbrowser
    global PORT
    PORT = port
    url = f"http://127.0.0.1:{port}/"
    print(_("Natviu Studio is open at {url} (press Ctrl+C to close).", url=url), flush=True)
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    return 0
