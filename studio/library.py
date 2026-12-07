"""The photos of an organised expedition, read straight from its day folders (read-only).

Shared by the interface and the day steps (triage, identify, stars), so they do not depend on the
inventory or the folder plan still being in the data folder.
"""
from __future__ import annotations
import re
from datetime import datetime, timedelta
from pathlib import Path

from .formats import RAW, exif_cr3
from .organize import segment_at

PHOTO_EXT = set(RAW) | {".jpg", ".jpeg"}
DAY_FOLDER = re.compile(r"_(\d{4}-\d{2}-\d{2})$")
SUBFOLDER = re.compile(r"RAW(-\d+)?|JPG")


def photo_key(p: Path) -> str:
    """Name of a photo inside _studio. A camera may repeat a number on the same day: those files sit
    in RAW-2, RAW-3… and get the suffix -2, -3 here. The RAW itself is never renamed."""
    p = Path(p)
    m = re.fullmatch(r"RAW-(\d+)", p.parent.name)
    return p.stem + (f"-{m.group(1)}" if m else "")


def day_folders(sheet: dict) -> dict:
    """{YYYY-MM-DD: [day folders]} inside the expedition folder."""
    dest = Path(sheet["destination"])
    days = {}
    if dest.is_dir():
        for d in sorted(dest.iterdir()):
            m = DAY_FOLDER.search(d.name)
            if d.is_dir() and m and not d.name.startswith(("_", ".")):
                days.setdefault(m.group(1), []).append(d)
    return days


def day_files(sheet: dict, day: str) -> dict:
    """{key: path} of the photos of one day (a JPEG with a RAW of the same name is skipped)."""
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
