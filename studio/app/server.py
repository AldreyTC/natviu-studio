"""Local server for the browser interface: `python -m studio serve`.

Listens only on 127.0.0.1. The photos never leave the computer: the browser asks this server for
thumbnails and the server reads the files from disk.

Review from a tablet (tablet.py) is a second server, off until the user turns it on here.

The screens that open a work:
- Folders: looks around the computer like a file browser (read-only) and opens any folder as a work,
  organised or not (`layout: folder` in its sheet; see library.py).
- Organize: expedition sheet (card folder, dates, itinerary typed or imported from eBird), folder
  plan (simulation), run, undo. Uses inventory.py and organize.py, the same code as the command line.
- Library: days, places, thumbnails, large view, metadata, filters, stars. Writes only to
  <destination>/_studio/<day>/ (review.json, species.json, subject.json). Never touches a RAW or an .xmp.
"""
from __future__ import annotations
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
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

from .. import __version__, i18n
from ..i18n import _
from ..library import NO_DATE, day_files, day_folders, day_label, exif, is_loose, loose_index
from ..organize import clean, describe, segment_at
from ..paths import DATA, WORK
from ..species import translate

STATIC = Path(__file__).resolve().parent / "static"
EXPEDITIONS = DATA / "expeditions"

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
    if request.url.path.startswith("/api/browse") and request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        # the folders and photos of the whole computer: never for a page of another site (an <img> there
        # could otherwise ask for a thumbnail). Only here: the browser extension reads other routes.
        return JSONResponse({"error": "origin"}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"   # after an update the browser gets the new screens
    return response


# ---------- settings and the current expedition ----------

_SETTINGS = threading.Lock()


def settings() -> dict:
    f = DATA / "settings.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        return {}


def save_settings(**changes) -> None:
    with _SETTINGS:                         # two requests at once must not lose each other's change
        s = settings()
        s.update(changes)
        DATA.mkdir(parents=True, exist_ok=True)
        tmp = DATA / "settings.json.part"   # whole file or nothing: a crash never leaves it cut in half
        tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, DATA / "settings.json")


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

WRITE = threading.Lock()      # review.json and species.json: the computer and the tablet write them
JOB = {"kind": "", "stage": "", "note": "", "running": False, "done": 0, "total": 0, "error": "", "result": None}
_job_lock = threading.Lock()


def start_job(kind: str, work) -> dict:
    with _job_lock:
        if JOB["running"]:
            raise HTTPException(409, _("Another task is still running. Wait for it to finish."))
        JOB.update(kind=kind, stage="", note="", running=True, done=0, total=0, error="", result=None)

    def progress(done, total, stage=None):
        JOB["done"], JOB["total"] = done, total
        if stage is not None:
            JOB["stage"] = stage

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
            "expeditions": names, "loose": [x["expedition"] for x in sheets() if is_loose(x)],
            "current": settings().get("current") if s else None,
            "sheet": plain(s) if s else None, "job": JOB, "platform": sys.platform, "version": __version__,
            "program": sys.executable if getattr(sys, "frozen", False) else "",   # for "Use with AI"
            "python": "" if getattr(sys, "frozen", False) else sys.executable,
            "source": "" if getattr(sys, "frozen", False) else str(Path(__file__).resolve().parents[2]),
            "headless": HANDOVER is not None}       # served by an AI app, with no window


@app.post("/api/handover")
def handover():
    """The program asks an AI app's windowless Studio to step aside, so the window runs its own."""
    if HANDOVER is None:
        raise HTTPException(400)
    if JOB.get("running"):
        raise HTTPException(409, _("Studio is busy."))
    HANDOVER()
    return {"ok": True}


@app.post("/api/language")
def set_language(body: dict = Body(...)):
    lang = body.get("language")
    if lang not in i18n.LANGUAGES:
        raise HTTPException(400, "language")
    i18n.set_language(lang)
    save_settings(language=lang)
    return state()


PICKER = None   # set by studio/desktop.py: the native chooser of the program's window
HANDOVER = None  # set by studio/mcp_server.py while an AI app serves Studio with no window: stops it


@app.post("/api/pick")
def pick(body: dict = Body(...)):
    """Opens the system's own folder or file chooser and returns the path (or null if cancelled)."""
    kind = body.get("kind", "folder")
    if PICKER:                                   # the installed program: the window's own chooser
        out = PICKER(kind) or ""
        return {"path": out.rstrip("/") if len(out) > 1 else out or None}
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


# ---------- Folders: look around the computer like a file browser, and open any folder as a work ----------

SUBJECTS = ("birds", "travel", "event")     # what the photos are of: says which steps make sense
VIDEO_EXT = {".mp4", ".mov", ".mts", ".avi"}


def sheets() -> list:
    out = []
    for p in sorted(EXPEDITIONS.glob("*.yaml")) if EXPEDITIONS.exists() else []:
        try:
            s = yaml.safe_load(p.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            continue
        if isinstance(s, dict) and s.get("destination"):
            out.append(s)
    return out


def _same(a, b) -> bool:
    return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))


def work_root(path: Path) -> dict:
    """What opening this folder means: {root, layout, day}. The RAW folder of a day, a day folder and
    the expedition folder all open the same expedition; a folder inside a work opens that work; any
    other folder is opened as it is."""
    from ..library import DAY_FOLDER, SUBFOLDER, is_day_folder
    if SUBFOLDER.fullmatch(path.name) and is_day_folder(path.parent):
        return dict(root=path.parent.parent, layout="expedition", day=DAY_FOLDER.search(path.parent.name).group(1))
    if is_day_folder(path):
        return dict(root=path.parent, layout="expedition", day=DAY_FOLDER.search(path.name).group(1))
    try:
        if any(c.is_dir() and is_day_folder(c) for c in path.iterdir()):
            return dict(root=path, layout="expedition", day="")
    except OSError:
        pass
    for a in [path, *list(path.parents)[:4]]:
        if (a / WORK).is_dir():
            loose = (a / WORK / "index.json").exists() or any(_same(x["destination"], a) and is_loose(x) for x in sheets())
            return dict(root=a, layout="folder" if loose else "expedition", day="")
    return dict(root=path, layout="folder", day="")


def _is_photo(name: str) -> bool:
    from ..library import PHOTO_EXT
    return not name.startswith(".") and os.path.splitext(name)[1].lower() in PHOTO_EXT


def _count(d: str) -> int:
    """Photos right inside a folder, plus those in its RAW and JPG folders (a day folder)."""
    from ..library import SUBFOLDER
    n = 0
    try:
        with os.scandir(d) as it:
            for e in it:
                if e.is_file() and _is_photo(e.name):
                    n += 1
                elif e.is_dir() and SUBFOLDER.fullmatch(e.name):
                    with os.scandir(e.path) as sub:
                        n += sum(1 for x in sub if x.is_file() and _is_photo(x.name))
    except OSError:
        pass
    return n


def _places() -> list:
    """Where to start looking: the disks and the usual folders of the user."""
    out = []
    if sys.platform == "darwin":
        vols = Path("/Volumes")
        system = {"Recovery", "Preboot", "VM", "Update", "xarts", "Hardware", "iSCPreboot"}    # macOS's own
        out += [dict(name=v.name, path=str(v), kind="disk") for v in sorted(vols.iterdir())
                if not v.name.startswith(".") and v.name not in system] if vols.is_dir() else []
    elif os.name == "nt":
        import string
        out += [dict(name=f"{c}:", path=f"{c}:\\", kind="disk") for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]
    else:
        out.append(dict(name="/", path="/", kind="disk"))
        for base in (Path("/media") / os.environ.get("USER", ""), Path("/mnt")):
            out += [dict(name=v.name, path=str(v), kind="disk") for v in sorted(base.iterdir()) if v.is_dir()] if base.is_dir() else []
    home = Path.home()
    for name, label in (("", _("Home")), ("Desktop", _("Desktop")), ("Documents", _("Documents")), ("Pictures", _("Pictures"))):
        p = home / name if name else home
        if p.is_dir():
            out.append(dict(name=label, path=str(p), kind="folder"))
    return out


def _sort(name: str):
    return [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)", name)]


def _folder(path: str) -> Path:
    """A folder given by the interface: its whole path, tidied (no "..")."""
    try:
        p = Path(path).expanduser()
        if path and p.is_absolute() and p.is_dir():
            return Path(os.path.abspath(p))
    except (OSError, RuntimeError, ValueError):     # a name too long, "~nobody", a NUL character
        pass
    raise HTTPException(404, _("Folder not found: {path}", path=path[:200]))


@app.get("/api/browse")
def browse(path: str = ""):
    """One folder of the computer: its folders and photos. Read-only; nothing is written beside them."""
    works = [dict(name=x["expedition"], title=x.get("title") or x["expedition"], path=str(x["destination"]),
                  subject=x.get("subject") or "birds", there=Path(str(x["destination"])).is_dir()) for x in sheets()]
    base = dict(places=_places(), works=works, last=settings().get("browse", ""))
    if not path:
        return dict(base, path="", folders=[], photos=[], crumbs=[], work=None)
    p = _folder(path)
    folders, photos, names, videos = [], [], set(), 0
    try:
        with os.scandir(p) as it:
            entries = sorted(it, key=lambda e: _sort(e.name))
    except PermissionError:
        raise HTTPException(403, _("Studio is not allowed to read this folder. Allow it in the system's privacy settings, or choose another folder."))
    except OSError as e:
        raise HTTPException(400, f"{type(e).__name__}: {e}")
    for e in entries:
        if e.name.startswith((".", "$")) or e.name == WORK:
            continue
        try:
            is_dir = e.is_dir()
        except OSError:
            continue
        names.add(e.name)
        if is_dir:
            folders.append(dict(name=e.name, path=e.path, photos=_count(e.path)))
        elif _is_photo(e.name):
            photos.append(dict(name=e.name))
        elif os.path.splitext(e.name)[1].lower() in VIDEO_EXT:
            videos += 1
    if len(photos) <= 4000:                       # stars already in the .xmp files, as other programs show them
        for ph in photos:
            stem = os.path.splitext(ph["name"])[0]
            if stem + ".xmp" in names or stem + ".XMP" in names:
                x = xmp_stars(p / ph["name"])
                ph["stars"] = int(x) if x not in ("", "-1") else None
                ph["rejected"] = x == "-1"
    crumbs, q = [], p
    while True:
        crumbs.append(dict(name=q.name or str(q), path=str(q)))
        if q.parent == q:
            break
        q = q.parent
    w = work_root(p)
    saved = next((x for x in sheets() if _same(x["destination"], w["root"])), None)
    inside = sum(f["photos"] for f in folders)
    work = dict(root=str(w["root"]), layout=w["layout"], day=w["day"], name=w["root"].name,
                saved=saved["expedition"] if saved else "", subject=(saved or {}).get("subject") or "", animals=(saved or {}).get("animals") or "birds",
                country=(saved or {}).get("country") or "",
                usable=bool(photos or inside or w["layout"] == "expedition" or saved))
    save_settings(browse=str(p))
    return dict(base, path=str(p), name=p.name or str(p), parent=str(p.parent) if p.parent != p else "",
                crumbs=crumbs[::-1], folders=folders, photos=photos, videos=videos, work=work)


def _browse_photo(path: str) -> Path:
    p = Path(path)
    if not _is_photo(p.name) or not p.is_file():
        raise HTTPException(404, _("Photo not found."))
    return p


_trimmed = False


def _trim_cache(folder: Path, keep_mb: int = 700, limit_mb: int = 1000) -> None:
    """The thumbnails of the Folders screen live in the data folder; the oldest go when it grows."""
    files = sorted((f for f in folder.glob("*.jpg")), key=lambda f: f.stat().st_mtime)
    total = sum(f.stat().st_size for f in files)
    if total < limit_mb * 1e6:
        return
    for f in files:
        total -= f.stat().st_size
        f.unlink(missing_ok=True)
        if total < keep_mb * 1e6:
            break


@app.get("/api/browse/thumb")
def browse_thumb(path: str, size: str = "s"):
    """Thumbnail (s) or large view (l) of any photo on the computer, from the preview inside the file.
    Cached in the data folder: nothing is written beside the photos."""
    import hashlib
    global _trimmed
    p = _browse_photo(path)
    side = 1600 if size == "l" else 400
    folder = DATA / "cache" / "browse"
    cache = folder / (hashlib.sha1(f"{p}|{p.stat().st_mtime}|{side}".encode()).hexdigest() + ".jpg")
    if not cache.exists():
        try:
            img = _open_view(p)
        except Exception:
            raise HTTPException(415, _("This file could not be read."))
        img.thumbnail((side, side))
        folder.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(f".{threading.get_ident()}.tmp")
        img.save(tmp, "JPEG", quality=82 if side == 400 else 88)
        os.replace(tmp, cache)
        if not _trimmed:
            _trimmed = True
            threading.Thread(target=_trim_cache, args=(folder,), daemon=True).start()
    return FileResponse(cache, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.get("/api/browse/info")
def browse_info(path: str):
    p = _browse_photo(path)
    x = dict(exif(p))
    stars = xmp_stars(p)
    x.update(path=str(p), name=p.name, size_mb=round(p.stat().st_size / 1e6, 1), stars=int(stars) if stars not in ("", "-1") else None,
             xmp="studio" if p.with_suffix(".xmp").exists() and "Natviu" in p.with_suffix(".xmp").read_text(errors="replace")
             else ("user" if p.with_suffix(".xmp").exists() or p.with_suffix(".XMP").exists() else ""))
    return x


def _sheet_for(root: Path, layout: str, subject: str, country: str) -> dict:
    """The sheet of a folder opened as a work: the saved one, or a new one. For an expedition that is
    already organised, the country, the state, the dates and the places come from its folder names."""
    from ..library import DAY_FOLDER, is_day_folder
    saved = next((x for x in sheets() if _same(x["destination"], root)), None)
    if saved:
        return saved
    name = base = clean(root.name) or "work"
    n = 1
    while sheet_file(name).exists():
        n += 1
        name = f"{base}-{n}"
    sheet = dict(expedition=name, title=root.name, subject=subject, country=country, state="", country_code="",
                 ebird_region="", start="", end="", clock_offset_seconds=0, destination=str(root),
                 sources=dict(photos=[], camera_videos=[], phone=[]), ignore=[], itinerary=[])
    if layout == "folder":
        sheet["layout"] = "folder"
        return sheet
    m = re.fullmatch(r"(.+?)_(.+)_\d{4}-\d{2}", root.name)
    if m:
        sheet.update(country=country or m.group(1).replace("-", " "), state=m.group(2).replace("-", " "))
    state = clean(sheet["state"])
    days = OrderedDict()
    for d in sorted(c for c in root.iterdir() if c.is_dir() and is_day_folder(c)):
        day = DAY_FOLDER.search(d.name).group(1)
        place = d.name[:-11]
        if state and place.startswith(state + "_"):
            place = place[len(state) + 1:]
        days.setdefault(day, dict(date=day, kind="field", folder=place,
                                  segments=[{"from": "00:00", "place": place, "hotspot": ""}]))
    sheet.update(itinerary=[days[d] for d in sorted(days)], start=min(days, default=""), end=max(days, default=""))
    return sheet


def _write_sheet(sheet: dict) -> None:
    EXPEDITIONS.mkdir(parents=True, exist_ok=True)
    sheet_file(sheet["expedition"]).write_text(yaml.safe_dump(sheet, allow_unicode=True, sort_keys=False, width=200),
                                               encoding="utf-8")


@app.post("/api/work/open")
def work_open(body: dict = Body(...)):
    """Opens a folder as a work, organised or not. Nothing is moved or renamed: Studio only keeps its
    notes in the _studio folder inside it. {path, subject?, country?}"""
    path = _folder(str(body.get("path") or ""))
    try:
        w = work_root(path)
    except OSError:
        raise HTTPException(403, _("Studio is not allowed to read this folder. Allow it in the system's privacy settings, or choose another folder."))
    subject = body.get("subject") if body.get("subject") in SUBJECTS else "birds"
    sheet = _sheet_for(w["root"], w["layout"], subject, str(body.get("country") or "").strip())
    if not sheet_file(sheet["expedition"]).exists():
        if not os.access(w["root"], os.W_OK):
            raise HTTPException(400, _("Studio cannot write in this folder (a memory card or a read-only disk?). Copy the photos to your computer first, or use Organise."))
        _write_sheet(sheet)
    save_settings(current=sheet["expedition"])
    scanning = False
    if is_loose(sheet):
        def work(progress):
            days = sorted({e["day"] for e in loose_index(sheet, progress).values()} - {NO_DATE})
            with WRITE:
                # the sheet as it is now: the subject or the country may have been changed meanwhile
                f = sheet_file(sheet["expedition"])
                now = yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else None
                if now and days and (str(now.get("start")) != days[0] or str(now.get("end")) != days[-1]):
                    now.update(start=days[0], end=days[-1])
                    _write_sheet(now)
            return {"days": len(days)}
        try:
            start_job("scan", work)
            scanning = True
        except HTTPException:
            pass                                    # another task is running: the dates are read on the way
    return dict(state(), day=w["day"], scanning=scanning)


@app.post("/api/work/update")
def work_update(body: dict = Body(...)):
    """Changes what the current work is of, or its country (the species list depends on it)."""
    sheet = need_sheet()
    if "subject" in body:
        if body["subject"] not in SUBJECTS:
            raise HTTPException(400, "subject")
        sheet["subject"] = body["subject"]
    if "animals" in body:                    # "birds" (the default) or "any": what the stars look for
        if body["animals"] not in ("birds", "any"):
            raise HTTPException(400, "animals")
        sheet["animals"] = body["animals"]
    if "country" in body:
        from ..species import country_code
        country = str(body["country"] or "").strip()
        if not country_code(dict(country=country)):
            raise HTTPException(400, _("Studio does not know this country. Type its name or its two-letter code (for example BR)."))
        sheet.update(country=country, country_code="")
    _write_sheet(sheet)
    return state()


@app.post("/api/steps")
def run_steps(body: dict = Body(...)):
    """Stars, with or without the species, for one day, some days or the whole work: one task in the
    background. What a step needs first is done on the way (finding the subject comes before both).
    Species are for works of birds only; the stars of the other works follow rules/stars_people.yaml.
    {days: [..] or "all", species: bool}"""
    sheet = need_sheet()
    from ..export import with_species
    birds = with_species(sheet)            # travel and event photos get stars (people.py), no species
    every = list(day_folders(sheet))
    asked = body.get("days")
    days = every if asked in (None, "all") else [_day(str(d)) for d in (asked if isinstance(asked, list) else [])]
    days = [d for d in days if d in every]
    if not days:
        raise HTTPException(400, _("No photo found in this work."))
    species = birds and bool(body.get("species"))
    if species:
        from ..identify import day_checklists
        from ..species import country_code
        if not country_code(sheet, [c.get("region", "") for d in days for c in day_checklists(d)]):
            raise HTTPException(400, _("Say in which country the photos were taken: the species list depends on it."))

    def work(progress):
        from ..identify import make as identify
        from ..rate import make as rate
        from ..triage import make as triage
        stars = Counter()
        for n, d in enumerate(days, 1):
            JOB["note"] = f"{n}/{len(days)}" if len(days) > 1 else ""
            if not day_files(sheet, d):
                continue
            triage(sheet, d, lambda a, b: progress(a, b, "birds" if birds else "photos"))
            if species:
                progress(0, 0, "species")
                identify(sheet, d, lambda a, b: progress(a, b, "species"))
            progress(0, 0, "stars")
            stars.update(rate(sheet, d))
        return {"days": len(days), "stars": dict(stars), "species": species}

    return start_job("identify", work)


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
    event = body.get("subject") == "event"       # a wedding, a party, a job: no country, no state, no itinerary needed
    missing = {"country": _("Fill in the kind of event or the client.") if event else _("Fill in the country."),
               "state": _("Fill in the name of the event.") if event else _("Fill in the state."),
               "start": _("Fill in the first day."), "end": _("Fill in the last day."),
               "parent": _("Choose where to keep the event.") if event else _("Choose where to keep the expedition.")}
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
        if not segs and event:               # an event day with no part named: one folder for the day
            segs = [dict(**{"from": "00:00"}, place=clean(_("Event")), hotspot="")]
        if not segs:
            continue
        segs.sort(key=lambda s: s["from"])
        segs[0]["from"] = "00:00"
        if event:                            # each part of the day gets its own folder
            for g in segs:
                g["folder"] = g["place"]
        itinerary.append(dict(date=str(d["date"]), kind="field",
                              folder=clean(d.get("folder") or segs[0]["place"]), segments=segs))
    if not itinerary:
        raise HTTPException(400, _("The itinerary is empty: give at least one place for one day."))
    old = yaml.safe_load(sheet_file(name).read_text(encoding="utf-8")) if sheet_file(name).exists() else {}
    sheet = dict(old)
    sheet.pop("layout", None)            # what Organise builds is always an expedition of day folders
    sheet.update(
        expedition=name, title=body.get("title") or old.get("title") or name,
        subject=body.get("subject") if body.get("subject") in SUBJECTS else old.get("subject") or "birds",
        country=body["country"].strip(), state=body["state"].strip(),
        country_code=old.get("country_code", ""),
        ebird_region=body.get("ebird_region") or old.get("ebird_region", ""),
        start=start, end=end, clock_offset_seconds=int(body.get("clock_offset_seconds") or 0),
        destination=str(Path(body["parent"]) / name),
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
        rows = plan_rows()
        done, skipped, log = execute(progress)
        from ..library import carry_notes
        carried = carry_notes(sheet, rows)      # stars and species given before organising go along
        return {"moved": done, "skipped": skipped[:50], "n_skipped": len(skipped), "log": log.name, "carried": carried}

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
    loose = is_loose(sheet)
    count = Counter(e["day"] for e in loose_index(sheet).values()) if loose else {}
    for day, folders in day_folders(sheet).items():
        out.append(dict(day=day, folders=[f.name for f in folders], place=places.get(day, ""),
                        undated=day == NO_DATE, photos=count.get(day, 0)))
    return {"days": out, "destination": sheet["destination"], "loose": loose}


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
    ids = read_json(work / "ids.json", {})
    cc, lang = ids.get("country", ""), i18n.language()
    by_dest = {r["destination"]: r for r in plan_rows() if r["action"] == "move"}
    itinerary = {str(d["date"]): d for d in sheet.get("itinerary", [])}
    from .. import develop as dv
    marks = dv.marks(sheet, day)
    photos = []
    for k, p in day_files(sheet, day).items():
        row = by_dest.get(str(p))
        when = row["datetime"] if row and row["datetime"] else exif(p)["datetime"]
        place = row["place"] if row and row["place"] else ""
        if not place and day in itinerary and when:
            place = segment_at(itinerary[day], when[11:16])["place"]
        rv, why = review.get(k, {}), ""
        if "stars" in rv:
            stars, origin = rv["stars"], "you"
        elif k + p.suffix in auto:
            stars, origin, why = auto[k + p.suffix]["stars"], "automatic", auto[k + p.suffix].get("reason", "")
        else:
            x = xmp_stars(p)
            stars, origin = (int(x), "xmp") if x not in ("", "-1") else (None, "")
        photos.append(dict(key=k, name=p.name, folder=day_label(sheet, p, day), time=when[11:19] if when else "",
                           datetime=when, place=place, stars=stars, origin=origin, why=why,
                           rejected=bool(rv.get("rejected")), landscape=subject.get(k, {}).get("kind") == "landscape",
                           develop=marks.get(k, {}).get("develop", False), develop_yours=marks.get(k, {}).get("yours", False),
                           record=marks.get(k, {}).get("record", False),
                           species=translate(species.get(k, ""), cc, lang), suggested=suggestion(ids, k)))
    photos.sort(key=lambda x: (x["datetime"] or "9", x["key"]))
    return {"day": day, "photos": photos}


def suggestion(ids: dict, key: str) -> str:
    """The model's suggestion for a photo (empty when it has no idea)."""
    sc = ids.get("scenes", {}).get(str(ids.get("photos", {}).get(key, "")))
    return translate(sc["top"][0]["sci"], ids.get("country", ""), i18n.language()) if sc and sc["confidence"] != "no_id" else ""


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
        try:
            img = _open_view(p)
        except Exception:                           # a cut or empty file, or not a photo at all
            raise HTTPException(415, _("This file could not be read."))
        img.thumbnail((side, side))
        cache.parent.mkdir(parents=True, exist_ok=True)
        img.save(cache, quality=82 if side == 400 else 88)
    return FileResponse(cache, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.post("/api/library/{day}/{key}")
def mark(day: str, key: str, body: dict = Body(...)):
    """Stars, reject, landscape, the "develop" mark ({"develop": true/false, or null = automatic again})
    and species chosen by the user. Writes only inside _studio/<day>/."""
    _find(day, key)
    work = Path(need_sheet()["destination"]) / WORK / day
    work.mkdir(parents=True, exist_ok=True)
    with WRITE:
        _mark(work, key, body)
        # once the day has its automatic stars (with or without the species)
        if "rejected" in body and (work / "triage.csv").exists() and (work / "ratings.json").exists():
            from ..rate import make as rate
            rate(need_sheet(), day)     # a discarded photo gives its 4★/5★ to the next best one
    from .. import develop as dv
    m = dv.marks(need_sheet(), day).get(key, {})   # stars and discard change the automatic "develop"
    return {"ok": True, "develop": m.get("develop", False), "develop_yours": m.get("yours", False),
            "record": m.get("record", False)}


def _mark(work: Path, key: str, body: dict) -> None:
    if "stars" in body or "rejected" in body or "develop" in body:
        rv = read_json(work / "review.json", {"photos": {}})
        it = rv.setdefault("photos", {}).setdefault(key, {})
        if "stars" in body:
            s = body["stars"]
            if s is None:
                it.pop("stars", None)
            elif isinstance(s, int) and not isinstance(s, bool) and 0 <= s <= 5:
                it["stars"] = s
            else:
                raise HTTPException(400, "stars")
        if "rejected" in body:
            it["rejected"] = bool(body["rejected"])
        if "develop" in body:
            if body["develop"] is None:
                it.pop("develop", None)
            else:
                it["develop"] = bool(body["develop"])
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


# ---------- Identify: find the birds, suggest the species, batch stars ----------

def _day(day: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise HTTPException(400)
    return day


def export_name(sheet: dict, species: str, place: str, key: str, day: str) -> str:
    """The name the edited JPEG will get (rules/names.yaml). The RAW keeps its name."""
    from ..export import edited_name
    return edited_name(sheet, species, place or "", key, day)


@app.post("/api/identify/{day}")
def identify_day(day: str):
    """Finds the birds, suggests the species and gives the batch stars (one task, in the background)."""
    sheet = need_sheet()
    _day(day)
    if not day_files(sheet, day):
        raise HTTPException(400, _("No photo in the folders of {day}.", day=day))

    def work(progress):
        from ..identify import make as identify
        from ..rate import make as rate
        from ..triage import make as triage
        triage(sheet, day, lambda d, t: progress(d, t, "birds"))
        progress(0, 0, "species")
        identify(sheet, day, lambda d, t: progress(d, t, "species"))
        progress(0, 0, "stars")
        return {"stars": rate(sheet, day)}

    return start_job("identify", work)


@app.post("/api/identify/{day}/where")
def identify_where(day: str, body: dict = Body(...)):
    """{"region": "BR-SP" or "", "all": bool}: the state where the photos of a day with no eBird checklist
    were taken. With "all", every day of the work that has no checklist gets it."""
    from ..identify import day_checklists, set_day_region
    sheet = need_sheet()
    _day(day)
    days = [day]
    if body.get("all"):
        days += [d for d in day_folders(sheet) if d != day and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) and not day_checklists(d)]
    try:
        for d in days:
            set_day_region(sheet, d, str(body.get("region") or ""))
    except ValueError:
        raise HTTPException(400, _("This place or date is not valid."))
    return {"days": len(days)}


@app.get("/api/identify/{day}")
def identify_view(day: str):
    sheet = need_sheet()
    work = Path(sheet["destination"]) / WORK / _day(day)
    lang = i18n.language()
    from ..identify import day_checklists
    lists = day_checklists(day)
    from ..identify import day_region
    from ..species import country_code, regions
    cc = country_code(sheet, [c.get("region", "") for c in lists])
    base = dict(day=day, checklists=len(lists),
                checklist_species=len({e["sci"] for c in lists for e in c.get("species", [])}),
                photos=len(day_files(sheet, day)),
                # with no checklist, the user can say the state: its species then weigh more
                region=day_region(sheet, day), regions=regions(cc) if cc and not lists else [])
    if not (work / "triage.csv").exists() or not (work / "ids.json").exists():
        return dict(base, ran=False)
    tri = list(csv.DictReader(open(work / "triage.csv", encoding="utf-8")))
    ids = read_json(work / "ids.json", {})
    auto = read_json(work / "ratings.json", {})
    review = read_json(work / "review.json", {"photos": {}}).get("photos", {})
    cc = ids.get("country", "")
    confirmed = {k: translate(v, cc, lang) for k, v in read_json(work / "species.json", {}).items()}
    from .. import groups as G
    chosen_group = read_json(work / "groups.json", {})
    scenes = OrderedDict()
    for r in tri:
        k = Path(r["file"]).stem
        g = str(ids.get("photos", {}).get(k, r["scene"]))
        sc = scenes.setdefault(g, dict(scene=g, time=r["datetime"][11:19], place=r["place"],
                                                keys=[], birds=[]))
        sc["keys"].append(k)
        if r["bird"] == "yes":
            sc["birds"].append(k)
    stars_of = lambda k, f: review.get(k, {}).get("stars", auto.get(f, {}).get("stars"))
    files = {Path(r["file"]).stem: r["file"] for r in tri}
    from .. import develop as dv
    marks = dv.marks(sheet, day)
    out, counts = [], Counter()
    for sc in scenes.values():
        info = ids.get("scenes", {}).get(sc["scene"])
        best = max(sc["birds"] or sc["keys"], key=lambda k: (stars_of(k, files[k]) or 0, auto.get(files[k], {}).get("score") or 0))
        whose = sc["birds"] or sc["keys"]
        per_photo = {k: confirmed[k] for k in sc["keys"] if confirmed.get(k)}
        names = {confirmed.get(k, "") for k in whose}
        mine = names.pop() if len(names) == 1 else ""
        if not mine and "" not in names:           # every photo confirmed, with different names
            mine = " + ".join(sorted(names))
            names = set()
        top = [dict(name=translate(t["sci"], cc, lang), sci=t["sci"], p=t["p"], on_list=t["on_list"]) for t in (info or {}).get("top", [])]
        current = mine or (top[0]["name"] if info and info["namable"] else "")
        sides = None                               # what the model said and what is on the checklist
        if info and "model" in info:
            on = info["list"]
            sides = dict(model=translate(info["model"]["sci"], cc, lang), model_p=info["model"]["p"],
                         list=translate(on["sci"], cc, lang) if on["sci"] else "",
                         also=[translate(s, cc, lang) for s in on.get("also", [])],
                         doubt=on["doubt"], at_time=on["at_time"], replaced=on["how"] not in ("", "same"))
        status = "confirmed" if mine else ("suggested" if current else ("no_bird" if not sc["birds"] else "pending"))
        if all(review.get(k, {}).get("rejected") for k in sc["keys"]):
            status = "discarded"                   # every photo of the scene discarded: nothing to check
        counts[status] += 1
        ai_group = (info or {}).get("group", "")   # BioCLIP's, only when the scene does not look like a bird
        if mine:                                   # the user's group ('' = a bird)
            gs = {chosen_group.get(k, "") for k in whose}
            group = gs.pop() if len(gs) == 1 else ""
        else:
            group = ai_group
        out.append(dict(sc, best=best, top=top, sides=sides, confidence=(info or {}).get("confidence", ""),
                        group=group, group_label=G.label(group, lang) if group else "", group_suggested=bool(group and not mine),
                        ai_group=ai_group, ai_group_label=G.label(ai_group, lang) if ai_group else "",
                        group_p=(info or {}).get("group_p"), group_top=(info or {}).get("group_top", []),
                        namable=bool(info and info["namable"]), confirmed=mine, mixed=len(names) > 0,
                        current=current, status=status,
                        file_name=export_name(sheet, per_photo.get(best) or current, sc["place"], best, day),
                        names=per_photo, photo_groups={k: chosen_group[k] for k in sc["keys"] if chosen_group.get(k)},
                        rejected=[k for k in sc["keys"] if review.get(k, {}).get("rejected")],
                        stars={k: stars_of(k, files[k]) for k in sc["keys"]},
                        develop={k: marks.get(k, {}).get("develop", False) for k in sc["keys"]},
                        develop_yours=[k for k in sc["keys"] if marks.get(k, {}).get("yours")],
                        record=[k for k in sc["keys"] if marks.get(k, {}).get("record")]))
    species = OrderedDict()
    for sc in out:
        split = len(set(sc["names"].values())) > 1 and sc["status"] == "confirmed"
        for name in (sorted(set(sc["names"].values())) if split else [sc["current"]] if sc["current"] else []):
            g = species.setdefault(name, dict(name=name, scenes=0, photos=0, best=sc["best"],
                                              confirmed=True, on_list=False))
            g["scenes"] += 1
            g["photos"] += sum(1 for k in sc["birds"] if not split or sc["names"].get(k) == name)
            g["confirmed"] &= sc["status"] == "confirmed"
            g["on_list"] |= bool(sc["top"] and sc["top"][0]["name"] == name and sc["top"][0]["on_list"])
            mine_best = max((k for k in sc["keys"] if not split or sc["names"].get(k) == name),
                            key=lambda k: sc["stars"].get(k) or 0, default=sc["best"])
            if (sc["stars"].get(mine_best) or 0) > (sc["stars"].get(g["best"]) or 0):
                g["best"] = mine_best
    all_stars = Counter()
    for k, f in files.items():
        v = review.get(k, {}).get("stars", auto.get(f, {}).get("stars"))
        all_stars["none" if v is None else str(v)] += 1
    return dict(base, ran=True, country=ids.get("country", ""), scenes=out, groups=G.labels(lang),
                used_region=ids.get("region", ""), region_species=ids.get("region_species", 0),
                approved=read_json(work / "review.json", {}).get("approved") or {},
                species=sorted(species.values(), key=lambda g: g["name"]),
                counts=dict(counts), stars=dict(all_stars), with_bird=sum(len(s["birds"]) for s in out))


@app.post("/api/identify/{day}/confirm")
def confirm_species(day: str, body: dict = Body(...)):
    """Confirms or changes the species of scenes. {scene, species, group?, keys?} or {accept_suggestions: true}.
    keys: only these photos of the scene (two species in one scene)."""
    sheet = need_sheet()
    work = Path(sheet["destination"]) / WORK / _day(day)
    with WRITE:
        return _confirm(sheet, work, day, body)


def _confirm(sheet: dict, work: Path, day: str, body: dict) -> dict:
    view = identify_view(day)
    if not view.get("ran"):
        raise HTTPException(400, _("Identify the day first."))
    sp = read_json(work / "species.json", {})
    if body.get("accept_suggestions"):
        targets = [(s, s["current"]) for s in view["scenes"] if s["status"] == "suggested"]
        only = None
    else:
        s = next((x for x in view["scenes"] if x["scene"] == str(body.get("scene"))), None)
        if not s:
            raise HTTPException(404, _("Scene not found."))
        targets = [(s, str(body.get("species") or "").strip())]
        only = body.get("keys")                    # one photo (or some) of the scene, not the whole scene
        if only is not None:
            if not isinstance(only, list) or not only or any(str(k) not in s["keys"] for k in only):
                raise HTTPException(400, _("Photo not found."))
            only = [str(k) for k in only]
    from .. import groups as G
    from ..species import entry
    gj = read_json(work / "groups.json", {})
    sj = read_json(work / "subject.json", {})
    cc = view.get("country", "")
    asked = str(body.get("group") or "")
    if asked and asked != "bird" and asked not in G.rules()["groups"]:
        raise HTTPException(400, _("Unknown group."))
    for s, name in targets:
        if asked == "bird" or (not asked and name and entry(name, cc)):
            group = ""
        elif asked:
            group = asked
        elif name:                 # a name Studio does not know as a bird: its group, else the scene's, else other
            group = G.find(name, cc) or (s["group"] if s["status"] == "confirmed" and s["group"] else "") or "other"
        else:
            group = ""
        if group and not name:
            name = G.label(group)
        keys = only or s["birds"] or s["keys"]
        if body.get("accept_suggestions"):        # never over a photo the user named apart
            keys = [k for k in keys if not sp.get(k)]
        for k in keys:
            if gj.get(k) == "landscape" and group != "landscape" and sj.get(k, {}).get("kind") == "landscape":
                sj[k].pop("kind")           # was set here, from the group: undo it with the group
            if name:
                sp[k] = name
            else:
                sp.pop(k, None)
            if name and group:
                gj[k] = group
            else:
                gj.pop(k, None)
            if group == "landscape":
                sj.setdefault(k, {})["kind"] = "landscape"
    (work / "species.json").write_text(json.dumps(sp, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "groups.json").write_text(json.dumps(gj, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "subject.json").write_text(json.dumps(sj, ensure_ascii=False, indent=1), encoding="utf-8")
    from ..rate import make as rate
    rate(sheet, day)            # the 5★ go to the best photo of each species: recount
    return {"changed": len(targets)}


@app.post("/api/identify/{day}/xmp")
def write_day_xmp(day: str):
    sheet = need_sheet()
    _day(day)

    def work(progress):
        from ..rate import write_xmp
        return write_xmp(sheet, day, progress)

    return start_job("xmp", work)


@app.get("/api/species")
def species_names(lang: str = ""):
    """Names of the country's species, for the field where the user changes the species.
    lang: another language's names, only when already on this computer (to read a name typed in it)."""
    sheet = need_sheet()
    from ..species import country_code, load
    folder = DATA / "ebird_checklists"
    regions = [c.get("region", "") for f in (sorted(folder.glob("*.json"))[:1] if folder.is_dir() else [])
               for c in read_json(f, {}).get("checklists", [])]
    cc = country_code(sheet, regions)
    if not cc:
        return {"names": []}
    other = lang in ("en", "pt") and lang != i18n.language()
    lang = lang if other else i18n.language()
    try:
        lst = load(cc, lang, download=not other)
    except RuntimeError:
        return {"names": []}
    from ..species import display
    names = [dict(name=display(e, lang), sci=e["sci"], en=e.get("en", "")) for e in lst]
    from .. import groups as G
    for g in G.rules()["groups"]:          # other groups, when their list was already downloaded
        listed = G.species(cc, g, lang, download=False)
        names += [dict(name=G.display(e, lang), sci=e["sci"], en=e["en"], group=g) for e in (listed or {}).get("list", [])
                  if not e["snake"]]
    return {"names": names}


# ---------- Develop: adjust, preview and export the JPEGs ----------

def _dev_raw(sheet: dict, day: str, key: str) -> Path:
    p = day_files(sheet, _day(day)).get(key)
    if not p or p.suffix.lower() in (".jpg", ".jpeg"):
        raise HTTPException(404, _("Photo not found."))
    return p


@app.get("/api/develop/{day}")
def develop_view(day: str, min_stars: int = 5):
    from .. import develop as dv
    sheet = need_sheet()
    _day(day)
    cli, _env = dv.engine()
    data = dv.load(sheet, day)
    notes = dv.day_notes(sheet, day)        # read once, not once per photo
    tri = notes["triage"]
    photos = []
    for k in dv.to_develop(sheet, day, min_stars):
        info = data.get(k, {})
        photos.append(dict(key=k, scene=tri.get(k, {}).get("scene", ""), file_name=dv.file_name(sheet, day, k, notes),
                           adjust=info.get("adjust", {}), no_crop=bool(info.get("no_crop")),
                           respect=bool(info.get("respect")), prepared="auto" in info,
                           crop=info.get("crop"), user_crop=info.get("user_crop"),
                           exported=info.get("exported", {})))
    _ed, ex = dv.rules()
    return dict(day=day, engine=cli, ran=(Path(sheet["destination"]) / WORK / day / "ratings.json").exists(),
                photos=photos, controls={k: list(v) for k, v in {**dv.CONTROLS, **dv.WB}.items()},
                custom=ex["targets"]["custom"])


@app.post("/api/develop/{day}/{key}/preview")
def develop_preview(day: str, key: str, body: dict = Body(...)):
    """Saves the sliders of one photo and renders it as it will come out (a few seconds)."""
    from .. import develop as dv
    sheet = need_sheet()
    raw = _dev_raw(sheet, day, key)
    if "adjust" in body or "no_crop" in body or "crop" in body:
        crop = body["crop"] if "crop" in body else dv.NO_CROP
        if crop is not None and crop is not dv.NO_CROP and (
                not isinstance(crop, list) or len(crop) != 4
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in crop)):
            raise HTTPException(400)
        try:
            dv.set_adjust(sheet, day, key, body.get("adjust"), body.get("no_crop"), crop, raw)
        except ValueError as e:
            raise HTTPException(400, _("The crop is too small.") if str(e) == "crop too small" else _("A setting is not a number."))
        except TypeError:
            raise HTTPException(400, _("A setting is not a number."))
    try:
        out = dv.render_preview(sheet, day, key, raw)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    info = dv.load(sheet, day).get(key, {})
    return dict(url=f"/api/develop/{day}/{key}/image/{out.stem.split('_')[-1]}", auto=info.get("auto", {}),
                adjust=info.get("adjust", {}), final=dv.final_values(info), no_crop=bool(info.get("no_crop")),
                respect=bool(info.get("respect")), crop=info.get("crop"), user_crop=info.get("user_crop"), wb=info.get("wb", {}))


@app.get("/api/develop/{day}/{key}/image/{h}")
def develop_image(day: str, key: str, h: str):
    sheet = need_sheet()
    _dev_raw(sheet, day, key)
    f = Path(sheet["destination"]) / WORK / day / "develop" / f"{key}_{h}.jpg"
    if not re.fullmatch(r"[0-9a-f]{10}", h) or not f.exists():
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@app.post("/api/develop/{day}/copy")
def develop_copy(day: str, body: dict = Body(...)):
    """Copies the sliders of one photo to others: {"from": key, "to": [keys]} or {"from": key, "to": "burst"}."""
    from .. import develop as dv
    sheet = need_sheet()
    src = str(body.get("from") or "")
    _dev_raw(sheet, day, src)
    to = body.get("to")
    if to == "burst":
        tri = dv.triage_rows(sheet, day)
        groups = read_json(Path(sheet["destination"]) / WORK / day / "ids.json", {}).get("photos", {})
        group = lambda k: str(groups.get(k, tri.get(k, {}).get("scene")))     # the same bird, as in Identify
        to = [k for k in tri if group(k) == group(src)]
    if not isinstance(to, list):
        raise HTTPException(400)
    return {"copied": dv.copy_settings(sheet, day, src, [str(k) for k in to])}


@app.post("/api/develop/{day}/export")
def develop_export(day: str, body: dict = Body(...)):
    """Exports the JPEGs (one task in the background). {"keys": [...], "targets": {"wikiaves": true, …}}."""
    from .. import develop as dv
    sheet = need_sheet()
    _day(day)
    if not dv.engine()[0]:
        raise HTTPException(400, _("LightCraft was not found. Give its location in Develop."))
    keys = [str(k) for k in (body.get("keys") or [])] or dv.to_develop(sheet, day)
    targets = {k: v for k, v in (body.get("targets") or {}).items() if k in ("wikiaves", "ebird", "custom") and v}

    def work(progress):
        return dv.export_day(sheet, day, keys, targets, progress)

    return start_job("export", work)


@app.post("/api/develop/engine")
def develop_engine(body: dict = Body(...)):
    """Saves where LightCraft (and, optionally, the noise model) are on this computer."""
    path = str(body.get("path") or "").strip()
    if not Path(path).is_file():
        raise HTTPException(400, _("File not found: {path}", path=path))
    changes = {"lightcraft": path}
    models = str(body.get("noise_models") or "").strip()
    if models:
        if not Path(models).is_dir():
            raise HTTPException(400, _("Folder not found: {path}", path=models))
        changes["noise_models"] = models
    save_settings(**changes)
    return {"ok": True}


# ---------- eBird checklists from the photos (checklists.py) ----------

@app.get("/api/checklists/{day}")
def checklists_view(day: str):
    sheet = need_sheet()
    from ..checklists import compare
    v = compare(sheet, _day(day))
    v["ebird_csv"] = sheet.get("ebird_csv", "")
    return v


@app.post("/api/checklists/{day}/build")
def checklists_build(day: str, body: dict = Body(...)):
    """Writes the eBird import file for the chosen outings ({outings: [id, …]})."""
    sheet = need_sheet()
    from ..checklists import build_file
    try:
        r = build_file(sheet, _day(day), [str(x) for x in body.get("outings") or []])
    except ValueError as e:
        raise HTTPException(400, str(e))
    r["name"] = Path(r["file"]).name
    return r


@app.get("/api/checklists/{day}/file/{name}")
def checklists_file(day: str, name: str):
    if not re.fullmatch(r"ebird_import_\d{4}-\d{2}-\d{2}_\d{6}\.csv", name):
        raise HTTPException(404)
    f = Path(need_sheet()["destination"]) / WORK / _day(day) / name
    if not f.is_file():
        raise HTTPException(404)
    return FileResponse(f, media_type="text/csv", filename=name)


@app.post("/api/checklists/refresh")
def checklists_refresh(body: dict = Body(...)):
    """Reads the user's eBird export again (MyEBirdData.csv), so new checklists are seen."""
    sheet = need_sheet()
    f = str(body.get("csv") or sheet.get("ebird_csv") or "")
    if not Path(f).is_file():
        raise HTTPException(400, _("eBird file not found."))
    from ..ebird_import import run as split_checklists
    try:
        split_checklists(str(sheet_file(sheet["expedition"])), f)
    except KeyError:
        raise HTTPException(400, _("This file does not look like the eBird export (MyEBirdData.csv)."))
    if f != sheet.get("ebird_csv"):
        sheet["ebird_csv"] = f
        sheet_file(sheet["expedition"]).write_text(yaml.safe_dump(sheet, allow_unicode=True, sort_keys=False, width=200),
                                                   encoding="utf-8")
    return {"ok": True}


# ---------- Publish on eBird and WikiAves (publish.py, browser extension in extension/) ----------

@app.post("/api/publish/{day}/approve")
def publish_approve(day: str, body: dict = Body(...)):
    """The user's OK for a batch: {"site": "ebird"|"wikiaves", "keys": [...]}. The extension sends it."""
    from .. import publish as P
    sheet = need_sheet()
    _day(day)
    site = str(body.get("site") or "")
    if site not in P.SITES:
        raise HTTPException(400)
    return {"queued": P.approve(sheet, day, site, [str(k) for k in body.get("keys") or []])}


@app.post("/api/publish/{day}/mark")
def publish_mark(day: str, body: dict = Body(...)):
    """Photos already published by hand: {"site", "keys"}. They are never offered again."""
    from .. import publish as P
    sheet = need_sheet()
    _day(day)
    site = str(body.get("site") or "")
    if site not in P.SITES + ("inaturalist",):
        raise HTTPException(400)
    return {"marked": P.mark_sent(sheet, day, site, [str(k) for k in body.get("keys") or []])}


@app.post("/api/publish/limit")
def publish_limit(body: dict = Body(...)):
    """{"wikiaves_per_day": 60}: the user's WikiAves limit, which depends on their status there."""
    try:
        n = int(body.get("wikiaves_per_day"))
    except (TypeError, ValueError):
        raise HTTPException(400)
    if not 1 <= n <= 1000:
        raise HTTPException(400)
    save_settings(wikiaves_per_day=n)
    return {"wikiaves_per_day": n}


@app.post("/api/publish/captive")
def publish_captive(body: dict = Body(...)):
    """{"place": "...", "captive": true}: a place with captive birds is never published."""
    sheet = need_sheet()
    place = str(body.get("place") or "")
    places = [p for p in (sheet.get("captive_places") or []) if p != place]
    if body.get("captive"):
        places.append(place)
    sheet["captive_places"] = sorted(places)
    sheet_file(sheet["expedition"]).write_text(yaml.safe_dump(sheet, allow_unicode=True, sort_keys=False, width=200),
                                               encoding="utf-8")
    return {"captive_places": sheet["captive_places"]}


@app.get("/api/publish/queue")
def publish_queue(site: str = ""):
    """For the browser extension: the photos the user approved and not sent yet (no file paths)."""
    from .. import publish as P
    sheet = current_sheet() or {}
    return {"expedition": sheet.get("expedition", ""),
            "items": [{k: v for k, v in i.items() if k != "file"} for i in P.queue()
                      if (not site or i["site"] == site)
                      and (i.get("expedition") == sheet.get("expedition") or i.get("folder"))]}   # a folder's photos: always


@app.get("/api/publish/file/{item_id}")
def publish_file(item_id: str):
    from .. import publish as P
    it = next((i for i in P.queue() if i["id"] == item_id), None)
    if not it or not Path(it["file"]).is_file():
        raise HTTPException(404)
    return FileResponse(it["file"], media_type="image/jpeg", filename=Path(it["file"]).name)


@app.get("/api/publish/{day}")
def publish_view(day: str):
    from .. import publish as P
    sheet = need_sheet()
    _day(day)
    v = P.plan(sheet, day)
    v["queue"] = [i for i in P.queue() if i.get("expedition") == sheet["expedition"]]
    return v


@app.post("/api/publish/done")
def publish_done(body: dict = Body(...)):
    """From the extension: {"id", "target"?} once a photo is attached on the site."""
    from .. import publish as P
    it = next((i for i in P.queue() if i["id"] == str(body.get("id") or "")), None)
    if it and it.get("folder"):             # approved in "publish this folder": no work is needed
        from .. import inat_folder as F
        F.site_done(it, str(body.get("target") or ""))
        return {"ok": True}
    sheet = need_sheet()
    if not P.done(sheet, str(body.get("id") or ""), str(body.get("target") or "")):
        raise HTTPException(404)
    return {"ok": True}


@app.post("/api/publish/drop")
def publish_drop(body: dict = Body(...)):
    from .. import publish as P
    need_sheet()
    P.drop([str(i) for i in body.get("ids") or []])
    return {"ok": True}


# ---------- Publish on iNaturalist (inaturalist.py: Studio sends directly, with the user's own key) ----------

@app.get("/api/inat/{day}")
def inat_view(day: str):
    from .. import inaturalist as I
    sheet = need_sheet()
    _day(day)
    v = I.plan(sheet, day)
    for o in v["observations"]:
        o.pop("files", None)                # no file paths to the page
    return v


@app.post("/api/inat/connect")
def inat_connect(body: dict = Body(...)):
    """{"key": "..."}: the key the user copied from inaturalist.org/users/api_token. Kept in memory only."""
    from .. import inaturalist as I
    try:
        login = I.connect(str(body.get("key") or ""))
    except (ValueError, PermissionError):
        raise HTTPException(400, _("iNaturalist did not accept this key. Copy it again: it lasts 24 hours."))
    except Exception as e:
        raise HTTPException(502, _("Could not reach iNaturalist: {error}", error=str(e)[:200]))
    return {"login": login, **I.status()}


@app.post("/api/inat/disconnect")
def inat_disconnect():
    from .. import inaturalist as I
    I.disconnect()
    return I.status()


# ---------- Send any folder to iNaturalist (inat_folder.py): no expedition, stars or checklist needed ----------

def _inat_folder(path: str) -> Path:
    return _folder(str(path or ""))


@app.get("/api/inatfolder")
def inatfolder_view(path: str):
    from .. import inat_folder as F
    return F.plan(_inat_folder(path))


@app.post("/api/inatfolder/save")
def inatfolder_save(body: dict = Body(...)):
    """{"path", "photos": {name: {species, taxon_id, captive, cut}}, "place", "date"}: kept in the data folder."""
    from .. import inat_folder as F
    folder = _inat_folder(body.get("path"))
    try:
        F.save(folder, body)
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, _("This place or date is not valid."))
    return F.plan(folder)


@app.get("/api/inatfolder/taxa")
def inatfolder_taxa(q: str = ""):
    from .. import inat_folder as F
    try:
        return {"results": F.taxa(q)}
    except Exception as e:
        raise HTTPException(502, _("Could not reach iNaturalist: {error}", error=str(e)[:200]))


@app.get("/api/inatfolder/places")
def inatfolder_places(q: str = ""):
    from .. import inat_folder as F
    try:
        return {"results": F.places(q)}
    except Exception as e:
        raise HTTPException(502, _("Could not reach iNaturalist: {error}", error=str(e)[:200]))


@app.post("/api/inatfolder/send")
def inatfolder_send(body: dict = Body(...)):
    """{"path", "ids": [...]}: the observations the user ticked. Runs as the long task (see /api/job)."""
    from .. import inat_folder as F
    from .. import inaturalist as I
    folder = _inat_folder(body.get("path"))
    if not I.status()["connected"]:
        raise HTTPException(400, _("Connect to iNaturalist first."))
    ids = [str(i) for i in body.get("ids") or []]
    return start_job("inaturalist", lambda progress: F.send(folder, ids, progress))


@app.post("/api/inatfolder/approve")
def inatfolder_approve(body: dict = Body(...)):
    """{"path", "site": "ebird"|"wikiaves", "ids"}: the user's OK. The browser extension sends them."""
    from .. import inat_folder as F
    folder = _inat_folder(body.get("path"))
    site = str(body.get("site") or "")
    if site not in F.SITES:
        raise HTTPException(400)
    return {"queued": F.approve(folder, site, [str(i) for i in body.get("ids") or []])}


@app.post("/api/inatfolder/drop")
def inatfolder_drop(body: dict = Body(...)):
    from .. import inat_folder as F
    folder = _inat_folder(body.get("path"))
    site = str(body.get("site") or "")
    if site not in F.SITES:
        raise HTTPException(400)
    return {"dropped": F.site_drop(folder, site)}


@app.post("/api/inatfolder/mark")
def inatfolder_mark(body: dict = Body(...)):
    from .. import inat_folder as F
    folder = _inat_folder(body.get("path"))
    site, ids = str(body.get("site") or ""), [str(i) for i in body.get("ids") or []]
    if site in F.SITES:
        return {"marked": F.site_mark(folder, site, ids)}
    return {"marked": F.mark_sent(folder, ids)}


@app.post("/api/inat/{day}/send")
def inat_send(day: str, body: dict = Body(...)):
    """{"ids": [...]}: the observations the user ticked. Runs as the long task (see /api/job)."""
    from .. import inaturalist as I
    sheet = need_sheet()
    _day(day)
    if not I.status()["connected"]:
        raise HTTPException(400, _("Connect to iNaturalist first."))
    ids = [str(i) for i in body.get("ids") or []]
    return start_job("inaturalist", lambda progress: I.send(sheet, day, ids, progress))


# ---------- the expedition book (book.py) ----------

def _book_args(body: dict) -> dict:
    """The book options of POST /api/book and /api/book/preview, checked once."""
    return dict(per_page=body.get("per_page") if body.get("per_page") in (1, 2, 4) else 2,
                cover=str(body.get("cover") or ""),
                order="species" if body.get("order") == "species" else "day",
                cover_text=str(body.get("cover_text") or "")[:200],
                size="square" if body.get("size") == "square" else "a4")


@app.get("/api/book")
def book_view():
    from .. import book
    return book.summary(need_sheet())


@app.post("/api/book")
def book_make(body: dict = Body(...)):
    """{"per_page": 1|2|4, "cover": key, "order": "day"|"species", "cover_text": str, "size": "a4"|"square"}: draws the PDF into <expedition>/Book/."""
    from .. import book
    sheet = need_sheet()
    a = _book_args(body)
    return start_job("book", lambda progress: book.build(sheet, progress=progress, **a))


@app.post("/api/book/preview")
def book_preview(body: dict = Body(...)):
    """The same body as POST /api/book: the same pages as the PDF, smaller, to show on screen."""
    from .. import book
    sheet = need_sheet()
    a = _book_args(body)
    return start_job("book", lambda progress: book.build(sheet, progress=progress, preview=True, **a))


@app.post("/api/book/caption")
def book_caption(body: dict = Body(...)):
    """{"day", "key", "text"}: the user's own caption under a photo of the book ("" removes it)."""
    from .. import book
    day, key = str(body.get("day") or ""), str(body.get("key") or "")
    _find(day, key)
    return {"ok": True, "caption": book.save_caption(need_sheet(), day, key, str(body.get("text") or ""))}


@app.get("/api/book/page/{n}")
def book_page(n: int):
    from .. import book
    f = book.preview_dir(need_sheet()) / f"page-{n:03d}.jpg"
    if not f.is_file():
        raise HTTPException(404, _("Show the preview first."))
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/book/pdf")
def book_pdf():
    from .. import book
    f = book.out_file(need_sheet())
    if not f.is_file():
        raise HTTPException(404, _("Make the book first."))
    return FileResponse(f, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{f.name}"'})


@app.post("/api/book/open")
def book_open(body: dict = Body(...)):
    """Opens the PDF (or its folder, with {"folder": true}) in the computer's own program."""
    from .. import book
    f = book.out_file(need_sheet())
    if not f.is_file():
        raise HTTPException(404, _("Make the book first."))
    target = str(f.parent if body.get("folder") else f)
    if sys.platform == "darwin":
        subprocess.Popen(["open", target])
    elif sys.platform.startswith("win"):
        os.startfile(target)                      # noqa: S606 (a file Studio made, in the user's folder)
    else:
        subprocess.Popen(["xdg-open", target])
    return {"ok": True}


# ---------- posts for Instagram and Facebook (posts.py) ----------

def _posts_call(fn, *a):
    """Runs a posts.py change: a wrong value is the user's (400), a missing post a 404."""
    try:
        return fn(*a)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except KeyError as e:
        raise HTTPException(404, e.args[0] if e.args else _("This post no longer exists.")) from None


@app.get("/api/posts")
def posts_view():
    from .. import posts
    return posts.view(need_sheet())


@app.post("/api/posts")
def posts_create(body: dict = Body(...)):
    """{"photos": [[day, key], ...]}: a new post with these developed photos, in this order."""
    from .. import posts
    picks = body.get("photos")
    if not isinstance(picks, list) or not all(isinstance(x, list) and len(x) == 2 for x in picks):
        raise HTTPException(400, _("Choose at least one photo."))
    return _posts_call(posts.create, need_sheet(), picks)


@app.post("/api/posts/files")
def posts_create_files(body: dict = Body(...)):
    """{"files": [paths], "caption", "when", "note", "campaign", "status"}: a new post made of ready
    images (or one video) from the computer, copied into the expedition."""
    from .. import posts
    return _posts_call(posts.add_files_post, need_sheet(), body.get("files"), str(body.get("caption") or ""),
                       str(body.get("when") or ""), str(body.get("note") or ""), str(body.get("campaign") or ""),
                       str(body.get("status") or "draft"))


@app.post("/api/posts/campaigns")
def posts_campaign_new(body: dict = Body(...)):
    from .. import posts
    return _posts_call(posts.create_campaign, need_sheet(), str(body.get("name") or ""))


@app.post("/api/posts/campaigns/{cid}")
def posts_campaign_rename(cid: str, body: dict = Body(...)):
    from .. import posts
    return _posts_call(posts.rename_campaign, need_sheet(), cid, str(body.get("name") or ""))


@app.post("/api/posts/campaigns/{cid}/approve")
def posts_campaign_approve(cid: str):
    """Approves every post of the campaign with a date and nothing to fix."""
    from .. import posts
    return _posts_call(posts.approve_campaign, need_sheet(), cid)


@app.post("/api/posts/agenda")
def posts_agenda():
    """Writes the agenda as a calendar file (Posts/agenda.ics) and opens it: the computer's calendar
    offers to add the scheduled posts, each with a reminder."""
    from .. import posts
    f = posts.save_ics(need_sheet())
    _open_path(str(f))
    return {"ok": True, "file": str(f)}


@app.post("/api/posts/{pid}")
def posts_update(pid: str, body: dict = Body(...)):
    from .. import posts
    sheet = need_sheet()
    post = _posts_call(posts.update, sheet, pid, body)
    return dict(post, problems=posts.problems(sheet, post), size=list(posts.size_of(post)))


@app.post("/api/posts/{pid}/remove")
def posts_remove(pid: str):
    from .. import posts
    _posts_call(posts.remove, need_sheet(), pid)
    return {"ok": True}


@app.get("/api/posts/{pid}/slide/{i}")
def posts_slide(pid: str, i: int, w: int = 540):
    """One image of a post, as it will be saved (w: width of the preview, up to the full size)."""
    from .. import posts
    sheet = need_sheet()
    post = _posts_call(posts._find, posts.load(sheet), pid)
    if not 0 <= i < len(post["slides"]):
        raise HTTPException(404, _("This post no longer exists."))
    try:
        im = posts.render(sheet, post, i, max(120, min(int(w), 1080)))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from None
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    from fastapi.responses import Response
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/posts/{pid}/media/{i}")
def posts_media(pid: str, i: int):
    """The video (or ready image) of a slide, as it is, for the screen's own player."""
    from .. import posts
    from fastapi.responses import FileResponse
    sheet = need_sheet()
    post = _posts_call(posts._find, posts.load(sheet), pid)
    if not 0 <= i < len(post["slides"]) or posts.kind_of(post["slides"][i]) == "photo":
        raise HTTPException(404, _("This post no longer exists."))
    f = posts.media_path(sheet, post["slides"][i])
    if not f.is_file():
        raise HTTPException(404, _("{key}: the file is missing.", key=f.name))
    return FileResponse(f, headers={"Cache-Control": "no-store"})


@app.post("/api/posts/{pid}/save")
def posts_save(pid: str):
    """Writes the post's images and caption to <expedition>/Posts/<post>/."""
    from .. import posts
    return _posts_call(posts.save_images, need_sheet(), pid)


@app.post("/api/posts/{pid}/open")
def posts_open(pid: str):
    """Opens the folder of the post's saved images."""
    from .. import posts
    sheet = need_sheet()
    post = _posts_call(posts._find, posts.load(sheet), pid)
    f = Path(sheet["destination"]) / post["saved"] if post.get("saved") else None
    if not f or not f.is_dir():
        raise HTTPException(404, _("Save the images first."))
    _open_path(str(f))
    return {"ok": True}


# ---------- the user's own cloud for posts (cloud.py; the cloud itself is in cloud/) ----------

def _cloud_call(fn, *a):
    try:
        return fn(*a)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except KeyError as e:
        raise HTTPException(404, e.args[0] if e.args else _("This post no longer exists.")) from None


@app.get("/api/cloud")
def cloud_status():
    from .. import cloud
    return cloud.status()


@app.post("/api/cloud/connect")
def cloud_connect(body: dict = Body(...)):
    """{"url", "key"}: the user's cloud address and key, typed in Studio (kept in <data>/cloud.json)."""
    from .. import cloud
    return _cloud_call(cloud.connect, str(body.get("url") or ""), str(body.get("key") or ""))


@app.post("/api/cloud/disconnect")
def cloud_disconnect():
    from .. import cloud
    cloud.disconnect()
    return cloud.status()


@app.post("/api/cloud/pull")
def cloud_pull():
    """Brings back from the cloud what was posted or rescheduled on the phone."""
    from .. import cloud
    return _cloud_call(cloud.pull, need_sheet())


@app.post("/api/cloud/sync")
def cloud_sync(body: dict = Body(...)):
    """{"campaign": id or ""}: approved posts go to the cloud (again, when changed) to post by
    themselves; posts no longer approved are held there; removed ones are removed there."""
    from .. import cloud
    return _cloud_call(cloud.sync, need_sheet(), str(body.get("campaign") or ""))


@app.post("/api/posts/{pid}/cloud")
def posts_cloud(pid: str, body: dict = Body(...)):
    """{"mode": "remind"|"auto"}: sends the post to the user's cloud."""
    from .. import cloud
    return _cloud_call(cloud.send, need_sheet(), pid, str(body.get("mode") or "remind"))


def _open_path(target: str) -> None:
    """Opens a file or folder Studio made in the computer's own program."""
    if sys.platform == "darwin":
        subprocess.Popen(["open", target])
    elif sys.platform.startswith("win"):
        os.startfile(target)                      # noqa: S606 (a file Studio made, in the user's folder)
    else:
        subprocess.Popen(["xdg-open", target])


# ---------- review from a tablet or phone (tablet.py) ----------

@app.get("/api/tablet")
def tablet_status():
    from . import tablet
    return tablet.status()


@app.post("/api/tablet")
def tablet_switch(body: dict = Body(...)):
    """{on: true|false} turns the tablet review on or off; {new_code: true} gives a new code;
    {fix_firewall: true} asks Windows to let the tablet in."""
    from . import tablet
    if body.get("new_code"):
        return tablet.renew_code()
    if body.get("fix_firewall"):
        return tablet.fix_firewall()
    return tablet.start() if body.get("on") else tablet.stop()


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
