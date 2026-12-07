"""Basic automatic edit, ONLY to see the photos better in review (changes neither RAW nor .xmp).

Brightens underexposed photos and recovers blown skies, close to the starting point of `base` and the
`dark_bird` profile in rules/editing.yaml: exposure from the median of the bird crop, shadows lifted,
highlights compressed. The same EV is later used in step 7 as the .xmp's Exposure2012.
"""
from __future__ import annotations
import csv
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

from .i18n import _
from .paths import WORK

TARGET = 0.20          # desired linear luminance for the bird's median (mid grey ≈ 0.18)
EV_MIN, EV_MAX = -0.7, 2.6


def _lin(a):
    return np.power(np.clip(a, 0, 1), 2.2)


def _srgb(a):
    return np.power(np.clip(a, 0, 1), 1 / 2.2)


def auto_ev(arr_u8: np.ndarray, box=None) -> float:
    """EV that brings the median of the bird (or of the centre) to the target."""
    h, w = arr_u8.shape[:2]
    if box:
        x1, y1, x2, y2 = box
        reg = arr_u8[int(y1 * h):max(int(y2 * h), int(y1 * h) + 1), int(x1 * w):max(int(x2 * w), int(x1 * w) + 1)]
    else:
        reg = arr_u8[h // 4: 3 * h // 4, w // 4: 3 * w // 4]
    lum = _lin(reg.astype(np.float32).mean(axis=2) / 255.0)
    med = float(np.median(lum)) or 1e-4
    return float(np.clip(np.log2(TARGET / med), EV_MIN, EV_MAX))


def adjust(arr_u8: np.ndarray, ev: float, shadows=0.35, highlights=0.6) -> np.ndarray:
    """Applies exposure, lifts shadows and compresses highlights."""
    x = _lin(arr_u8.astype(np.float32) / 255.0) * (2.0 ** ev)
    lum = x.mean(axis=2, keepdims=True) + 1e-6
    # shadows: lift the dark without blowing the bright
    l2 = lum + shadows * 0.25 * (1 - np.clip(lum, 0, 1)) ** 3 * lum
    # highlights: soft knee from 0.6
    knee = 0.6
    l3 = np.where(l2 > knee, knee + (1 - knee) * (1 - np.exp(-(l2 - knee) / ((1 - knee) * (2 - highlights)))), l2)
    x = np.clip(x * (l3 / lum), 0, 1)
    return (np.clip(_srgb(x), 0, 1) * 255 + 0.5).astype(np.uint8)


def run(sheet_path: str, day: str) -> int:
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    D = Path(sheet["destination"]) / WORK / day
    tri = list(csv.DictReader(open(D / "triage.csv", encoding="utf-8")))
    (D / "prev_ed").mkdir(exist_ok=True)
    (D / "crops_ed").mkdir(exist_ok=True)
    lines = []
    for r in tri:
        stem = r["file"][:-4]
        prev = D / "prev" / f"{stem}.jpg"
        if not prev.exists():
            continue
        im = np.asarray(Image.open(prev).convert("RGB"))
        box = tuple(map(float, r["box"].split(","))) if r["box"] else None
        ev = auto_ev(im, box)
        Image.fromarray(adjust(im, ev)).save(D / "prev_ed" / f"{stem}.jpg", quality=88)
        if r["crop"]:
            c = np.asarray(Image.open(D / r["crop"]).convert("RGB"))
            Image.fromarray(adjust(c, auto_ev(c))).save(D / "crops_ed" / f"{stem}.jpg", quality=90)
        lines.append(dict(file=r["file"], ev=round(ev, 2), profile="dark_bird" if ev >= 0.9 else "base"))
    with open(D / "basic_edit.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["file", "ev", "profile"])
        w.writeheader()
        w.writerows(lines)
    evs = np.array([float(l["ev"]) for l in lines])
    print(_("{n} photos. Suggested EV: median {m:+.2f}, p10 {a:+.2f}, p90 {b:+.2f}; {d} dark (dark_bird profile)",
            n=len(lines), m=np.median(evs), a=np.percentile(evs, 10), b=np.percentile(evs, 90),
            d=int((evs >= 0.9).sum())))
    return 0
