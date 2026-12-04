from __future__ import annotations
"""`studio export`: makes the JPEGs of a day's 5★ photos in <expedition>/<Edited>/<day folder>/.

Engine: LightCraft (rules/editing.yaml › lightcraft_export); the RawNIND noise model is optional.
ALWAYS works on a copy of the RAW and the .xmp. If the .xmp is the user's (or was rewritten by Adobe), its
crop and light are respected; otherwise the crop comes from the subject marked in _studio/<day>/subject.json
and the light is measured on the subject itself.

subject.json: {photo: {"kind": "bird" | "landscape", "boxes": [[x1, y1, x2, y2], ...] (the first is the main
bird), "manual_crop": bool, "no_crop": bool, "angle": degrees, "adjust": {LightCraft control: delta}}}.
species.json: {photo: name for the file}.
"""
import csv
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path

import cv2
import exifread
import numpy as np
import rawpy
import yaml
from PIL import Image

from .detector import detect
from .formats import raws
from .i18n import _, language
from .inventory import xmp_info
from .paths import RULES, WORK
from .triage import key


def tidy(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")
    return s[:1].upper() + s[1:]


def localized(value):
    """A rule value may be a plain string or {en: ..., pt: ...}."""
    return value.get(language(), value.get("en")) if isinstance(value, dict) else value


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


def xmp_with_crop(text: str, crop) -> str:
    text = re.sub(r'\s+crs:(Crop(Top|Left|Bottom|Right|Angle|ConstrainToWarp|ConstrainToUnitSquare)|HasCrop)="[^"]*"', "", text)
    if crop:
        l, t, r, b = crop
        new = (f' crs:CropTop="{t:.6f}" crs:CropLeft="{l:.6f}" crs:CropBottom="{b:.6f}" crs:CropRight="{r:.6f}"'
               ' crs:CropAngle="0" crs:CropConstrainToWarp="0" crs:CropConstrainToUnitSquare="1" crs:HasCrop="True"')
    else:
        new = ' crs:HasCrop="False"'
    return text.replace(' crs:Version=', new + ' crs:Version=', 1)


def value(text, k, default):
    m = re.search(rf'crs:{k}(?:="|>)\+?(-?[\d.]+)', text)
    return float(m.group(1)) if m else default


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


def hand_edit_candidate(info, crop, iso, line) -> str:
    """Worth editing by hand: large bird in the final frame, sharp, little noise."""
    if info["kind"] != "bird" or not info["boxes"] or iso > 3200:
        return ""
    t, b = (crop[1], crop[3]) if crop else (0, 1)
    height = (info["boxes"][0][3] - info["boxes"][0][1]) / (b - t)
    return "yes" if height >= 0.28 and float(line.get("sharpness") or 0) >= 200 else ""


def run(sheet_path: str, day: str, only=None) -> int:
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    rules = yaml.safe_load(open(RULES / "editing.yaml", encoding="utf-8"))
    names = yaml.safe_load(open(RULES / "names.yaml", encoding="utf-8"))
    engine, crop_rule, light_rule, noise = (rules[k] for k in ("lightcraft_export", "crop", "light", "noise"))
    dest = Path(sheet["destination"])
    D = dest / WORK / day
    tri = {r["file"][:-4]: r for r in csv.DictReader(open(D / "triage.csv", encoding="utf-8"))}
    subject = json.load(open(D / "subject.json", encoding="utf-8"))
    species = json.load(open(D / "species.json", encoding="utf-8"))
    raw_of = {key(p): p for p in raws(dest, f"*_{day}/RAW*")}
    pending = localized(names["species"]["unconfirmed"])
    edited = localized(names["edited_folder"])
    env = dict(os.environ)
    if engine.get("noise_models"):
        env["LIGHTCRAFT_DENOISE_MODELS"] = str(Path(engine["noise_models"]).expanduser())
    cli = os.environ.get("STUDIO_LIGHTCRAFT") or engine["cli"]
    ddmmyy = datetime.fromisoformat(day).strftime("%d%m%y")
    lines = []
    for n, stem in enumerate(sorted(subject), 1):
        if only and stem not in only:
            continue
        raw = raw_of[stem]
        info = dict(subject[stem])
        place = tri[stem]["place"]
        folder = dest / edited / raw.parent.parent.name
        name = f"{tidy(species.get(stem, pending))}_{tidy(place)}_{stem}_{ddmmyy}.jpg"
        out = folder / name
        if out.exists():
            continue
        folder.mkdir(parents=True, exist_ok=True)
        with open(raw, "rb") as fh:
            iso = int(str(exifread.process_file(fh, details=False).get("EXIF ISOSpeedRatings", 0)) or 0)
        xmp = raw.with_suffix(".xmp")
        text = xmp.read_text(encoding="utf-8", errors="replace") if xmp.exists() else ""
        respect = xmp_info(raw)[1] == "user" or "Adobe XMP Core" in text
        o = orientation(raw)
        pv = upright(preview(raw), o)
        crop, ang = None, 0.0
        boxes = [rotate_box(c, o) for c in info.get("boxes", [])]
        with tempfile.TemporaryDirectory(dir=str(dest / WORK)) as w:
            w = Path(w)
            shutil.copy2(raw, w / raw.name)
            if respect:
                if re.search(r'HasCrop(="|>)True', text):
                    crop = tuple(value(text, f"Crop{k}", d) for k, d in (("Left", 0), ("Top", 0), ("Right", 1), ("Bottom", 1)))
                (w / (raw.stem + ".xmp")).write_text(text, encoding="utf-8")
            else:
                if info["kind"] == "bird" and boxes and not info.get("manual_crop"):
                    boxes = add_neighbours(boxes, [c[1:] for c in detect(pv, crop_rule["neighbours_confidence"])],
                                           crop_rule["neighbours_reach"])
                crop = None if info.get("no_crop") else crop_frame(info["kind"], boxes, *pv.size, crop_rule)
                if text:
                    (w / (raw.stem + ".xmp")).write_text(xmp_with_crop(text, crop), encoding="utf-8")
                if info["kind"] == "landscape" and crop_rule["landscape"]["straighten_horizon"]:
                    ang = horizon(pv)
                    if not 0.15 <= abs(ang) <= 4:
                        ang = 0.0
                    ang = info.get("angle", ang)
            adj = {"light.exposure": value(text, "Exposure2012", 0.5), "light.highlights": value(text, "Highlights2012", -60),
                   "light.shadows": value(text, "Shadows2012", 95), "light.whites": value(text, "Whites2012", 15)}
            adj["ceiling"] = adj["light.exposure"] + 0.6      # brighten at most 0.6 beyond the starting point

            def develop(target, strength, side, lib):
                cmd = [cli, "run", "--library", str(w / lib), "--import", str(w / raw.name)]
                if not respect:
                    for k, v in adj.items():
                        if k != "ceiling":
                            cmd += ["develop.set", f"control={k}", f"value={v}"]
                cmd += ["develop.set", "control=detail.nrLuminance", f"value={noise['plain_luminance_reduction']}"]
                if strength:
                    cmd += ["develop.set", "control=enhance.denoise", f"value={strength}"]
                cmd += ["app.export", f"path={target}", f"longEdge={side}", f"quality={engine['jpeg_quality']}"]
                r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=900)
                if r.returncode:
                    raise RuntimeError(f"{stem}: {r.stdout[-300:]} {r.stderr[-300:]}")

            if not respect:
                for attempt in range(3):
                    try:
                        develop(w / f"m{attempt}.jpg", 0, 1400, f"libm{attempt}")
                    except (subprocess.TimeoutExpired, RuntimeError) as ex:
                        print(_("no light measurement for {stem}: {err}", stem=stem, err=str(ex)[:200]), flush=True)
                        break
                    if not adjust_light(adj, *measure(w / f"m{attempt}.jpg", info["kind"], boxes, crop), info["kind"], light_rule):
                        break
            for k, v in info.get("adjust", {}).items():                 # asked for in review: added to the measured value
                lo, hi = (-2, 3) if k == "light.exposure" else (-100, 100)
                adj[k] = round(float(np.clip(adj[k] + v, lo, hi)), 2)
            strength = next(f for ceiling, f in noise["ai_strength_by_iso"] if iso <= ceiling)
            try:
                develop(out, strength, 0, "lib")
            except (subprocess.TimeoutExpired, RuntimeError) as ex:      # one stuck photo does not stop the day
                print(_("FAILED {stem}: {err}", stem=stem, err=str(ex)[:200]), flush=True)
                continue
        if ang:
            straighten(out, ang)
        mp = Image.open(out).size
        lines.append(dict(file=stem + raw.suffix, output=str(out.relative_to(dest)), iso=iso, ai_noise=strength,
                          exposure="from your .xmp" if respect else adj["light.exposure"],
                          horizon_degrees=round(ang, 2) or "", pixels=f"{mp[0]}x{mp[1]}",
                          edit_by_hand=hand_edit_candidate(dict(info, boxes=boxes), crop, iso, tri[stem])))
        print(f"{n}/{len(subject)} {name} iso {iso} ai {strength} exp {lines[-1]['exposure']} {mp[0]}x{mp[1]}"
              + (f" horizon {ang:+.1f}" if ang else ""), flush=True)
    if lines:
        report = D / "export.csv"
        new = not report.exists()
        with open(report, "a", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, list(lines[0].keys()))
            if new:
                wr.writeheader()
            wr.writerows(lines)
    print(_("DONE {n} JPEG", n=len(lines)))
    return 0
