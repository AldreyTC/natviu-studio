"""Step 5: batch stars on top of the triage, and writing them to the .xmp.

make(): every photo with a bird gets a quality score (rules/stars.yaml: sharpest spot, sharpness,
bird size, whole bird). Each scene is rated as a whole: every photo 1 to 4, then some become 5. A
scene with only poor photos keeps its real stars, and its best photo is marked "only record" (it is
developed so the species is registered; it may be a lifer) unless the species has a 5★ elsewhere that
day; a scene with good photos gets one 5★ per pose, up to 5 (poses told apart by the BioCLIP vectors
of the crops); then each species keeps only its best few 5★ of the day (per_species_day_max).
No bird: 1★ alone, 2★ in a burst.
Works that are not of birds (travel, event) are rated by people.py, with rules/stars_people.yaml.
Writes ratings.json and rating.csv in <destination>/_studio/<day>/. Touches no RAW and no .xmp.

write_xmp(): stars (the user's, else the automatic ones), reject mark and species to the .xmp, ONLY
for RAW files with no .xmp or with one written by Studio. The user's .xmp is never changed.
"""
from __future__ import annotations
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import yaml

from .i18n import _, language
from .inventory import xmp_info
from .paths import RULES, WORK

XMP = """<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Natviu Studio">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmp:Rating="{stars}"{label}
    xmp:CreatorTool="Natviu Studio">
   <dc:subject>
    <rdf:Bag>
{items}
    </rdf:Bag>
   </dc:subject>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""


def read_json(f: Path, empty):
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else empty
    except ValueError:
        return empty


def num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def make(sheet: dict, day: str) -> dict:
    from .export import with_species
    if not with_species(sheet):            # travel and event photos: other measures, other rules
        from .people import rate
        return rate(sheet, day)
    rules = yaml.safe_load(open(RULES / "stars.yaml", encoding="utf-8"))
    w, burst, auto = rules["quality_weights"], rules["burst"], rules["automatic"]
    out = Path(sheet["destination"]) / WORK / day
    rows = list(csv.DictReader(open(out / "triage.csv", encoding="utf-8")))
    if rows and "kind" in rows[0]:
        return {}        # measured as a travel or event work (the subject was changed since): no bird measures
    ids = read_json(out / "ids.json", {"photos": {}, "scenes": {}})
    from .species import fold, translate
    cc = ids.get("country", "")
    confirmed = {k: translate(v, cc, "en") for k, v in read_json(out / "species.json", {}).items()}

    birds = [r for r in rows if r["bird"] == "yes"]
    # photos the user discarded never take the 4★/5★ of their scene or species
    discarded = {k for k, v in read_json(out / "review.json", {}).get("photos", {}).items() if v.get("rejected")}
    out_of_play = lambda r: Path(r["file"]).stem in discarded

    def p90(k, f=lambda v: v):
        v = [f(num(r[k])) for r in birds if num(r[k]) > 0]
        return float(np.percentile(v, 90)) if v else 1.0
    ref = dict(focus_peak=p90("focus_peak"), sharpness=p90("sharpness"), bird_size=p90("bird_size", np.sqrt))
    for r in birds:
        q = (w["focus_peak"] * min(1.5, num(r["focus_peak"]) / ref["focus_peak"])
             + w["sharpness"] * min(1.5, num(r["sharpness"]) / ref["sharpness"])
             + w["bird_size"] * min(1.5, np.sqrt(num(r["bird_size"])) / ref["bird_size"])
             + w["whole_bird"] * (1.0 if r["whole"] == "yes" else 0.0))
        r["score"] = round(float(q), 3)

    stars = {}
    for r in rows:
        if r["bird"] == "no":
            stars[r["file"]] = (int(r["auto_stars"]), r["reason"])
        elif r["bird"] != "yes":
            stars[r["file"]] = (0, "not_read")         # the photo could not be opened
    by_scene = defaultdict(list)          # the same bird: the scene, or its part with that bird (identify)
    scene_of = lambda r: str(ids["photos"].get(Path(r["file"]).stem, r["scene"]))
    names = defaultdict(set)              # a scene the user split into two species is two scenes
    for r in birds:
        if confirmed.get(Path(r["file"]).stem):
            names[scene_of(r)].add(confirmed[Path(r["file"]).stem])
    for r in birds:
        sc = scene_of(r)
        by_scene[(sc, confirmed.get(Path(r["file"]).stem, "") if len(names[sc]) > 1 else "")].append(r)
    sr = rules["scene_rating"]
    good_min = float(sr["good_min_score"])
    good = lambda r: r["score"] >= good_min and r["reason"] != "below_min_sharpness" and not out_of_play(r)
    vectors = pose_vectors(out)
    records = {}                          # photo → species: the only record of a scene with no good photo
    for (sc, split_name), rs in by_scene.items():
        # 1. every photo of the scene gets 1 to 4
        rs.sort(key=lambda r: (out_of_play(r), -r["score"]))
        best, fours = rs[0]["score"] or 1.0, 0
        for i, r in enumerate(rs):
            if i == 0:
                s, why = (burst["best"], "best_in_burst") if good(r) else (3, "best_of_poor_scene")
            elif r["reason"] == "below_min_sharpness":
                s, why = 2, "below_min_sharpness"
            elif good(r) and r["score"] >= burst["close_to_best"] * best and fours < auto["max_4_stars_per_scene"]:
                s, why = 4, "close_to_best"
            elif r["score"] >= burst["usable"] * best:
                s, why = 3, "usable"
            else:
                s, why = 2, "softer_than_burst"
            fours += s == 4
            stars[r["file"]] = (s, why)
        # 2. then some become 5: one in a poor scene; in a good scene one per pose, up to the maximum
        live = [r for r in rs if not out_of_play(r)]
        if not live:
            continue                       # every photo discarded: the scene is ignored
        fine = [r for r in live if good(r)]
        if not fine:
            # keeps its real stars; marked "only record" so it is developed and the species registered
            info = ids.get("scenes", {}).get(sc) or {}
            name = split_name or confirmed.get(Path(live[0]["file"]).stem) or (
                translate(info["top"][0]["sci"], cc, "en") if info.get("namable") and info.get("top") else "")
            records[live[0]["file"]] = name
            continue
        picked = []
        for r in fine:
            if len(picked) >= int(sr["promote_to_5"]["good_scene_max"]):
                break
            v = vectors.get(Path(r["file"]).stem)
            if picked and (v is None or any(vectors.get(Path(p["file"]).stem) is None
                                            or float(v @ vectors[Path(p["file"]).stem]) >= float(sr["same_pose_similarity"])
                                            for p in picked)):
                continue                   # the same pose as a photo already chosen (or no way to tell)
            picked.append(r)
        for n, r in enumerate(picked):
            stars[r["file"]] = (5, "best_of_scene" if n == 0 else "another_pose")

    # 3. per species and day, only the best 5★ stay (the photographer keeps one or two of a species
    # seen in many scenes); the others go back to 4★. A scene with no species name counts on its own.
    species_of = {}
    for (sc, split_name), rs in by_scene.items():
        info = ids.get("scenes", {}).get(sc) or {}
        top = translate(info["top"][0]["sci"], cc, "en") if info.get("namable") and info.get("top") else ""
        for r in rs:
            name = split_name or confirmed.get(Path(r["file"]).stem) or top or f"scene {sc}"
            species_of[r["file"]] = fold(name)      # "Curica" and "curica" typed by hand are one species
    per_species = int(sr["promote_to_5"].get("per_species_day_max", 0) or 0)
    if per_species:
        fives = defaultdict(list)
        for r in birds:
            if stars[r["file"]][0] == 5:
                fives[species_of[r["file"]]].append(r)
        for rs in fives.values():
            for r in sorted(rs, key=lambda r: -r["score"])[per_species:]:
                stars[r["file"]] = (4, "species_has_better_5")
    # a species with a 5★ elsewhere on the day needs no record
    has_five = {species_of[r["file"]] for r in birds if stars[r["file"]][0] == 5}
    records = {f for f, name in records.items() if not name or fold(name) not in has_five}

    lines = []
    for r in rows:
        s, why = stars[r["file"]]
        lines.append(dict(file=r["file"], scene=r["scene"], stars=s, reason=why, score=r.get("score", ""),
                          record="yes" if r["file"] in records else "",
                          existing_xmp_rating=r.get("existing_xmp_rating", "")))
    with open(out / "rating.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, list(lines[0].keys()))
        wr.writeheader()
        wr.writerows(lines)
    data = {l["file"]: dict({"stars": l["stars"], "reason": l["reason"], "score": l["score"]},
                            **({"record": True} if l["record"] else {})) for l in lines}
    (out / "ratings.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return dict(Counter(l["stars"] for l in lines))


def pose_vectors(out: Path) -> dict:
    """BioCLIP vector of each crop (saved by identify.py): {photo key: unit vector}. Two photos of one
    scene whose vectors are very close show the bird in the same pose."""
    f = out / "vectors.npz"
    if not f.exists():
        return {}
    try:
        z = np.load(f, allow_pickle=False)
        return {str(k): v.astype(np.float32) for k, v in zip(z["keys"], z["v"])}
    except (OSError, ValueError, KeyError):
        return {}


def species_for(key: str, ids: dict, confirmed: dict, lang: str) -> tuple:
    """(name, confirmed?) for one photo: the user's choice, else a suggestion fit for the name, else ''."""
    from .species import translate
    cc = ids.get("country", "")
    if confirmed.get(key):
        return translate(confirmed[key], cc, lang), True
    sc = ids.get("scenes", {}).get(str(ids.get("photos", {}).get(key, "")))
    if sc and sc.get("namable"):
        return translate(sc["top"][0]["sci"], cc, lang), False
    return "", False


def write_xmp(sheet: dict, day: str, progress=None) -> dict:
    """Stars, species and the marks into the .xmp, never touching one made by the user. "Develop" is a
    green label (xmp:Label, as Lightroom and Bridge show it); "Only record" is a keyword."""
    from .develop import marks as day_marks
    from .export import localized
    from .library import day_files
    names = yaml.safe_load(open(RULES / "names.yaml", encoding="utf-8"))
    pending = localized(names["species"]["unconfirmed"])
    from .export import with_species
    birds = with_species(sheet)            # travel and event photos carry no species
    out = Path(sheet["destination"]) / WORK / day
    auto = read_json(out / "ratings.json", {})
    review = read_json(out / "review.json", {"photos": {}}).get("photos", {})
    ids = read_json(out / "ids.json", {})
    confirmed = read_json(out / "species.json", {})
    lang = language()
    files = [(k, p) for k, p in day_files(sheet, day).items() if p.suffix.lower() not in (".jpg", ".jpeg")]
    marks = day_marks(sheet, day)
    counts = Counter()
    for n, (k, raw) in enumerate(files, 1):
        if progress:
            progress(n - 1, len(files))
        rv = review.get(k, {})
        stars = -1 if rv.get("rejected") else rv.get("stars", auto.get(k + raw.suffix, {}).get("stars"))
        if stars is None:
            counts["not_rated"] += 1
            continue
        sp, sure = species_for(k, ids, confirmed, lang)
        items = ["Natviu Studio", _("Expedition {name}", name=sheet["expedition"])]
        if sp:
            items.append(sp if sure else _("Suggested species (not confirmed): {sp}", sp=sp))
        elif birds:
            items.append(pending)
        m = marks.get(k, {})
        if m.get("record"):
            items.append(_("Only record"))
        label = ' xmp:Label="Green"' if m.get("develop") else ""
        has, owner = xmp_info(raw)
        xmp = next((raw.with_suffix(e) for e in (".xmp", ".XMP") if raw.with_suffix(e).exists()), raw.with_suffix(".xmp"))
        bag = "\n".join(f"     <rdf:li>{escape(i)}</rdf:li>" for i in items)
        if has == "no":
            xmp.write_text(XMP.format(stars=stars, label=label, items=bag), encoding="utf-8")
            counts["new"] += 1
            continue
        text = xmp.read_text(encoding="utf-8", errors="replace")
        if owner != "studio" or "Adobe XMP Core" in text:
            counts["user_untouched"] += 1        # the user's .xmp (or opened in Adobe): never changed
            continue
        new = re.sub(r'\s*xmp:Label="[^"]*"', "", text, count=1)
        new = re.sub(r'xmp:Rating="-?\d"', f'xmp:Rating="{stars}"{label}', new, count=1)
        new = re.sub(r"(<dc:subject>\s*<rdf:Bag>).*?(</rdf:Bag>)", lambda m: f"{m.group(1)}\n{bag}\n    {m.group(2)}",
                     new, count=1, flags=re.S)
        if new != text:
            xmp.write_text(new, encoding="utf-8")
            counts["updated"] += 1
        else:
            counts["same"] += 1
    if progress:
        progress(len(files), len(files))
    return dict(counts)


def run(sheet_path: str, day: str, write: bool) -> int:
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    print(_("Stars:"), dict(sorted(make(sheet, day).items())))
    if write:
        c = write_xmp(sheet, day)
        print(_("New .xmp: {a}. Studio .xmp updated: {b}. Your .xmp left untouched: {c}.",
                a=c.get("new", 0), b=c.get("updated", 0), c=c.get("user_untouched", 0)))
    else:
        print(_("(simulation: no .xmp written)"))
    return 0
