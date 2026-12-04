from __future__ import annotations
"""Step 7: edit in the .xmp (Camera Raw format) for 4★ and 5★ photos (and those marked as landscape).

Settings from rules/editing.yaml (base + profile). A 3:2 crop around the bird when it is small in the
frame. Writes only to Studio's own .xmp files that have no crs: settings yet (never to the user's .xmp,
never over existing settings). The RAW is never touched.
"""
import csv
import json
import math
import re
from collections import Counter
from pathlib import Path

import cv2
import exifread
import numpy as np
import yaml
from PIL import Image

from .formats import raws
from .i18n import _
from .inventory import xmp_info
from .paths import RULES, WORK
from .rate import XMP
from .triage import key

ATTRS = {"Exposure2012", "Contrast2012", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012",
         "Texture", "Clarity2012", "Vibrance", "Saturation", "Sharpness", "SharpenRadius", "SharpenDetail",
         "LuminanceSmoothing", "ColorNoiseReduction", "PostCropVignetteAmount", "AutoLateralCA"}
SIGNED = {"Exposure2012", "Contrast2012", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012",
          "Texture", "Clarity2012", "Vibrance", "Saturation", "SharpenRadius", "PostCropVignetteAmount"}


def fmt(k, v):
    if k == "Exposure2012":
        return f"{float(v):+.2f}"
    if k == "SharpenRadius":
        return f"+{float(v):.1f}"
    if k in SIGNED:
        return "0" if float(v) == 0 else f"{int(v):+d}"
    return str(int(v) if isinstance(v, (int, float)) else v)


def lstar(img: np.ndarray) -> float:
    lab = cv2.cvtColor(img, cv2.COLOR_RGB2LAB)
    return float(np.median(lab[:, :, 0])) * 100.0 / 255.0


def choose_profile(D, row, iso, box, landscape, rules, ev):
    base = dict(rules["base"])
    profiles, names = rules["profiles"], ["base"]
    if landscape:
        base.update(profiles["landscape"]["adjust"])
        return base, ["base", "landscape"]
    area = 0
    light = None
    if box:
        x1, y1, x2, y2 = box
        area = (x2 - x1) * (y2 - y1)
        crop = np.asarray(Image.open(D / row["crop"]).convert("RGB"))
        bird = lstar(crop)
        prev = np.asarray(Image.open(D / "prev" / (Path(row["file"]).stem + ".jpg")).convert("RGB"))
        h, w = prev.shape[:2]
        mask = np.ones((h, w), bool)
        mask[int(y1 * h):int(y2 * h), int(x1 * w):int(x2 * w)] = False
        outside = float(np.median(cv2.cvtColor(prev, cv2.COLOR_RGB2LAB)[:, :, 0][mask])) * 100 / 255
        if bird < 45 and outside > 70:
            light = "bird_against_sky"
        elif bird < 30:
            light = "dark_bird"
    if light:
        base.update(profiles[light]["adjust"])
        names.append(light)
    else:  # gentle exposure tweak from the median measured in the basic edit (0.85 = typical)
        base["Exposure2012"] = round(float(base["Exposure2012"]) + float(np.clip((ev - 0.85) * 0.25, -0.3, 0.3)), 2)
    if area > 0.25:
        base.update(profiles["portrait"]["adjust"])
        names.append("portrait")
    if iso and iso >= 6400:
        base.update(profiles["high_iso"]["adjust"])
        names.append("high_iso")
    return base, names


def crop_box(box, W, H):
    """3:2 crop around the bird, only when it is small. Returns (top, left, bottom, right, megapixels) or None."""
    x1, y1, x2, y2 = box
    bw, bh = (x2 - x1) * W, (y2 - y1) * H
    if (x2 - x1) * (y2 - y1) > 0.20:
        return None
    min_h = math.sqrt(5.6e6 / 1.5)                 # at least "A4 acceptable" (240 dpi)
    ch = max(bh * 2.0, bw * 1.7 / 1.5, min_h)
    cw = ch * 1.5
    if cw > W:
        cw, ch = W, W / 1.5
    ch = min(ch, H)
    if (cw * ch) > 0.9 * W * H:
        return None
    cx, cy = (x1 + x2) / 2 * W, (y1 + y2) / 2 * H
    left = min(max(cx - cw / 2, 0), W - cw)
    top = min(max(cy - ch / 2, 0), H - ch)
    return top / H, left / W, (top + ch) / H, (left + cw) / W, cw * ch / 1e6


def write(xmp: Path, adj: dict, crop):
    t = xmp.read_text(encoding="utf-8") if xmp.exists() else XMP.format(stars=4, items="     <rdf:li>Natviu Studio</rdf:li>")
    if "crs:" in t:
        return "already_has_settings"
    attrs = {"Version": "18.6", "ProcessVersion": "15.4", "WhiteBalance": "As Shot", "ToneCurveName2012": "Custom",
             "HasSettings": "True", "AlreadyApplied": "False"}
    if adj.get("CameraProfile"):
        attrs["CameraProfile"] = adj["CameraProfile"]
    for k, v in adj.items():
        if k in ATTRS:
            attrs[k] = fmt(k, v)
    if crop:
        top, left, bottom, right, _mp = crop
        attrs.update(CropTop=f"{top:.6f}", CropLeft=f"{left:.6f}", CropBottom=f"{bottom:.6f}", CropRight=f"{right:.6f}",
                     CropAngle="0", CropConstrainToWarp="0", CropConstrainToUnitSquare="1", HasCrop="True")
    else:
        attrs["HasCrop"] = "False"
    text = " ".join(f'crs:{k}="{v}"' for k, v in attrs.items())
    curve = ("<crs:ToneCurvePV2012><rdf:Seq>" + "".join(f"<rdf:li>{x}, {y}</rdf:li>" for x, y in
             [[0, 0], [64, 58], [128, 128], [192, 198], [255, 255]]) + "</rdf:Seq></crs:ToneCurvePV2012>")
    ns = 'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"'
    m = re.search(r"<rdf:Description[^>]*?(/?)>", t, re.S)
    if not m:
        return "unknown_format"
    opening = t[m.start():m.end()]
    closed = m.group(1) == "/"
    body = opening[:-2] if closed else opening[:-1]
    new = body + f" {ns} {text}>" + curve + ("</rdf:Description>" if closed else "")
    t = t[:m.start()] + new + t[m.end():]
    import xml.dom.minidom as md
    md.parseString(t)                                   # write valid XML only
    xmp.write_text(t, encoding="utf-8")
    return "written"


def run(sheet_path: str, day: str, simulate: bool) -> int:
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    rules = yaml.safe_load(open(RULES / "editing.yaml", encoding="utf-8"))
    dest = Path(sheet["destination"])
    D = dest / WORK / day
    tri = {r["file"][:-4]: r for r in csv.DictReader(open(D / "triage.csv", encoding="utf-8"))}
    rat = {r["file"][:-4]: r for r in csv.DictReader(open(D / "rating.csv", encoding="utf-8"))}
    rv = json.load(open(D / "review.json")) if (D / "review.json").exists() else {"photos": {}}
    evf = D / "basic_edit.csv"
    evs = {r["file"][:-4]: float(r["ev"]) for r in csv.DictReader(open(evf, encoding="utf-8"))} if evf.exists() else {}
    raw_of = {key(p): p for p in raws(dest, f"*_{day}/RAW*")}
    lines = []
    for stem, a in rat.items():
        f = rv["photos"].get(stem, {})
        if f.get("rejected") or stem not in raw_of:
            continue
        stars = f.get("stars", int(a["stars"]))
        landscape = bool(f.get("landscape"))
        if stars < 4 and not landscape:
            continue
        raw, r = raw_of[stem], tri[stem]
        xmp = raw.with_suffix(".xmp")
        if xmp.exists() and xmp_info(raw)[1] == "user":
            lines.append(dict(file=stem + raw.suffix, stars=stars, profile="", exposure="", crop="", mp="",
                              result="user_xmp_untouched"))
            continue
        with open(raw, "rb") as fh:
            tags = exifread.process_file(fh, details=False)
        iso = int(str(tags.get("EXIF ISOSpeedRatings", 0)) or 0)
        orient = str(tags.get("Image Orientation", "Horizontal (normal)"))
        box = tuple(map(float, r["box"].split(","))) if r["box"] else None
        adj, names = choose_profile(D, r, iso, box, landscape, rules, evs.get(stem, 0.85))
        crop = None
        if box and not landscape and orient.startswith("Horizontal"):
            prevw = Image.open(D / "prev" / f"{stem}.jpg").size
            # real frame size (the .xmp crop is a fraction of it)
            W = int(str(tags.get("EXIF ExifImageWidth", prevw[0] * 4)))
            H = int(str(tags.get("EXIF ExifImageLength", prevw[1] * 4)))
            crop = crop_box(box, W, H)
        res = "simulation" if simulate else write(xmp, adj, crop)
        lines.append(dict(file=stem + raw.suffix, stars=stars, profile="+".join(names),
                          exposure=fmt("Exposure2012", adj["Exposure2012"]), crop="yes" if crop else "no",
                          mp=round(crop[4], 1) if crop else "", result=res))
    if lines:
        with open(D / "edit.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, list(lines[0].keys()))
            w.writeheader()
            w.writerows(lines)
    print(_("{day}: {n} photos 4★/5★/landscape. Result: {res}; cropped: {c}; profiles: {p}", day=day, n=len(lines),
            res=dict(Counter(l["result"] for l in lines)), c=sum(1 for l in lines if l["crop"] == "yes"),
            p=dict(Counter(l["profile"] for l in lines if l["profile"]))))
    return 0
