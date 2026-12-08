"""Crop, light and horizon helpers for developing (develop.py), and `studio export` on the command line.

Engine: LightCraft (rules/editing.yaml › lightcraft_export); the RawNIND noise model is optional.
The crop keeps the camera's aspect ratio and never cuts the bird; the light is measured on the bird.
"""
from __future__ import annotations
import io
import math
import re
import unicodedata
from pathlib import Path

import cv2
import exifread
import numpy as np
import rawpy
import yaml
from PIL import Image

from .i18n import _, language


def tidy(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")
    return s[:1].upper() + s[1:]


def localized(value):
    """A rule value may be a plain string or {en: ..., pt: ...}."""
    return value.get(language(), value.get("en")) if isinstance(value, dict) else value


def with_species(sheet: dict) -> bool:
    """Is this a work of birds and nature (the default)? Travel and event photos carry no species."""
    return (sheet.get("subject") or "birds") == "birds"


def edited_name(sheet: dict, species: str, place: str, key: str, day: str) -> str:
    """Name of the edited JPEG (rules/names.yaml): Species_Place_Original_ddmmyy.jpg. The RAW keeps
    its name. A part the work does not have is left out: the place with no itinerary, the species in
    travel and event photos, the date when the file has none."""
    parts = []
    if with_species(sheet):
        from .paths import RULES
        names = yaml.safe_load(open(RULES / "names.yaml", encoding="utf-8"))
        parts.append(tidy(species or localized(names["species"]["unconfirmed"])))
    if place:
        parts.append(tidy(place))
    parts.append(key)
    if day and not day.startswith("1900"):
        parts.append(f"{day[8:10]}{day[5:7]}{day[2:4]}")
    return "_".join(parts) + ".jpg"


def preview(raw: Path) -> Image.Image:
    with rawpy.imread(str(raw)) as r:
        t = r.extract_thumb()
    return Image.open(io.BytesIO(t.data)).convert("RGB")


def orientation(raw: Path) -> int:
    """Camera EXIF orientation (1 landscape, 3 upside down, 6 and 8 portrait)."""
    with open(raw, "rb") as fh:
        o = exifread.process_file(fh, details=False).get("Image Orientation")
    return o.values[0] if o else 1


def rotate_box(c, o):
    """Box in the sensor frame (thumbnail) → box in the frame as the photo is seen, which LightCraft crops."""
    a, b, d, e = c
    if o == 8:
        return [b, 1 - d, e, 1 - a]
    if o == 6:
        return [1 - e, a, 1 - b, d]
    if o == 3:
        return [1 - d, 1 - e, 1 - a, 1 - b]
    return [a, b, d, e]


def upright(img: Image.Image, o: int) -> Image.Image:
    t = {8: Image.ROTATE_90, 6: Image.ROTATE_270, 3: Image.ROTATE_180}.get(o)
    return img.transpose(t) if t is not None else img


def add_neighbours(boxes, others, reach):
    """Adds to the subject the detected birds touching it or nearby, even out of focus."""
    allb = [list(c) for c in boxes]
    M = allb[0]
    near = reach * max(M[2] - M[0], M[3] - M[1])
    limit = 6 * (M[2] - M[0]) * (M[3] - M[1])
    for c in others:
        if (c[2] - c[0]) * (c[3] - c[1]) > limit:          # huge detection around a tiny bird: a mistake
            continue
        dx = max(M[0] - c[2], c[0] - M[2], 0)
        dy = max(M[1] - c[3], c[1] - M[3], 0)
        if max(dx, dy) <= near:
            allb.append(c)
    return allb


def crop_frame(kind, boxes, W, H, rule):
    """(left, top, right, bottom) as fractions of the seen frame, or None (no crop).
    Keeps the camera's aspect ratio, so width and height use the same fraction s."""
    if kind == "landscape" or not boxes:
        return None
    U = (min(c[0] for c in boxes), min(c[1] for c in boxes), max(c[2] for c in boxes), max(c[3] for c in boxes))
    uw, uh = U[2] - U[0], U[3] - U[1]
    cx, cy = (U[0] + U[2]) / 2, (U[1] + U[3]) / 2
    centred = 2 * min(cx, 1 - cx, cy, 1 - cy)                              # largest crop that still centres
    floor = math.sqrt(rule["min_megapixels"] * 1e6 / (W * H))
    floor = min(floor, max(centred, rule["centering_floor"]))             # off-centre bird: may crop more
    floor = max(floor, max(uw, uh) / (1 - 2 * rule["min_margin"]))        # no bird touches the edge
    want = max(floor, max(uw, uh) * rule["room_around_subject"])
    s = max(floor, min(want, centred))
    if s > 0.92:
        return None
    left = min(max(cx - s / 2, 0), 1 - s)
    top = min(max(cy - s / 2, 0), 1 - s)
    return left, top, left + s, top + s


def horizon(img: Image.Image) -> float:
    """Tilt (degrees) of the nearly horizontal lines; positive = right side lower."""
    g = img.convert("L")
    g.thumbnail((1600, 1600))
    a = cv2.Canny(np.asarray(g), 40, 120)
    L = cv2.HoughLinesP(a, 1, np.pi / 1800, 120, minLineLength=g.width // 6, maxLineGap=12)
    if L is None:
        return 0.0
    angles, weights = [], []
    for x1, y1, x2, y2 in L.reshape(-1, 4):
        if x2 == x1:
            continue
        if x2 < x1:
            x1, y1, x2, y2 = x2, y2, x1, y1
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
        if abs(ang) <= 5:
            angles.append(ang)
            weights.append(math.hypot(x2 - x1, y2 - y1))
    if not angles:
        return 0.0
    order = np.argsort(angles)
    acc = np.cumsum(np.array(weights)[order])
    return float(np.array(angles)[order][np.searchsorted(acc, acc[-1] / 2)])


def straighten(jpg: Path, ang: float):
    im = Image.open(jpg)
    extra = {k: im.info[k] for k in ("exif", "icc_profile") if k in im.info}
    w, h = im.size
    r = im.convert("RGB").rotate(ang, resample=Image.BICUBIC, expand=False)
    t = math.radians(abs(ang))
    k = min(1 / (math.cos(t) + h / w * math.sin(t)), 1 / (math.cos(t) + w / h * math.sin(t)))
    cw, ch = int(w * k), int(h * k)
    r = r.crop(((w - cw) // 2, (h - ch) // 2, (w - cw) // 2 + cw, (h - ch) // 2 + ch))
    r.save(jpg, quality=95, **extra)


def measure(jpg: Path, kind, boxes, crop):
    a = np.asarray(Image.open(jpg).convert("RGB"), dtype=np.float32) / 255
    y = a @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    h, w = y.shape
    frame = (float(np.median(y)), float((y > 0.85).mean()))          # the whole photo, so the rest is not washed out
    if kind != "landscape" and boxes:
        l, t, r, b = crop or (0, 0, 1, 1)
        x1, y1, x2, y2 = boxes[0]
        X1, X2 = [int(np.clip((v - l) / (r - l), 0, 1) * w) for v in (x1, x2)]
        Y1, Y2 = [int(np.clip((v - t) / (b - t), 0, 1) * h) for v in (y1, y2)]
        if X2 - X1 > 4 and Y2 - Y1 > 4:
            y, a = y[Y1:Y2, X1:X2], a[Y1:Y2, X1:X2]
    return float(np.percentile(y, 25)), float(np.percentile(y, 97)), float((a.max(axis=2) > 0.985).mean()), frame


def adjust_light(cur: dict, tone, high, clipped, frame, kind, rule) -> bool:
    before = dict(cur)
    if clipped > rule["subject_max_clipped_fraction"] or high > 0.90:
        cur["light.exposure"] -= float(np.clip((high - 0.84) * 2.5, 0.15, 0.55))
        cur["light.highlights"] = -100
        cur["light.whites"] = min(cur["light.whites"], -10)
    elif (kind == "bird" and tone < rule["subject_target_brightness"] - 0.08
          and frame[0] < rule["frame_median_max"] - 0.04 and frame[1] < rule["frame_highlights_max"]):
        cur["light.exposure"] += float(np.clip((rule["subject_target_brightness"] - tone) * 1.6, 0.1, 0.35))
        cur["light.shadows"] = 100
        cur["light.exposure"] = min(cur["light.exposure"], cur["ceiling"])
    elif kind == "bird" and tone < rule["high_key_subject_below"] and frame[0] >= rule["high_key_background_above"]:
        cur["light.exposure"] += float(np.clip((rule["subject_target_brightness"] - tone) * 2.0, 0.15, 0.6))
        cur["light.shadows"] = 100
        cur["light.exposure"] = min(cur["light.exposure"], cur["ceiling"] + 0.8)
    cur["light.exposure"] = round(float(np.clip(cur["light.exposure"], -1.0, 2.5)), 2)
    return cur != before


def run(sheet_path: str, day: str, only=None) -> int:
    """Command line: the master JPEG of the day's 5★ photos (or only the ones given), as in Develop."""
    from .develop import export_day, to_develop
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    keys = only or to_develop(sheet, day)

    def show(done, total):
        if done:
            print(f"  {done}/{total}", flush=True)
    r = export_day(sheet, day, keys, {}, show)
    for f in r["failed"]:
        print(_("FAILED {stem}: {err}", stem=f.split(":")[0], err=f.split(":", 1)[1].strip()), flush=True)
    print(_("DONE {n} JPEG", n=r["done"]))
    return 0
