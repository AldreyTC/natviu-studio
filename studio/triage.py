"""Step 3: automatic triage of one day (bird detector + arithmetic; no generative AI).

For each photo in the day folders (RAW, or JPEG with no RAW):
 1. the JPEG preview embedded in the RAW (cameras store one at nearly full resolution, already
    with the in-camera framing, e.g. 4:3) → prev/ at 1600 px;
 2. bird detector (detector.py) → boxes;
 3. bird crop (15% margin) from the full-resolution preview; sharpness = 99th percentile of the
    Sobel gradient of the crop scaled to 800 px → crops/; also the bird's size in the frame, whether
    it is whole (box clear of the edges) and the sharpest spot on it (focus_peak);
 4. scenes: a gap > 10 s starts a new scene;
 5. automatic stars: 1★ no bird in a one-photo scene; 2★ no bird inside a burst; the rest "candidate".
READ-ONLY on the RAW files. Writes to <destination>/_studio/<day>/ (prev/, crops/, triage.csv, sharp.json).
Writes no .xmp (that is step 5).
"""
from __future__ import annotations
import csv
import io
import json
import re
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import rawpy
import yaml
from PIL import Image

from .detector import detect, main_bird, target
from .i18n import _
from .paths import RULES, WORK

MARGIN = 0.15


def key(p) -> str:
    """Photo name inside _studio. A camera may repeat a number on the same day (counter reset):
    those files sit in RAW-2, RAW-3… with the same name and get the suffix -2, -3 here. The RAW is not renamed."""
    p = Path(p)
    m = re.fullmatch(r"RAW-(\d+)", p.parent.name)
    return p.stem + (f"-{m.group(1)}" if m else "")


def open_preview(path: str) -> Image.Image:
    with rawpy.imread(path) as r:
        t = r.extract_thumb()
        if t.format != rawpy.ThumbFormat.JPEG:
            raise ValueError("preview is not JPEG")
        return Image.open(io.BytesIO(t.data)).convert("RGB")


def sharpness(img: Image.Image) -> float:
    g = np.asarray(img.convert("L"), dtype=np.float32)
    h, w = g.shape
    m = max(h, w)
    if m != 800:
        k = 800 / m
        g = cv2.resize(g, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    return float(np.percentile(np.hypot(gx, gy), 99))


def xmp_rating(path: str):
    x = Path(path).with_suffix(".xmp")
    if not x.exists():
        return ""
    m = re.search(r'xmp:Rating="(-?\d)"|<xmp:Rating>(-?\d)</xmp:Rating>', x.read_text(errors="replace"))
    return (m.group(1) or m.group(2)) if m else ""


def focus_peak(img: Image.Image) -> float:
    """Sharpness of the sharpest part of the bird (4×4 tiles). A sharp eye or head lifts it even when
    the rest of the body is soft. A stand-in for "eye in focus": there is no eye detector yet."""
    w, h = img.size
    best = 0.0
    for i in range(4):
        for j in range(4):
            tile = img.crop((w * i // 4, h * j // 4, w * (i + 1) // 4, h * (j + 1) // 4))
            if tile.size[0] > 8 and tile.size[1] > 8:
                best = max(best, sharpness(tile))
    return best


def open_any(p: Path) -> Image.Image:
    if p.suffix.lower() in (".jpg", ".jpeg"):
        return Image.open(p).convert("RGB")
    return open_preview(str(p))


def make(sheet: dict, day: str, progress=None) -> list:
    """Triage of one day, straight from the day folders. Resumes where it stopped (progress.jsonl).
    A work that is not of birds (travel, event) is measured by people.py instead."""
    from .export import with_species
    if not with_species(sheet):
        from .people import triage
        return triage(sheet, day, progress)
    from .library import day_files, exif, place_at, taken_at
    rules = yaml.safe_load(open(RULES / "stars.yaml", encoding="utf-8"))["automatic"]
    gap = rules["new_scene_after_seconds"]
    min_sharp = rules.get("min_sharpness")
    out = Path(sheet["destination"]) / WORK / day
    items = []
    for k, p in day_files(sheet, day).items():
        t = taken_at(sheet, p)
        x = exif(p)
        items.append(dict(path=p, name=k + p.suffix, t=t or datetime.fromisoformat(day + "T00:00:00"),
                          place=place_at(sheet, day, t), lens=x["lens"], focal=x["focal"]))
    items.sort(key=lambda x: (x["t"], x["name"]))
    if not items:
        raise ValueError(_("No photo in the folders of {day}.", day=day))
    (out / "prev").mkdir(parents=True, exist_ok=True)
    (out / "crops").mkdir(exist_ok=True)

    scene, last = 0, None
    for it in items:
        if last is None or (it["t"] - last).total_seconds() > gap:
            scene += 1
        it["scene"], last = scene, it["t"]
    size = {}
    for it in items:
        size[it["scene"]] = size.get(it["scene"], 0) + 1

    # One photo at a time (the preview takes ~87 MB of memory), freed right after.
    # Each result goes to progress.jsonl: if the computer stops, run again and it resumes.
    progress_file = out / "progress.jsonl"
    done = {}
    if progress_file.exists():
        for line in progress_file.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(line)
                if "focus_peak" in d:      # older lines lack the newer measures: measure again
                    done[d["file"]] = d
            except Exception:
                pass
    results = []
    with open(progress_file, "a", encoding="utf-8") as pf:
        for n, it in enumerate(items, 1):
            if progress:
                progress(n - 1, len(items))
            if it["name"] in done:
                row = done[it["name"]]
                row.update(scene=it["scene"], photos_in_scene=size[it["scene"]], place=it["place"])
                results.append(row)
                continue
            row = dict(file=it["name"], datetime=it["t"].isoformat(timespec="milliseconds"),
                       scene=it["scene"], photos_in_scene=size[it["scene"]], place=it["place"],
                       lens=it["lens"], focal_mm=it["focal"], bird="", conf="", n_birds="",
                       box="", bird_size="", whole="", sharpness="", focus_peak="", crop="", auto_stars="",
                       reason="", existing_xmp_rating=xmp_rating(str(it["path"])))
            try:
                img = open_any(it["path"])
            except Exception as e:
                img, row["reason"] = None, f"error: {type(e).__name__} {e}"
            if img is not None:
                W, H = img.size
                small = img.resize((1600, round(1600 * H / W))) if W > 1600 else img.copy()
                small.save(out / "prev" / (Path(it["name"]).stem + ".jpg"), quality=85)
                boxes = detect(small, what=target(sheet))      # birds, or any animal the work asks for
                row["n_birds"] = len(boxes)
                if boxes:
                    c, x1, y1, x2, y2 = main_bird(boxes)
                    bw, bh = (x2 - x1) * W, (y2 - y1) * H
                    px1, py1 = max(0, x1 * W - bw * MARGIN), max(0, y1 * H - bh * MARGIN)
                    px2, py2 = min(W, x2 * W + bw * MARGIN), min(H, y2 * H + bh * MARGIN)
                    crop = img.crop((round(px1), round(py1), round(px2), round(py2)))
                    body = img.crop((round(x1 * W), round(y1 * H), round(x2 * W), round(y2 * H)))
                    edge = 0.005
                    row.update(bird="yes", conf=round(c, 3), box=f"{x1:.3f},{y1:.3f},{x2:.3f},{y2:.3f}",
                               bird_size=round((x2 - x1) * (y2 - y1), 4),
                               whole="yes" if min(x1, y1) > edge and max(x2, y2) < 1 - edge else "no",
                               sharpness=round(sharpness(crop), 1), focus_peak=round(focus_peak(body), 1))
                    sm = crop.copy()
                    sm.thumbnail((1024, 1024))
                    crop_name = Path(it["name"]).stem + ".jpg"
                    sm.save(out / "crops" / crop_name, quality=90)
                    row["crop"] = f"crops/{crop_name}"
                    del crop, sm, body
                else:
                    row["bird"] = "no"
                del img, small
            pf.write(json.dumps(row, ensure_ascii=False) + "\n")
            pf.flush()
            results.append(row)
    if progress:
        progress(len(items), len(items))

    for row in results:
        if row["bird"] == "no":
            alone = row["photos_in_scene"] == 1
            row["auto_stars"] = 1 if alone else 2
            row["reason"] = "no_bird_alone" if alone else "no_bird_in_burst"
        elif row["bird"] == "yes":
            if min_sharp is not None and row["sharpness"] < min_sharp:
                row["auto_stars"], row["reason"] = 2, "below_min_sharpness"
            else:
                row["auto_stars"], row["reason"] = "candidate", ""
    with open(out / "triage.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(results[0].keys()))
        w.writeheader()
        w.writerows(results)
    json.dump({r["file"]: r["sharpness"] for r in results if r["sharpness"] != ""},
              open(out / "sharp.json", "w"), indent=1)
    return results


def run(sheet_path: str, day: str, workers: int = 1) -> int:
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    print(_("{day}: loading the detector…", day=day), flush=True)
    try:
        results = make(sheet, day, lambda d, t: print(f"  {d}/{t}", flush=True) if d and d % 25 == 0 else None)
    except ValueError as e:
        print(e)
        return 1
    print(summary(results, Path(sheet["destination"]) / WORK / day))
    return 0


def summary(rs, out) -> str:
    with_bird = [r for r in rs if r["bird"] == "yes"]
    s = [_("Triage: {n} photos in {s} scenes. With bird: {b}. No bird: {nb} (1★: {one}, 2★: {two}). "
           "Candidates: {c}. Errors: {e}.", n=len(rs), s=len({r["scene"] for r in rs}), b=len(with_bird),
           nb=sum(1 for r in rs if r["bird"] == "no"), one=sum(1 for r in rs if r["auto_stars"] == 1),
           two=sum(1 for r in rs if r["auto_stars"] == 2), c=sum(1 for r in rs if r["auto_stars"] == "candidate"),
           e=sum(1 for r in rs if str(r["reason"]).startswith("error")))]
    if with_bird:
        v = np.percentile(np.array([r["sharpness"] for r in with_bird]), [10, 50, 90])
        s.append(_("Bird sharpness (p99 Sobel): p10 {a:.0f}, median {b:.0f}, p90 {c:.0f}", a=v[0], b=v[1], c=v[2]))
    # comparison with the ratings already in the .xmp files
    ex = [r for r in rs if r["existing_xmp_rating"] != ""]
    if ex:
        s.append("\n" + _("Compared with the {n} existing .xmp:", n=len(ex)))
        for stars in sorted({r["existing_xmp_rating"] for r in ex}):
            g = [r for r in ex if r["existing_xmp_rating"] == stars]
            s.append("  " + _("xmp {s}★: {n} photos; the detector saw a bird in {b}", s=stars, n=len(g),
                              b=sum(1 for r in g if r["bird"] == "yes")))
    s.append("\n" + _("Output: {out}", out=out))
    return "\n".join(s)
