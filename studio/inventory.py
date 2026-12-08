"""Step 1: inventory. READ-ONLY: nothing is moved, renamed, deleted or changed.

Output: <data>/inventory.csv (one file per line) and <data>/inventory_summary.txt.
"""
from __future__ import annotations
import csv
import fnmatch
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import exifread
import yaml
from PIL import Image

from .formats import exif_cr3
from .i18n import _
from .paths import DATA
from .video import read_video

PHOTO_EXT = {".arw": "raw", ".cr2": "raw", ".cr3": "raw", ".nef": "raw", ".dng": "dng", ".jpg": "jpg",
             ".jpeg": "jpg", ".heic": "heic", ".png": "png"}
VIDEO_EXT = {".mp4", ".mov"}
FIELDS = ["path", "source", "source_folder", "kind", "camera", "model", "lens",
          "datetime", "subsec", "tz", "date_source", "mtime", "gps_lat", "gps_lon",
          "size_bytes", "width", "height", "focal_mm", "focal_35mm", "duration_s", "fps",
          "codec", "xmp", "xmp_owner", "duplicate_of", "warnings"]
SOURCES = ("photos", "camera_videos", "phone")


def _num(v):
    """exifread value (rational) to float."""
    try:
        x = v.values[0] if hasattr(v, "values") else v
        return float(x.num) / float(x.den) if hasattr(x, "num") else float(x)
    except Exception:
        return None


def _gps(t):
    try:
        def degrees(tag):
            d, m, s = (float(x.num) / float(x.den) for x in t[tag].values)
            return d + m / 60 + s / 3600
        lat = degrees("GPS GPSLatitude") * (-1 if str(t["GPS GPSLatitudeRef"]) == "S" else 1)
        lon = degrees("GPS GPSLongitude") * (-1 if str(t["GPS GPSLongitudeRef"]) == "W" else 1)
        return round(lat, 6), round(lon, 6)
    except Exception:
        return "", ""


def _camera(make, model):
    s = f"{make} {model}".lower()
    for brand, keys in (("Sony", ("sony", "ilce")), ("Canon", ("canon",)), ("Nikon", ("nikon",)),
                        ("iPhone", ("apple", "iphone"))):
        if any(k in s for k in keys):
            return brand
    return "other" if s.strip() else ""


def xmp_info(raw: Path):
    """Looks for the .xmp with the same name and says who made it."""
    for ext in (".xmp", ".XMP"):
        p = raw.with_suffix(ext)
        if p.exists():
            try:
                txt = p.read_text(errors="replace")
            except Exception:
                return "yes", "unreadable"
            # "Natviu Estudio" is the mark written by the pilot version
            if "Natviu Studio" in txt or "Natviu Estudio" in txt:
                return "yes", "studio"
            return "yes", "user"
    return "no", ""


def read_photo(p: Path) -> dict:
    r = {}
    ext = p.suffix.lower()
    if ext == ".cr3":
        t = exif_cr3(p)
    else:
        with open(p, "rb") as f:
            t = exifread.process_file(f, details=False)
    g = lambda k: str(t[k]).strip() if k in t else ""
    r["camera"] = _camera(g("Image Make"), g("Image Model"))
    r["model"] = g("Image Model")
    r["lens"] = g("EXIF LensModel")
    dt = g("EXIF DateTimeOriginal") or g("EXIF DateTimeDigitized") or g("Image DateTime")
    if dt and not dt.startswith("0000"):
        try:
            r["datetime"] = datetime.strptime(dt, "%Y:%m:%d %H:%M:%S").strftime("%Y-%m-%dT%H:%M:%S")
            r["date_source"] = "exif"
        except ValueError:
            pass
    r["subsec"] = g("EXIF SubSecTimeOriginal") or g("EXIF SubSecTime")
    r["tz"] = g("EXIF OffsetTimeOriginal") or g("EXIF OffsetTime")
    r["gps_lat"], r["gps_lon"] = _gps(t)
    w = g("EXIF ExifImageWidth") or g("IFD 2 ImageWidth") or g("Image ImageWidth")
    h = g("EXIF ExifImageLength") or g("IFD 2 ImageLength") or g("Image ImageLength")
    if not (w and h) and ext in (".jpg", ".jpeg", ".png", ".heic"):
        try:
            with Image.open(p) as im:
                w, h = im.size
        except Exception:
            pass
    r["width"], r["height"] = w, h
    if "EXIF FocalLength" in t:
        f_ = _num(t["EXIF FocalLength"])
        r["focal_mm"] = round(f_, 1) if f_ else ""
    r["focal_35mm"] = g("EXIF FocalLengthIn35mmFilm")
    return r


def read_video_file(p: Path) -> dict:
    v = read_video(str(p))
    r = {k: v[k] for k in ("width", "height", "duration_s", "fps", "codec", "model", "lens",
                           "gps_lat", "gps_lon", "tz")}
    # Sony: the XML next to the clip has the local date, model and lens (C0001.MP4 ↔ C0001M01.XML)
    xml = p.with_suffix(".XML")
    if not xml.exists():
        xml = p.with_suffix(".xml")
    if not xml.exists():
        cand = list(p.parent.glob(p.stem + "M01.[Xx][Mm][Ll]"))
        xml = cand[0] if cand else xml
    cam = ""
    if xml.exists():
        try:
            root = ET.parse(xml).getroot()
            ns = {"n": root.tag.split("}")[0][1:]}
            cd = root.find("n:CreationDate", ns)
            if cd is not None:
                m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)([+-]\d\d:\d\d)", cd.get("value", ""))
                if m:
                    r["datetime"], r["tz"], r["date_source"] = m.group(1), m.group(2), "xml"
            dev = root.find("n:Device", ns)
            if dev is not None:
                r["model"] = dev.get("modelName", "")
                cam = _camera(dev.get("manufacturer", ""), r["model"])
            lens = root.find("n:Lens", ns)
            if lens is not None:
                r["lens"] = lens.get("modelName", "")
        except Exception:
            pass
    if "datetime" not in r:
        if v["local_datetime"]:
            r["datetime"], r["date_source"] = v["local_datetime"], "quicktime"
        elif v["created_utc"]:
            # UTC only: flagged so the user can check it
            r["datetime"], r["date_source"] = v["created_utc"], "container_utc"
    if not cam:
        cam = _camera("", r.get("model", "")) or ("iPhone" if v["local_datetime"] else "")
    r["camera"] = cam
    return r


def discover(sheet: dict):
    """Lists (path, source, folder) for everything the expedition sheet points at, minus what is ignored."""
    from .library import own_folders
    own = own_folders()
    ignore = sheet.get("ignore", [])
    ignored = lambda s: any(fnmatch.fnmatch(s, pat) for pat in ignore)
    targets = [(c, source) for source in SOURCES
               for c in sheet["sources"].get(source, []) or [] if os.path.isdir(c)]
    files, others = [], Counter()
    for folder, source in targets:
        for dp, dns, fns in os.walk(folder):
            # Studio's own folders (a folder worked on before being organised has them) hold no photo of the card
            dns[:] = sorted(d for d in dns if not d.startswith(".") and d.lower() not in own
                            and not ignored(os.path.join(dp, d)))
            for fn in sorted(fns):
                if fn.startswith("."):
                    continue
                p = Path(dp) / fn
                ext = p.suffix.lower()
                if ext in PHOTO_EXT or ext in VIDEO_EXT:
                    files.append((p, source, folder))
                else:
                    others[ext or _("(no extension)")] += 1
    return files, others


def read_line(args):
    p, source, folder = args
    ext = p.suffix.lower()
    st = p.stat()
    r = {c: "" for c in FIELDS}
    r.update(path=str(p), source=source, source_folder=os.path.relpath(folder, os.path.dirname(folder)),
             size_bytes=st.st_size, mtime=datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%dT%H:%M:%S"))
    warn = []
    try:
        if ext in VIDEO_EXT:
            r["kind"] = "video"
            r.update(read_video_file(p))
        else:
            r["kind"] = PHOTO_EXT[ext]
            r.update(read_photo(p))
            r["xmp"], r["xmp_owner"] = xmp_info(p)
    except Exception as e:
        warn.append(f"read error: {type(e).__name__}")
    if not r["datetime"]:
        warn.append("no date")
    if not r["camera"] and r["kind"] != "png":
        warn.append("unknown camera")
    r["warnings"] = "; ".join(warn)
    return r


def make(sheet: dict, output: Path, workers: int = 6, progress=None) -> tuple[list[dict], str]:
    """Reads every file the sheet points at and writes the inventory CSV and its summary.
    `progress(done, total)` is called as files are read. Returns (lines, summary text)."""
    files, others = discover(sheet)
    if progress:
        progress(0, len(files))
    with ThreadPoolExecutor(workers) as ex:
        lines = []
        for i, r in enumerate(ex.map(read_line, files), 1):
            lines.append(r)
            if progress and (i % 20 == 0 or i == len(files)):
                progress(i, len(files))

    # Duplicates: same name and same instant in different sources (e.g. a RAW also copied to the phone folder)
    seen = {}
    for r in sorted(lines, key=lambda x: (x["source"] != "photos", x["path"])):
        if r["kind"] == "video" and r["source"] != "camera_videos":
            continue
        key = (os.path.basename(r["path"]).lower(), r["datetime"], r["subsec"], r["size_bytes"])
        if r["datetime"] and key in seen:
            r["duplicate_of"] = seen[key]
            r["warnings"] = "; ".join(filter(None, [r["warnings"], "duplicate"]))
        else:
            seen.setdefault(key, r["path"])

    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(lines)
    text = summary(sheet, lines, others)
    (output.parent / "inventory_summary.txt").write_text(text, encoding="utf-8")
    return lines, text


def run(sheet_path: str, output: str | None, workers: int) -> int:
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    out = Path(output) if output else DATA / "inventory.csv"

    def show(done, total):
        if done == 0:
            print(_("{n} photo/video files to read (read-only)…", n=total), flush=True)
        elif done % 500 == 0:
            print(f"  {done}/{total}", flush=True)

    _lines, text = make(sheet, out, workers, show)
    print(_("Saved: {path}", path=out))
    print(text)
    return 0


def _column(r) -> str:
    phone = r["camera"] == "iPhone" or r["source"] == "phone"
    if r["kind"] == "video":
        return "phone_videos" if phone else "camera_videos"
    if r["kind"] == "png":
        return "other"
    return "phone_photos" if phone else "camera_photos"


def summary(sheet, lines, others) -> str:
    days = {str(d["date"]): d for d in sheet["itinerary"]}
    per_day = defaultdict(Counter)
    outside, no_date = [], []
    for r in lines:
        if not r["datetime"]:
            no_date.append(r)
            continue
        day = r["datetime"][:10]
        if day not in days:
            outside.append(r)
            continue
        per_day[day][_column(r)] += 1
    cols = [("camera_photos", _("camera photos")), ("camera_videos", _("camera videos")),
            ("phone_photos", _("phone photos")), ("phone_videos", _("phone videos")), ("other", _("other"))]
    out = [_("SUMMARY PER DAY (local date read from the file)"), ""]
    out.append(f"{_('day'):<12}{_('itinerary folder'):<28}" + "".join(f"{t:>15}" for _k, t in cols))
    total = Counter()
    for day, d in days.items():
        c = per_day.get(day, Counter())
        total.update(c)
        out.append(f"{day:<12}{str(d.get('folder', '')):<28}" + "".join(f"{c[k]:>15}" for k, _t in cols))
    out.append(f"{_('TOTAL'):<40}" + "".join(f"{total[k]:>15}" for k, _t in cols))
    out += ["", _("Files read: {n}", n=len(lines))]
    dup = [r for r in lines if r["duplicate_of"]]
    out.append(_("Duplicates (same name, instant and size as another file): {n}", n=len(dup)))
    for r in dup[:20]:
        out.append(f"  {r['path']}  =  {r['duplicate_of']}")
    out += ["", _("NO DATE ({n})", n=len(no_date))]
    for r in no_date:
        out.append(f"  {r['path']}  [{r['kind']}, mtime {r['mtime']}]")
    out += ["", _("OUTSIDE THE ITINERARY DAYS ({n})", n=len(outside))]
    per_date = defaultdict(list)
    for r in outside:
        per_date[r["datetime"][:10]].append(r)
    for day in sorted(per_date):
        rs = per_date[day]
        cs = Counter(f"{x['camera'] or '?'}/{x['kind']}" for x in rs)
        out.append("  " + _("{day}: {n} files ({kinds}); e.g. {example}", day=day, n=len(rs),
                            kinds=", ".join(f"{k} {v}" for k, v in sorted(cs.items())), example=rs[0]["path"]))
    out += ["", _("Other file types ignored (not photo or video): {list}",
                  list=", ".join(f"{k} {v}" for k, v in sorted(others.items())) or _("none"))]
    return "\n".join(out) + "\n"
