"""Automatic stars for photos that are not of birds: works marked "travel" or "event".

No generative AI and nothing leaves the computer: a face detector (faces.py), the person detector
(detector.py) and arithmetic. Rules in rules/stars_people.yaml. triage.make() and rate.make() hand
the day over to this file when the work is not of birds.

triage(): for each photo of the day, from the JPEG preview stored in the RAW (or the JPEG itself),
turned upright:
 1. what the photo is of: "face" (one or more faces large enough to be the subject), else "person"
    (somebody with no face to measure), else "scene" (the whole frame);
 2. sharpness of that subject at the preview's own pixels (99th percentile of the Sobel gradient):
    the main faces, the person, or the sharpest of 4×4 tiles of the frame; and on the eyes, when
    they are far enough apart to be measured; there, also whether the eyes are closed (faces.py);
 3. light: share of the frame burnt to white and with no light, and the brightness of the main faces;
 4. whether a main face is cut by the edge of the frame;
 5. scenes (bursts): a pause, or a change of framing, starts a new scene.
rate(): a quality score per photo, measured against the day's own best; each scene rated as a whole
from 1 to 4; a photo with a main face with its eyes closed stays at 3 at most. The 5 stars are never
given here: they are the photographer's.
READ-ONLY on the photos. Writes to <destination>/_studio/<day>/ (triage.csv, ratings.json,
rating.csv). Writes no .xmp (rate.write_xmp does, as for birds).
"""
from __future__ import annotations
import base64
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import yaml

from .i18n import _
from .paths import RULES, WORK

LOOK = (16, 12)       # the tiny grey copy that tells whether two photos in a row are the same scene
EDGE = 0.005
DARK = 32.0           # below this brightness (0-255) a patch is not made any "sharper" by its darkness
COLUMNS = ["file", "datetime", "scene", "photos_in_scene", "place", "lens", "focal_mm", "bird", "conf",
           "n_birds", "box", "bird_size", "whole", "sharpness", "focus_peak", "crop", "auto_stars", "reason",
           "existing_xmp_rating", "kind", "faces", "people", "subject_box", "eyes", "closed", "face_light", "burnt",
           "black", "cut", "camera", "look"]


def rules() -> dict:
    return yaml.safe_load(open(RULES / "stars_people.yaml", encoding="utf-8"))


def sharp(g: np.ndarray, pct: float = 99) -> float:
    """Sharpness of a grey patch at its own pixels (never scaled, so a small face and a large one are
    measured alike), as a share of the brightness of the patch's light parts: a dark photo has
    weaker edges without being less sharp, and the RAW file brings its light back. (The light parts,
    not the mean: a bright edge on a black background must not count as extra sharp.)"""
    if min(g.shape[:2]) < 6:
        return 0.0
    step = max(1, min(g.shape[:2]) // 64)
    light = float(np.percentile(g[::step, ::step], 98))
    g = g.astype(np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    return float(np.percentile(np.hypot(gx, gy), pct)) * 100 / max(DARK, light)


def frame_peak(g: np.ndarray) -> float:
    """Sharpness of the sharpest of 4×4 tiles: in a landscape or a street something must be sharp."""
    h, w = g.shape
    return max(sharp(g[h * i // 4:h * (i + 1) // 4, w * j // 4:w * (j + 1) // 4]) for i in range(4) for j in range(4))


def cut(g: np.ndarray, box) -> np.ndarray:
    h, w = g.shape
    return g[max(0, round(box[1] * h)):min(h, round(box[3] * h)), max(0, round(box[0] * w)):min(w, round(box[2] * w))]


def main_faces(faces: list, W: int, H: int, r: dict) -> list:
    """The faces that are the subject: large enough, and close in size to the largest one."""
    size = lambda f: (f["box"][3] - f["box"][1]) * H
    big = sorted((f for f in faces if size(f) >= r["min_face_share"] * min(W, H)), key=size, reverse=True)
    return [f for f in big if size(f) >= r["main_face_ratio"] * size(big[0])][:int(r["max_faces"])]


def measure(img, r: dict, light: dict) -> dict:
    """The measures of one photo (PIL, RGB, upright, as large as the preview is)."""
    from . import faces as F
    from .detector import detect, main_bird
    W, H = img.size
    g = np.asarray(img.convert("L"))
    m = dict(kind="scene", faces=0, people="", subject_box="", sharpness="", eyes="", closed="", face_light="", cut="")
    found = F.detect(img)
    main = main_faces(found, W, H, r)
    if main:
        eyes, closed = [], []
        for f in main:
            (ax, ay), (bx, by) = f["eyes"]
            apart = float(np.hypot((ax - bx) * W, (ay - by) * H))
            if apart >= r["min_eye_distance_px"]:
                half = max(4.0, r["eye_patch"] * apart / 2)
                seen = [v for v in (sharp(cut(g, [x - half / W, y - half / H, x + half / W, y + half / H]), 95)
                                    for x, y in f["eyes"]) if v > 0]
                if seen:                   # an eye outside the frame is not measured
                    eyes.append(max(seen))
                    shut = F.eyes_closed(g, f)
                    if shut:               # both eyes together: see eyes_closed in the rules
                        closed.append(float(np.mean(shut)))
        boxes = [f["box"] for f in main if cut(g, f["box"]).size]
        if not boxes:
            main = []
    if main:
        m.update(kind="face", faces=len(main),
                 subject_box=";".join(",".join(f"{v:.3f}" for v in b) for b in boxes),
                 sharpness=round(float(np.mean([sharp(cut(g, b)) for b in boxes])), 1),
                 eyes=round(float(np.mean(eyes)), 1) if eyes else "",
                 closed=";".join(f"{v:.2f}" for v in closed),      # one value per main face measured
                 face_light=round(float(np.mean([cut(g, b).mean() for b in boxes])), 1),
                 cut="yes" if any(min(b[0], b[1]) <= EDGE or max(b[2], b[3]) >= 1 - EDGE for b in boxes) else "no")
    else:
        small = img.resize((1600, round(1600 * H / W))) if W > 1600 else img
        people = [p for p in detect(small, r["person_confidence"], "person")
                  if (p[3] - p[1]) * (p[4] - p[2]) >= r["min_person_share"]]
        m["people"] = len(people)
        if people:
            box = main_bird(people)[1:]
            m.update(kind="person", subject_box=",".join(f"{v:.3f}" for v in box), sharpness=round(sharp(cut(g, box)), 1))
    peak = frame_peak(g)
    if m["kind"] == "scene":
        m["sharpness"] = round(peak, 1)
    t = cv2.resize(g, (256, max(1, round(256 * H / W))), interpolation=cv2.INTER_AREA)
    look = cv2.resize(g, LOOK, interpolation=cv2.INTER_AREA)
    m.update(focus_peak=round(peak, 1), burnt=round(float((t >= light["burnt_level"]).mean()), 4),
             black=round(float((t <= light["black_level"]).mean()), 4),
             look=base64.b64encode(look.astype(np.uint8).tobytes()).decode("ascii"))
    return m


def alike(a: str, b: str) -> float:
    """How alike two photos look (1 = the same framing), from their tiny grey copies."""
    try:
        x, y = (np.frombuffer(base64.b64decode(s), dtype=np.uint8).astype(np.float32) for s in (a, b))
    except (ValueError, TypeError):
        return 0.0
    if x.size != y.size or not x.size:
        return 0.0
    x, y = x - x.mean(), y - y.mean()
    nx, ny = float(np.linalg.norm(x)), float(np.linalg.norm(y))
    if nx < 1 or ny < 1:                        # a flat frame (black, white) is alike only to another one
        return float(nx < 1 and ny < 1)
    return float(x @ y) / (nx * ny)


def open_upright(p: Path):
    """The photo as it is seen: a JPEG turned by its EXIF orientation (all eight), the preview stored in
    a RAW by the orientation the camera wrote (read by rawpy, which also knows CR3)."""
    import io
    import rawpy
    from PIL import Image, ImageOps
    if p.suffix.lower() in (".jpg", ".jpeg"):
        return ImageOps.exif_transpose(Image.open(p)).convert("RGB")
    with rawpy.imread(str(p)) as r:
        flip, t = r.sizes.flip, r.extract_thumb()
        if t.format != rawpy.ThumbFormat.JPEG:
            raise ValueError("preview is not JPEG")
        img = Image.open(io.BytesIO(t.data)).convert("RGB")
    turn = {3: Image.ROTATE_180, 5: Image.ROTATE_90, 6: Image.ROTATE_270}.get(flip)
    return img.transpose(turn) if turn is not None else img


def triage(sheet: dict, day: str, progress=None) -> list:
    """The measures of every photo of one day. Resumes where it stopped (progress_people.jsonl)."""
    from . import detector, faces
    from .library import day_files, exif, place_at, taken_at
    from .triage import xmp_rating
    R = rules()
    out = Path(sheet["destination"]) / WORK / day
    items = []
    for k, p in day_files(sheet, day).items():
        t = taken_at(sheet, p)
        x = exif(p)
        items.append(dict(path=p, name=k + p.suffix, t=t or datetime.fromisoformat(day + "T00:00:00"),
                          place=place_at(sheet, day, t), lens=x["lens"], focal=x["focal"], camera=x["model"]))
    items.sort(key=lambda x: (x["t"], x["name"]))
    if not items:
        raise ValueError(_("No photo in the folders of {day}.", day=day))
    out.mkdir(parents=True, exist_ok=True)
    # The three models first (each is downloaded once): with no internet the task stops here with a
    # clear message, instead of every photo being marked as unreadable.
    faces.ready()
    detector._load()

    # One photo at a time, each result kept: if the computer stops, run again and it resumes.
    progress_file = out / "progress_people.jsonl"
    done = {}
    if progress_file.exists():
        for line in progress_file.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(line)
                if d.get("kind") and "closed" in d:    # a photo that could not be read, or measured
                    # before the eyes were looked at, is measured again
                    done[d["file"]] = d
            except Exception:
                pass
    results = []
    with open(progress_file, "a", encoding="utf-8") as pf:
        for n, it in enumerate(items, 1):
            if progress:
                progress(n - 1, len(items))
            row = dict.fromkeys(COLUMNS, "")
            row.update(file=it["name"], datetime=it["t"].isoformat(timespec="milliseconds"), place=it["place"],
                       lens=it["lens"], focal_mm=it["focal"], camera=it["camera"],
                       existing_xmp_rating=xmp_rating(str(it["path"])))
            if it["name"] in done:
                row.update({k: v for k, v in done[it["name"]].items() if k in COLUMNS and k not in ("place", "existing_xmp_rating")})
                results.append(row)
                continue
            try:
                img = open_upright(it["path"])
                row.update(measure(img, R["subject"], R["light"]))
                del img
            except Exception as e:
                row.update(kind="", reason=f"error: {type(e).__name__} {e}")
            pf.write(json.dumps(row, ensure_ascii=False) + "\n")
            pf.flush()
            results.append(row)
    if progress:
        progress(len(items), len(items))

    gap, same = R["automatic"]["new_scene_after_seconds"], R["automatic"]["same_look"]
    scene, last = 0, None
    for row in results:
        t = datetime.fromisoformat(row["datetime"])
        if (last is None or (t - last[0]).total_seconds() > gap
                or not row["look"] or not last[1] or alike(row["look"], last[1]) < same):
            scene += 1
        row["scene"], last = scene, (t, row["look"])
    size = Counter(r["scene"] for r in results)
    for row in results:
        row["photos_in_scene"] = size[row["scene"]]
    with open(out / "triage.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(results)
    return results


def num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def ramp(x: float, pair) -> float:
    """0 up to the first value of the pair, 1 from the second on (the pair may go down)."""
    a, b = float(pair[0]), float(pair[1])
    return float(np.clip((x - a) / (b - a), 0.0, 1.0)) if a != b else float(x >= a)


def rate(sheet: dict, day: str) -> dict:
    """Stars 1 to 4 for every photo of the day, from triage.csv. Returns {stars: how many photos}."""
    from .rate import read_json
    R = rules()
    auto, q, light, burst, shut = R["automatic"], R["quality"], R["light"], R["burst"], R["eyes_closed"]
    out = Path(sheet["destination"]) / WORK / day
    with open(out / "triage.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows or "kind" not in rows[0]:
        return {}        # measured as a bird work (the subject was changed since): nothing to rate here
    discarded = {k for k, v in read_json(out / "review.json", {}).get("photos", {}).items() if v.get("rejected")}
    out_of_play = lambda r: Path(r["file"]).stem in discarded
    read = [r for r in rows if r.get("kind")]

    def reference(column, by_kind=True):
        """The day's 90th percentile of a measure among the photos of the same kind: of the same
        camera when it has enough of them (a phone and a camera are each judged by their own best)."""
        own, every, memo = defaultdict(list), defaultdict(list), {}
        kind = lambda r: r["kind"] if by_kind else ""
        for r in read:
            if num(r[column]) > 0:
                own[(r.get("camera", ""), kind(r))].append(num(r[column]))
                every[kind(r)].append(num(r[column]))

        def ref(r) -> float:
            k = (r.get("camera", ""), kind(r))
            if k not in memo:
                v = own[k] if len(own[k]) >= auto["own_reference_from"] else every[kind(r)]
                memo[k] = float(np.percentile(v, 90)) if v else 1.0
            return memo[k]
        return ref
    ref_kind, ref_eyes = reference("sharpness"), reference("eyes")
    ref_peak = reference("focus_peak", by_kind=False)      # measured the same way in every photo
    of_kind = Counter(r["kind"] for r in read)

    def ref(r) -> float:
        """The reference for the subject's sharpness. A kind with few photos that day has no best of
        its own (a lone blurred landscape among portraits would be its own best): it is then also
        held against the sharpest parts of all the day's photos."""
        if of_kind[r["kind"]] >= auto["kind_reference_from"]:
            return ref_kind(r)
        return max(ref_kind(r), float(auto["share_of_frame"][r["kind"]]) * ref_peak(r))

    stars = {}
    for r in rows:
        if not r.get("kind"):
            stars[r["file"]] = (0, "not_read")             # the photo could not be opened
            continue
        s = min(1.5, num(r["sharpness"]) / ref(r))
        r["soft"] = s < auto["subject_soft"]
        if r["eyes"] != "":
            s = (q["subject_sharpness"] * s + q["eyes"] * min(1.5, num(r["eyes"]) / ref_eyes(r))) \
                / (q["subject_sharpness"] + q["eyes"])
        loss = max(ramp(num(r["burnt"]), light["burnt_share"]), ramp(num(r["black"]), light["black_share"]))
        if r["face_light"] != "":
            loss = max(loss, ramp(num(r["face_light"]), light["face_dark"]), ramp(num(r["face_light"]), light["face_burnt"]))
        s *= 1 - q["light_loss_max"] * loss
        if r["cut"] == "yes":
            s *= 1 - q["cut_face_loss"]
        faces = [num(v) for v in (r.get("closed") or "").split(";") if v]
        if num(r["eyes"]) / ref_eyes(r) < shut["min_eye_sharpness"]:
            faces = []                     # soft eyes look closed to the model: not read
        blinks = sum(v >= shut["from"] for v in faces)
        r["blink"] = blinks > 0 and shut["max_stars"] < 4     # held at max_stars, after the open-eyed frames
        r["open_score"] = float(s)                            # what it would score with every eye open
        if blinks:
            s *= 1 - shut["loss"] * blinks / len(faces)
        r["score"] = round(float(s), 3)
        if max(num(r["burnt"]), num(r["black"])) >= auto["no_image"]:
            r["lost"] = "no_image"
        elif num(r["focus_peak"]) / ref_peak(r) < auto["nothing_sharp"]:
            r["lost"] = "nothing_sharp"
        else:
            r["lost"] = ""

    by_scene = defaultdict(list)
    for r in read:
        by_scene[r["scene"]].append(r)
    good = lambda r: (r["score"] >= burst["good_min_score"] and not r["soft"] and not r["lost"] and not out_of_play(r)
                      and not r["blink"])
    for rs in by_scene.values():
        rs.sort(key=lambda r: (out_of_play(r), bool(r["lost"]), r["soft"], r["blink"], -r["score"]))
        best, fours = rs[0]["score"] or 1.0, 0
        for i, r in enumerate(rs):
            if r["lost"]:
                s, why = 1, r["lost"]
            elif r["soft"]:
                s, why = 2, "subject_soft"
            elif r["blink"]:
                # usable or better if the eyes were open: held at max_stars and said so; else a softer repeat
                held = i == 0 or r["open_score"] >= burst["usable"] * best
                s, why = (min(3, int(shut["max_stars"])), "eyes_closed") if held else (2, "softer_than_burst")
            elif i == 0:
                alone = len(rs) == 1
                s, why = (4, "good_photo" if alone else "best_in_burst") if good(r) \
                    else (3, "usable" if alone else "best_of_poor_scene")
            elif good(r) and r["score"] >= burst["close_to_best"] * best and fours < auto["max_4_stars_per_scene"]:
                s, why = 4, "close_to_best"
            elif r["score"] >= burst["usable"] * best:
                s, why = 3, "usable"
            else:
                s, why = 2, "softer_than_burst"
            fours += s == 4
            stars[r["file"]] = (s, why)

    lines = [dict(file=r["file"], scene=r["scene"], stars=stars[r["file"]][0], reason=stars[r["file"]][1],
                  score=r.get("score", ""), record="", existing_xmp_rating=r.get("existing_xmp_rating", "")) for r in rows]
    with open(out / "rating.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, list(lines[0].keys()))
        wr.writeheader()
        wr.writerows(lines)
    data = {l["file"]: {"stars": l["stars"], "reason": l["reason"], "score": l["score"]} for l in lines}
    (out / "ratings.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return dict(Counter(l["stars"] for l in lines))
