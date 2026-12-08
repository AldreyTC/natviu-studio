"""The photos of a work, read straight from its folders (read-only).

Two layouts:
- an organised expedition (the default): day folders `…_YYYY-MM-DD` with `RAW`, `RAW-2`… and `JPG`
  inside;
- a folder opened as it is (`layout: folder` in the sheet): any folder with photos, at any depth.
  Nothing is moved. The days come from the date inside each file, kept in `_studio/index.json`.

Shared by the interface and the day steps (triage, identify, stars), so they do not depend on the
inventory or the folder plan still being in the data folder.
"""
from __future__ import annotations
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from .formats import RAW, exif_cr3
from .organize import segment_at
from .paths import RULES, WORK

PHOTO_EXT = set(RAW) | {".jpg", ".jpeg"}
DAY_FOLDER = re.compile(r"_(\d{4}-\d{2}-\d{2})$")
SUBFOLDER = re.compile(r"RAW(-\d+)?|JPG")


def photo_key(p: Path) -> str:
    """Name of a photo inside _studio. A camera may repeat a number on the same day: those files sit
    in RAW-2, RAW-3… and get the suffix -2, -3 here. The RAW itself is never renamed."""
    p = Path(p)
    m = re.fullmatch(r"RAW-(\d+)", p.parent.name)
    return p.stem + (f"-{m.group(1)}" if m else "")


NO_DATE = "1900-01-01"        # the "day" of the photos with no date inside the file (folder layout)


def is_loose(sheet: dict) -> bool:
    """A folder opened as it is, not organised into day folders."""
    return sheet.get("layout") == "folder"


def is_day_folder(d: Path) -> bool:
    """A day folder of an organised expedition: `…_YYYY-MM-DD` with RAW or JPG inside."""
    try:
        return bool(DAY_FOLDER.search(d.name)) and not d.name.startswith(("_", ".")) and any(
            c.is_dir() and SUBFOLDER.fullmatch(c.name) for c in d.iterdir())
    except OSError:
        return False


def own_folders() -> set:
    """Folders Studio itself writes inside a work (lower case): never read as the user's photos."""
    out = {WORK, "_to_delete"}
    names = yaml.safe_load(open(RULES / "names.yaml", encoding="utf-8"))
    export = yaml.safe_load(open(RULES / "export.yaml", encoding="utf-8"))
    posts = yaml.safe_load(open(RULES / "posts.yaml", encoding="utf-8"))
    values = [names.get("edited_folder"), names.get("book_folder"), posts.get("folder")]
    values += [t.get("folder") for t in (export.get("targets") or {}).values()]
    for v in values:
        for name in (v.values() if isinstance(v, dict) else [v] if v else []):
            out.add(str(name).replace("\\", "/").split("/")[0])
    return {n.lower() for n in out}


_loose: dict = {}             # destination → (when checked, index)
_loose_lock = threading.Lock()


PACKAGES = (".photoslibrary", ".lrdata", ".lrcat-data", ".app")   # folders that are another program's own


def loose_index(sheet: dict, progress=None) -> dict:
    """{relative path: {"m": mtime, "day": YYYY-MM-DD, "key": name inside _studio}} of a folder opened
    as it is. Reads the date of the new or changed files only; a file keeps its key for good. A JPEG
    beside a RAW of the same name is left out, as in an organised expedition."""
    dest = Path(sheet["destination"])
    hit = _loose.get(str(dest))
    if hit and progress is None and time.monotonic() - hit[0] < 5:
        return hit[1]
    with _loose_lock:
        hit = _loose.get(str(dest))        # another request may have read the folder while this one waited
        if hit and progress is None and time.monotonic() - hit[0] < 5:
            return hit[1]
        store = dest / WORK / "index.json"
        try:
            old = json.loads(store.read_text(encoding="utf-8")) if store.exists() else {}
        except ValueError:
            old = {}
        skip, found = own_folders(), []
        for root, dirs, names in os.walk(dest):
            dirs[:] = sorted(d for d in dirs if not d.startswith((".", "_")) and d.lower() not in skip
                             and not d.lower().endswith(PACKAGES))
            here = [n for n in sorted(names) if not n.startswith(".") and Path(n).suffix.lower() in PHOTO_EXT]
            raws = {Path(n).stem for n in here if Path(n).suffix.lower() in RAW}
            found += [Path(root) / n for n in here
                      if Path(n).suffix.lower() in RAW or Path(n).stem not in raws]
        index, new = {}, []
        here = {p.relative_to(dest).as_posix() for p in found}
        # a file that left its place (its folder was renamed, or it was moved inside the work) is told
        # by its name and the time it was last changed, and keeps its key
        gone = {(Path(rel).name, e.get("m")): e for rel, e in old.items() if rel not in here}
        for p in found:
            rel = p.relative_to(dest).as_posix()
            was, m = old.get(rel), p.stat().st_mtime
            if was and was.get("m") == m:
                index[rel] = was
            elif not was and (p.name, m) in gone:
                index[rel] = gone.pop((p.name, m))
            else:
                new.append((rel, p, (was or {}).get("key")))
        # a changed file keeps its key: no new file may take it first
        used = {e["key"] for e in index.values()} | {key for _rel, _p, key in new if key}
        for n, (rel, p, key) in enumerate(new):
            if progress:
                progress(n, len(new))
            when = taken_at(sheet, p)
            if not key:
                key, i = p.stem, 1
                while key in used:
                    i += 1
                    key = f"{p.stem}-{i}"
            used.add(key)
            index[rel] = dict(m=p.stat().st_mtime, day=when.strftime("%Y-%m-%d") if when else NO_DATE, key=key)
        if progress:
            progress(len(new), len(new))
        if index != old and (index or store.exists()):
            store.parent.mkdir(parents=True, exist_ok=True)
            tmp = store.with_suffix(".tmp")
            tmp.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, store)
        _loose[str(dest)] = (time.monotonic(), index)
        return index


def day_label(sheet: dict, p: Path, day: str) -> str:
    """The folder name a photo's JPEGs go under (Edited/<this>/…): its day folder, or the day itself
    in a folder opened as it is."""
    if is_loose(sheet):
        return "no-date" if day == NO_DATE else day
    return Path(p).parent.parent.name


def day_folders(sheet: dict) -> dict:
    """{YYYY-MM-DD: [day folders]} inside the expedition folder (the folder itself, when opened as it is)."""
    dest = Path(sheet["destination"])
    if is_loose(sheet):
        return {d: [dest] for d in sorted({e["day"] for e in loose_index(sheet).values()})} if dest.is_dir() else {}
    days = {}
    if dest.is_dir():
        for d in sorted(dest.iterdir()):
            m = DAY_FOLDER.search(d.name)
            if d.is_dir() and m and not d.name.startswith(("_", ".")):
                days.setdefault(m.group(1), []).append(d)
    return days


def day_files(sheet: dict, day: str) -> dict:
    """{key: path} of the photos of one day (a JPEG with a RAW of the same name is skipped)."""
    if is_loose(sheet):
        dest = Path(sheet["destination"])
        return {e["key"]: dest / rel for rel, e in sorted(loose_index(sheet).items()) if e["day"] == day}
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


NOTES = ("review.json", "species.json", "subject.json", "groups.json", "develop.json")


def carry_notes(sheet: dict, rows: list) -> int:
    """Photos worked on in a folder opened as it is, then organised: what the user did there (stars,
    rejects, species, groups, develop settings) follows each photo into the expedition. The
    automatic part (birds found, automatic stars) is measured again. `rows` is the folder plan.
    Nothing already written in the expedition is replaced. Returns how many notes went along."""
    dest = Path(sheet["destination"])
    works: dict = {}

    def work_of(folder: Path):
        if folder not in works:
            works[folder] = None
            for a in [folder, *folder.parents]:
                f = a / WORK / "index.json"
                if f.exists():
                    try:
                        works[folder] = (a, json.loads(f.read_text(encoding="utf-8")))
                    except ValueError:
                        pass
                    break
        return works[folder]

    def read(f: Path) -> dict:
        try:
            return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        except ValueError:
            return {}

    moves: dict = {}                  # (old work folder of the day, new day) → [(old key, new key)]
    for r in rows:
        src = Path(r["source"])
        if r["action"] != "move" or src.suffix.lower() not in PHOTO_EXT:
            continue
        w = work_of(src.parent)
        e = w and w[1].get(src.relative_to(w[0]).as_posix())
        if e:
            moves.setdefault((w[0] / WORK / e["day"], r["day"]), []).append((e["key"], photo_key(Path(r["destination"]))))
    carried = 0
    for (old, day), pairs in moves.items():
        new = dest / WORK / day
        for name in NOTES:
            was, now = read(old / name), read(new / name)
            a = was.get("photos", {}) if name == "review.json" else was
            b = now.setdefault("photos", {}) if name == "review.json" else now
            n = 0
            for k_old, k_new in pairs:
                if k_old in a and k_new not in b:
                    v = a[k_old]
                    b[k_new] = {k: x for k, x in v.items() if k != "exported"} if name == "develop.json" else v
                    n += 1
            if n:
                new.mkdir(parents=True, exist_ok=True)
                (new / name).write_text(json.dumps(now, ensure_ascii=False, indent=1), encoding="utf-8")
                carried += n
    return carried


_cache: dict = {}


def exif(p: Path) -> dict:
    """A few EXIF fields, read once per file (read-only)."""
    st = p.stat()
    hit = _cache.get(str(p))
    if hit and hit[0] == st.st_mtime:
        return hit[1]
    try:
        if p.suffix.lower() == ".cr3":
            t = exif_cr3(p)
        else:
            import exifread
            with open(p, "rb") as f:              # Nikon keeps the lens in its maker note
                t = exifread.process_file(f, details=p.suffix.lower() == ".nef")
    except Exception:
        t = {}
    g = lambda *ks: next((str(t[k]) for k in ks if k in t), "")
    info = dict(datetime=g("EXIF DateTimeOriginal", "Image DateTime"),
                subsec=g("EXIF SubSecTimeOriginal", "EXIF SubSecTime"),
                model=g("Image Model"), make=g("Image Make"), lens=g("EXIF LensModel"),
                focal=g("EXIF FocalLength"), fnumber=g("EXIF FNumber"), exposure=g("EXIF ExposureTime"),
                iso=g("EXIF ISOSpeedRatings", "EXIF PhotographicSensitivity"))
    if not info["lens"]:
        info["lens"] = nikon_lens(t)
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
    _cache[str(p)] = (st.st_mtime, info)
    return info


def nikon_lens(t: dict) -> str:
    """Nikon writes no lens name: only the focal range, the widest aperture and a type code (maker
    note). From them: "300mm f/4E VR", "200-500mm f/5.6E VR", "18-140mm f/3.5-5.6G VR"."""
    mm = t.get("MakerNote LensMinMaxFocalMaxAperture")
    try:
        lo, hi, a1, a2 = [float(v.num) / float(v.den) if hasattr(v, "num") else float(v) for v in mm.values]
    except (AttributeError, TypeError, ValueError, ZeroDivisionError):
        return ""
    if not lo:
        return ""
    focal = f"{lo:g}mm" if lo == hi else f"{lo:g}-{hi:g}mm"
    aperture = f"f/{a1:g}" if a1 == a2 or not a2 else f"f/{a1:g}-{a2:g}"
    try:
        kind = int(str(t.get("MakerNote LensType", "0")))
    except ValueError:
        kind = 0
    letter = "E" if kind & 64 else "G" if kind & 4 else "D" if kind & 2 else ""
    return f"{focal} {aperture}{letter}" + (" VR" if kind & 8 else "")


def taken_at(sheet: dict, p: Path) -> datetime | None:
    """When the photo was taken: EXIF date with the sub-second, corrected by the camera clock offset."""
    x = exif(p)
    if not x["datetime"]:
        return None
    ms = int((re.sub(r"\D", "", x["subsec"]) or "0").ljust(3, "0")[:3])
    return (datetime.fromisoformat(x["datetime"]) + timedelta(milliseconds=ms)
            + timedelta(seconds=sheet.get("clock_offset_seconds", 0) or 0))


def place_at(sheet: dict, day: str, when: datetime | None) -> str:
    """The itinerary place at the photo's time (the day's first place when the time is unknown)."""
    for d in sheet.get("itinerary", []):
        if str(d["date"]) == day and d.get("segments"):
            return segment_at(d, when.strftime("%H:%M") if when else "00:00")["place"]
    return ""
