"""Phase 3: develop the RAW files and export the JPEGs, with LightCraft (rules/editing.yaml, export.yaml).

Per photo, in <destination>/_studio/<day>/develop.json:
  {key: {"kind": "bird" | "landscape" | "other", "boxes": [[x1, y1, x2, y2], …] (as seen, the main bird
   first), "crop": [left, top, right, bottom] | null, "angle": degrees, "auto": {control: value} (light
   measured on the bird), "adjust": {control: delta} (the user's sliders), "no_crop": bool,
   "user_crop": [left, top, right, bottom] (drawn by hand, replaces "crop"),
   "wb": {"wb.temp": K, "wb.tint": n} (the camera's white balance, read once: temperature and tint
   are set as a change from it)}}
The automatic part is measured once and kept, so a photo adjusted by hand comes out the same when it
is exported again. LightCraft always works on a COPY of the RAW; the original RAW and the user's .xmp
are never changed. If the user has an .xmp of their own, its crop and light are respected.
"""
from __future__ import annotations
import csv
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

from .export import (add_neighbours, adjust_light, crop_frame, horizon, localized, measure, orientation,
                     preview, rotate_box, straighten, upright)
from .i18n import _, language
from .inventory import xmp_info
from .paths import DATA, RULES, WORK

CONTROLS = {"light.exposure": (-2.0, 3.0), "light.highlights": (-100, 100), "light.shadows": (-100, 100),
            "light.whites": (-100, 100), "light.blacks": (-100, 100), "light.contrast": (-100, 100),
            "color.vibrance": (-100, 100), "color.saturation": (-100, 100),
            "effects.clarity": (-100, 100), "detail.sharpenAmount": (0, 150), "detail.nrLuminance": (0, 100)}
# White balance: the user's change from the camera's own value (LightCraft takes absolute values).
WB = {"wb.temp": (-3000, 3000), "wb.tint": (-60, 60)}
WB_LIMITS = {"wb.temp": (2000, 50000), "wb.tint": (-150, 150)}
_LOCK = threading.Lock()          # one LightCraft at a time
_DATA = threading.RLock()         # one read-change-write of develop.json at a time (export runs beside the screen)

XMP_CROP = """<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Natviu Studio">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about="" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"
    xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:CreatorTool="Natviu Studio"
    {crop} crs:Version="18.6" crs:ProcessVersion="15.4" crs:HasSettings="True"/>
 </rdf:RDF>
</x:xmpmeta>
"""


def rules():
    return (yaml.safe_load(open(RULES / "editing.yaml", encoding="utf-8")),
            yaml.safe_load(open(RULES / "export.yaml", encoding="utf-8")))


def settings() -> dict:
    f = DATA / "settings.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        return {}


def engine() -> tuple:
    """(path to lightcraft-cli or '', environment). The STUDIO_LIGHTCRAFT variable comes first, then the
    path saved in the interface, then rules/editing.yaml."""
    ed, _ex = rules()
    lc = ed["lightcraft_export"]
    s = settings()
    cli = os.environ.get("STUDIO_LIGHTCRAFT") or s.get("lightcraft") or lc["cli"]
    found = cli if Path(cli).is_file() else (shutil.which(cli) or "")
    if not found:                                # downloaded by the installed program (studio/tools.py)
        from .tools import lightcraft_path
        own = lightcraft_path()
        found = str(own) if own.is_file() else ""
    env = dict(os.environ)
    models = os.environ.get("LIGHTCRAFT_DENOISE_MODELS") or s.get("noise_models") or lc.get("noise_models")
    if models:
        env["LIGHTCRAFT_DENOISE_MODELS"] = str(Path(models).expanduser())
    return found, env


def work_dir(sheet: dict, day: str) -> Path:
    return Path(sheet["destination"]) / WORK / day


def load(sheet: dict, day: str) -> dict:
    f = work_dir(sheet, day) / "develop.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        return {}


def save(sheet: dict, day: str, data: dict) -> None:
    f = work_dir(sheet, day) / "develop.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def triage_rows(sheet: dict, day: str) -> dict:
    f = work_dir(sheet, day) / "triage.csv"
    return {Path(r["file"]).stem: r for r in csv.DictReader(open(f, encoding="utf-8"))} if f.exists() else {}


def user_xmp(raw: Path) -> str:
    """The user's own .xmp text ('' if none or if Studio wrote it)."""
    has, owner = xmp_info(raw)
    if has == "no":
        return ""
    x = next(raw.with_suffix(e) for e in (".xmp", ".XMP") if raw.with_suffix(e).exists())
    text = x.read_text(encoding="utf-8", errors="replace")
    return text if owner != "studio" or "Adobe XMP Core" in text else ""


def frame(sheet: dict, day: str, key: str, raw: Path, info: dict) -> dict:
    """Subject, boxes and crop of one photo (found once, then kept in develop.json)."""
    from .detector import detect, target
    ed, _ex = rules()
    rule = ed["crop"]
    subject = json.loads((work_dir(sheet, day) / "subject.json").read_text(encoding="utf-8")) \
        if (work_dir(sheet, day) / "subject.json").exists() else {}
    row = triage_rows(sheet, day).get(key, {})
    o = orientation(raw)
    pv = upright(preview(raw), o)
    if subject.get(key, {}).get("kind") == "landscape":
        kind, boxes = "landscape", []
    elif row.get("box"):
        kind, boxes = "bird", [rotate_box([float(v) for v in row["box"].split(",")], o)]
        boxes = add_neighbours(boxes, [c[1:] for c in detect(pv, rule["neighbours_confidence"], target(sheet))], rule["neighbours_reach"])
    else:
        kind, boxes = "other", []
    info.update(kind=kind, boxes=[[round(v, 4) for v in b] for b in boxes],
                crop=crop_frame(kind, boxes, *pv.size, rule), angle=0.0)
    if kind == "landscape" and rule["landscape"]["straighten_horizon"]:
        a = horizon(pv)
        info["angle"] = round(a, 2) if 0.15 <= abs(a) <= 4 else 0.0
    return info


def _run(cli, env, w: Path, raw: Path, xmp_text: str, sets: dict, target: Path, side: int, quality: int, denoise: int):
    """One LightCraft export, on a copy of the RAW inside the work folder w."""
    copy = w / raw.name
    if not copy.exists():
        shutil.copy2(raw, copy)
    (w / (raw.stem + ".xmp")).write_text(xmp_text, encoding="utf-8")
    lib = w / f"lib{len(list(w.glob('lib*')))}"
    cmd = [cli, "run", "--library", str(lib), "--import", str(copy)]
    for k, v in sets.items():
        cmd += ["develop.set", f"control={k}", f"value={v}"]
    if "detail.nrLuminance" not in sets:     # no noise reduction unless the user asks for it
        cmd += ["develop.set", "control=detail.nrLuminance", "value=0"]
    if denoise:
        cmd += ["develop.set", "control=enhance.denoise", f"value={denoise}"]
    cmd += ["app.export", f"path={target}", f"longEdge={side}", f"quality={quality}"]
    # On Windows the installed program has no console: keep LightCraft from opening a black window.
    hide = {"creationflags": 0x08000000} if os.name == "nt" else {}   # CREATE_NO_WINDOW
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=900, **hide)
    if r.returncode:
        raise RuntimeError(f"{raw.name}: {r.stdout[-300:]} {r.stderr[-300:]}")


def as_shot(raw: Path, w: Path | None = None) -> dict:
    """The camera's white balance as LightCraft reads it ({"wb.temp": 4626, "wb.tint": 51})."""
    cli, env = engine()
    if not cli:
        return {}

    def read(w: Path) -> dict:
        copy = w / raw.name
        if not copy.exists():
            shutil.copy2(raw, copy)
        hide = {"creationflags": 0x08000000} if os.name == "nt" else {}
        r = subprocess.run([cli, "run", "--library", str(w / "libwb"), "--import", str(copy), "develop.controls"],
                           capture_output=True, text=True, env=env, timeout=300, **hide)
        for line in r.stdout.splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("command") == "develop.controls" and d.get("ok"):
                return {c["id"]: c["value"] for c in d["result"] if c["id"] in WB}
        return {}

    if w:
        return read(w)
    with tempfile.TemporaryDirectory() as t:
        return read(Path(t))


def crop_xmp(crop) -> str:
    if not crop:
        return XMP_CROP.format(crop='crs:HasCrop="False"')
    l, t, r, b = crop
    return XMP_CROP.format(crop=f'crs:CropTop="{t:.6f}" crs:CropLeft="{l:.6f}" crs:CropBottom="{b:.6f}" '
                                f'crs:CropRight="{r:.6f}" crs:CropAngle="0" crs:CropConstrainToWarp="0" '
                                f'crs:CropConstrainToUnitSquare="1" crs:HasCrop="True"')


def prepare(sheet: dict, day: str, key: str, raw: Path) -> dict:
    """Subject, crop and the light measured on the subject (LightCraft test renders), kept in develop.json."""
    info = load(sheet, day).get(key, {})
    if "auto" in info and "crop" in info:
        if _needs_wb(info, info.get("adjust", {})):
            wb = as_shot(raw)                  # settings pasted on a photo prepared before white balance
            with _DATA:
                data = load(sheet, day)
                info = data.setdefault(key, info)
                info["wb"], info["wb_read"] = wb, True
                save(sheet, day, data)
        return info
    cli, env = engine()
    if not cli:
        raise RuntimeError(_("LightCraft was not found. Give its location in Develop."))
    ed, _ex = rules()
    info = frame(sheet, day, key, raw, info)
    mine = user_xmp(raw)
    if mine:                                   # the user's own edit: light and crop come from their .xmp
        info["auto"], info["respect"] = {}, True
    else:
        auto = {"light.exposure": 0.5, "light.highlights": -60, "light.shadows": 95, "light.whites": 15}
        auto["ceiling"] = auto["light.exposure"] + 0.6
        with _LOCK, tempfile.TemporaryDirectory(dir=str(work_dir(sheet, day))) as w:
            w = Path(w)
            for attempt in range(3):
                test = w / f"m{attempt}.jpg"
                _run(cli, env, w, raw, crop_xmp(info["crop"]), {k: v for k, v in auto.items() if k != "ceiling"},
                     test, 1400, 85, 0)
                if not adjust_light(auto, *measure(test, info["kind"], info["boxes"], info["crop"]),
                                    info["kind"], ed["light"]):
                    break
            info["wb"], info["wb_read"] = as_shot(raw, w), True
        auto.pop("ceiling", None)
        info["auto"], info["respect"] = auto, False
    info.setdefault("adjust", {})
    with _DATA:
        data = load(sheet, day)
        now = data.get(key, {})
        for k in ("adjust", "no_crop", "user_crop", "exported"):   # set meanwhile on the screen or by an export
            if k in now:
                info[k] = now[k]
        data[key] = info
        save(sheet, day, data)
    return info


def _needs_wb(info: dict, adjust: dict) -> bool:
    """The camera's white balance is read once, the first time a white-balance slider is used."""
    return not info.get("wb") and not info.get("wb_read") and any(k in WB for k in adjust)


def final_values(info: dict) -> dict:
    out = {}
    for k, (lo, hi) in CONTROLS.items():
        if k in info.get("auto", {}) or k in info.get("adjust", {}):
            v = float(info.get("auto", {}).get(k, 0)) + float(info.get("adjust", {}).get(k, 0))
            out[k] = round(float(np.clip(v, lo, hi)), 2)
    for k, (lo, hi) in WB_LIMITS.items():
        if info.get("adjust", {}).get(k) and k in info.get("wb", {}) and not info.get("respect"):
            out[k] = round(float(np.clip(float(info["wb"][k]) + float(info["adjust"][k]), lo, hi)))
    return out


def crop_of(info: dict):
    """The crop that goes out: none, the user's own, or the automatic one."""
    if info.get("no_crop"):
        return None
    return info.get("user_crop") or info.get("crop")


def xmp_for(raw: Path, info: dict) -> str:
    if info.get("respect"):
        return user_xmp(raw)
    return crop_xmp(crop_of(info))


def render_preview(sheet: dict, day: str, key: str, raw: Path) -> Path:
    """The photo as it will come out (1400 px; no AI noise reduction, so it is quick). Cached by its settings."""
    info = prepare(sheet, day, key, raw)
    sets = {} if info.get("respect") else final_values(info)
    if info.get("respect"):
        sets = {k: v for k, v in final_values(dict(info, auto={k: 0 for k in CONTROLS})).items() if v}
    h = hashlib.sha1(json.dumps([sets, crop_of(info)], sort_keys=True).encode()).hexdigest()[:10]
    out = work_dir(sheet, day) / "develop" / f"{key}_{h}.jpg"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    for old in out.parent.glob(f"{key}_*.jpg"):      # only previews: cached images, rebuilt on demand
        old.unlink()
    cli, env = engine()
    with _LOCK, tempfile.TemporaryDirectory(dir=str(work_dir(sheet, day))) as w:
        _run(cli, env, Path(w), raw, xmp_for(raw, info), sets, out, 1400, 85, 0)
    if info.get("angle") and not info.get("respect"):
        straighten(out, info["angle"])
    return out


NO_CROP = object()


def set_adjust(sheet: dict, day: str, key: str, adjust: dict | None = None, no_crop: bool | None = None,
               crop=NO_CROP, raw: Path | None = None) -> dict:
    """The user's sliders, "no crop", and the crop drawn by hand (None = back to the automatic one)."""
    wb = None
    if adjust is not None and raw and _needs_wb(load(sheet, day).get(key, {}), {k: v for k, v in adjust.items() if v}):
        try:
            wb = as_shot(raw)                    # photos prepared before white balance was offered
        except (OSError, subprocess.TimeoutExpired):
            wb = {}
    with _DATA:
        return _set_adjust(sheet, day, key, adjust, no_crop, crop, wb)


def _set_adjust(sheet, day, key, adjust, no_crop, crop, wb) -> dict:
    data = load(sheet, day)
    info = data.setdefault(key, {})
    if adjust is not None:
        clean = {}
        for k, v in adjust.items():
            if k in CONTROLS and v not in (None, 0, 0.0):
                lo, hi = CONTROLS[k]
                clean[k] = round(float(np.clip(float(v), lo - hi, hi - lo)), 2)
            elif k in WB and v not in (None, 0, 0.0):
                clean[k] = round(float(np.clip(float(v), *WB[k])))
        info["adjust"] = clean
        if wb is not None and not info.get("wb"):
            info["wb"], info["wb_read"] = wb, True
    if no_crop is not None:
        info["no_crop"] = bool(no_crop)
    if crop is not NO_CROP:
        if crop is None:
            info.pop("user_crop", None)
        else:
            l, t, r, b = [float(np.clip(float(v), 0, 1)) for v in crop]
            if r - l < 0.05 or b - t < 0.05:
                raise ValueError("crop too small")
            info["user_crop"] = [round(l, 4), round(t, 4), round(r, 4), round(b, 4)]
            info["no_crop"] = False
    save(sheet, day, data)
    return info


def copy_settings(sheet: dict, day: str, source: str, targets: list) -> int:
    with _DATA:
        return _copy_settings(sheet, day, source, targets)


def _copy_settings(sheet: dict, day: str, source: str, targets: list) -> int:
    data = load(sheet, day)
    src = data.get(source, {})
    for k in targets:
        if k == source:
            continue
        info = data.setdefault(k, {})
        info["adjust"] = dict(src.get("adjust", {}))
        info["no_crop"] = bool(src.get("no_crop"))
    save(sheet, day, data)
    return len([k for k in targets if k != source])


def keep_old(dest: Path, f: Path) -> None:
    """A JPEG about to be replaced goes to _to_delete/ (nothing is deleted)."""
    if f.exists():
        old = dest / "_to_delete" / f"replaced_{datetime.now():%Y%m%d-%H%M%S}" / f.relative_to(dest)
        old.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(f), str(old))


def keep_renamed(dest: Path, f: Path, key: str) -> None:
    """An older JPEG of the same original under another name (the species was confirmed or changed
    since: "Especie-pendente_..._ATC06087_030926.jpg" → "Arara-azul_..._ATC06087_030926.jpg") also
    goes to _to_delete/, so a folder never holds two versions of one photo. The original is told by
    its whole name (key): IMG_0042 and DSC_0042 of the same day are two photos."""
    at = f.stem.rfind(key)
    if at <= 0 or not f.parent.is_dir():
        return                             # no species or place before the name: nothing was renamed
    tail = "_" + f.stem[at:] + f.suffix
    for old in f.parent.iterdir():
        if old.name != f.name and old.name.endswith(tail):
            keep_old(dest, old)


def save_jpeg(src: Image.Image, extra: dict, f: Path, long_side: int | None, quality: int, max_mb: float | None):
    im = src
    if long_side and max(im.size) > long_side:
        im = im.copy()
        im.thumbnail((long_side, long_side), Image.LANCZOS)
    f.parent.mkdir(parents=True, exist_ok=True)
    q = quality
    while True:
        im.save(f, quality=q, **extra)
        if not max_mb or f.stat().st_size <= max_mb * 1e6 or q <= 60:
            break
        q -= 5
    if max_mb and f.stat().st_size > max_mb * 1e6:   # still too big: make it smaller
        while f.stat().st_size > max_mb * 1e6:
            im = im.resize((int(im.width * 0.9), int(im.height * 0.9)), Image.LANCZOS)
            im.save(f, quality=q, **extra)


def file_name(sheet: dict, day: str, key: str, known: dict | None = None) -> str:
    """Name of the edited JPEG of one photo. `known`: the day's files already read (day_notes), when
    the names of many photos are wanted."""
    from .export import edited_name
    from .rate import species_for
    n = known or day_notes(sheet, day)
    sp, _sure = species_for(key, n["ids"], n["species"], language())
    return edited_name(sheet, sp, n["triage"].get(key, {}).get("place", ""), key, day)


def day_notes(sheet: dict, day: str) -> dict:
    from .rate import read_json
    w = work_dir(sheet, day)
    return dict(ids=read_json(w / "ids.json", {}), species=read_json(w / "species.json", {}),
                triage=triage_rows(sheet, day))


def marks(sheet: dict, day: str, min_stars: int = 5) -> dict:
    """{photo key: {"develop": bool, "yours": bool, "record": bool}} for every photo of the day.
    Stars say how good a photo is; "develop" says what goes on to Develop, eBird, WikiAves and the
    book. Automatically: final stars (yours, else automatic) at or above min_stars, photos marked as
    landscape with at least 4 stars, and the "only record" of a scene with no good photo (rate.py).
    The user can turn it on or off on any photo (review.json "develop"); a discarded photo never
    goes on. Travel and event works get no automatic 5 stars, so there the 4 stars go on too. Only
    RAW files are developed: a photo that is only a JPEG is never marked automatically."""
    from .export import with_species
    from .formats import is_raw
    from .library import day_files
    from .rate import read_json
    if not with_species(sheet):
        min_stars = min(min_stars, 4)
    w = work_dir(sheet, day)
    auto = read_json(w / "ratings.json", {})
    review = read_json(w / "review.json", {"photos": {}}).get("photos", {})
    subject = read_json(w / "subject.json", {})
    out = {}
    for k, p in day_files(sheet, day).items():
        rv, a = review.get(k, {}), auto.get(k + p.suffix, {})
        record = bool(a.get("record"))
        if rv.get("rejected"):
            out[k] = dict(develop=False, yours=False, record=record)
            continue
        if "develop" in rv:
            out[k] = dict(develop=bool(rv["develop"]), yours=True, record=record)
            continue
        s = rv.get("stars", a.get("stars"))
        land = subject.get(k, {}).get("kind") == "landscape"
        on = s is not None and is_raw(p) and (s >= min_stars or (land and s >= 4) or (record and "stars" not in rv))
        out[k] = dict(develop=bool(on), yours=False, record=record)
    return out


def to_develop(sheet: dict, day: str, min_stars: int = 5) -> list:
    """Photos to develop: those marked "develop" (see marks()). min_stars 0: every RAW of the day
    that was not discarded, for a day with no stars yet (developing does not need them)."""
    if min_stars <= 0:
        from .formats import is_raw
        from .library import day_files
        from .rate import read_json
        review = read_json(work_dir(sheet, day) / "review.json", {"photos": {}}).get("photos", {})
        return sorted(k for k, p in day_files(sheet, day).items() if is_raw(p) and not review.get(k, {}).get("rejected"))
    from .formats import is_raw
    from .library import day_files
    files = day_files(sheet, day)
    return sorted(k for k, m in marks(sheet, day, min_stars).items() if m["develop"] and is_raw(files[k]))


def export_day(sheet: dict, day: str, keys: list, targets: dict, progress=None) -> dict:
    """Master JPEG (full size, noise reduction by ISO) in Edited/<day folder>/, plus the chosen copies
    (WikiAves, eBird, custom). A JPEG being replaced first goes to _to_delete/."""
    from .library import day_files, day_label, exif
    cli, env = engine()
    if not cli:
        raise RuntimeError(_("LightCraft was not found. Give its location in Develop."))
    ed, ex = rules()
    names = yaml.safe_load(open(RULES / "names.yaml", encoding="utf-8"))
    dest = Path(sheet["destination"])
    files = day_files(sheet, day)
    done, failed, lines = 0, [], []
    for n, key in enumerate(keys):
        if progress:
            progress(n, len(keys))
        raw = files.get(key)
        if not raw:
            continue
        try:
            info = prepare(sheet, day, key, raw)
            iso = int(float(exif(raw)["iso"] or 0))
            strength = next(f for ceiling, f in ed["noise"]["ai_strength_by_iso"] if iso <= ceiling)
            name = file_name(sheet, day, key)
            master = dest / localized(names["edited_folder"]) / day_label(sheet, raw, day) / name
            sets = {} if info.get("respect") else final_values(info)
            with _LOCK, tempfile.TemporaryDirectory(dir=str(work_dir(sheet, day))) as w:
                tmp = Path(w) / "out.jpg"
                _run(cli, env, Path(w), raw, xmp_for(raw, info), sets, tmp, 0,
                     ed["lightcraft_export"]["jpeg_quality"], strength)
                if info.get("angle") and not info.get("respect"):
                    straighten(tmp, info["angle"])
                keep_old(dest, master)
                keep_renamed(dest, master, key)
                master.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(tmp), str(master))
            im = Image.open(master)
            extra = {k: im.info[k] for k in ("exif", "icc_profile") if k in im.info}
            im = im.convert("RGB")
            made = [str(master.relative_to(dest))]
            for t, on in targets.items():
                rule = ex["targets"].get(t)
                if not on or not rule:
                    continue
                f = dest / localized(rule["folder"]) / day_label(sheet, raw, day) / name
                keep_old(dest, f)
                keep_renamed(dest, f, key)
                side = on.get("long_side") if isinstance(on, dict) else rule.get("long_side_px")
                q = on.get("quality") if isinstance(on, dict) else rule.get("quality", 92)
                save_jpeg(im, extra, f, side, int(q or 92), rule.get("max_mb"))
                made.append(str(f.relative_to(dest)))
            with _DATA:
                data = load(sheet, day)
                data.setdefault(key, {})["exported"] = dict(when=f"{datetime.now():%Y-%m-%d %H:%M}", files=made,
                                                            settings=sets, noise=strength)
                save(sheet, day, data)
            lines.append(dict(file=raw.name, iso=iso, ai_noise=strength, files=" | ".join(made),
                              **{k: v for k, v in sets.items()}))
            done += 1
        except (RuntimeError, subprocess.TimeoutExpired, OSError) as e:      # one stuck photo does not stop the day
            failed.append(f"{key}: {str(e)[:200]}")
    if progress:
        progress(len(keys), len(keys))
    if lines:
        report = work_dir(sheet, day) / "export.csv"
        cols = ["file", "iso", "ai_noise", "files", *CONTROLS, *WB]
        if report.exists():                   # keep the columns of a report written by an older version
            with open(report, newline="", encoding="utf-8") as f:
                cols = next(csv.reader(f), None) or cols
        new = not report.exists()
        with open(report, "a", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, cols, extrasaction="ignore")
            if new:
                wr.writeheader()
            wr.writerows(lines)
    return {"done": done, "failed": failed}
