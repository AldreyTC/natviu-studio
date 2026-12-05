from __future__ import annotations
"""Step 5: batch stars on top of the triage, and writing them to the .xmp.

make(): every photo with a bird gets a quality score (rules/stars.yaml: sharpest spot, sharpness,
bird size, whole bird). In each scene the best gets 4★, the ones close to it 4★ or 3★, the rest 2★.
The best photo of each species at each place of the day gets 5★. No bird: 1★ alone, 2★ in a burst.
Writes ratings.json and rating.csv in <destination>/_studio/<day>/. Touches no RAW and no .xmp.

write_xmp(): stars (the user's, else the automatic ones), reject mark and species to the .xmp, ONLY
for RAW files with no .xmp or with one written by Studio. The user's .xmp is never changed.
"""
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
    xmp:Rating="{stars}"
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
    rules = yaml.safe_load(open(RULES / "stars.yaml", encoding="utf-8"))
    w, burst, auto = rules["quality_weights"], rules["burst"], rules["automatic"]
    out = Path(sheet["destination"]) / WORK / day
    rows = list(csv.DictReader(open(out / "triage.csv", encoding="utf-8")))
    ids = read_json(out / "ids.json", {"photos": {}, "scenes": {}})
    from .species import translate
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
    for r in birds:
        by_scene[str(ids["photos"].get(Path(r["file"]).stem, r["scene"]))].append(r)
    for rs in by_scene.values():
        rs.sort(key=lambda r: (out_of_play(r), -r["score"]))
        best, fours = rs[0]["score"] or 1.0, 0
        for i, r in enumerate(rs):
            if i == 0:
                s, why = burst["best"], "best_in_burst"
            elif r["reason"] == "below_min_sharpness":
                s, why = 2, "below_min_sharpness"
            elif r["score"] >= burst["close_to_best"] * best and fours < auto["max_4_stars_per_scene"]:
                s, why = 4, "close_to_best"
            elif r["score"] >= burst["usable"] * best:
                s, why = 3, "usable"
            else:
                s, why = 2, "softer_than_burst"
            fours += s == 4
            stars[r["file"]] = (s, why)

    # 5★: the best of each species at each place (confirmed species, else the suggestion, else the scene)
    groups = defaultdict(list)
    for r in birds:
        k = Path(r["file"]).stem
        sc = ids["scenes"].get(str(ids["photos"].get(k, "")), {})
        sp = confirmed.get(k) or (translate(sc["top"][0]["sci"], cc, "en") if sc and sc["confidence"] != "no_id"
                                  else f"scene{ids['photos'].get(k, r['scene'])}")
        groups[(sp, r["place"])].append(r)
    for rs in groups.values():
        best = max(rs, key=lambda r: (not out_of_play(r), r["score"]))
        stars[best["file"]] = (rules["best_of_species_and_place"], "best_of_species_here")

    lines = []
    for r in rows:
        s, why = stars[r["file"]]
        lines.append(dict(file=r["file"], scene=r["scene"], stars=s, reason=why, score=r.get("score", ""),
                          existing_xmp_rating=r.get("existing_xmp_rating", "")))
    with open(out / "rating.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, list(lines[0].keys()))
        wr.writeheader()
        wr.writerows(lines)
    data = {l["file"]: {"stars": l["stars"], "reason": l["reason"], "score": l["score"]} for l in lines}
    (out / "ratings.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return dict(Counter(l["stars"] for l in lines))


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
    """Stars and species into the .xmp, never touching one made by the user."""
    from .export import localized
    from .library import day_files
    names = yaml.safe_load(open(RULES / "names.yaml", encoding="utf-8"))
    pending = localized(names["species"]["unconfirmed"])
    out = Path(sheet["destination"]) / WORK / day
    auto = read_json(out / "ratings.json", {})
    review = read_json(out / "review.json", {"photos": {}}).get("photos", {})
    ids = read_json(out / "ids.json", {})
    confirmed = read_json(out / "species.json", {})
    lang = language()
    files = [(k, p) for k, p in day_files(sheet, day).items() if p.suffix.lower() not in (".jpg", ".jpeg")]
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
        else:
            items.append(pending)
        has, owner = xmp_info(raw)
        xmp = next((raw.with_suffix(e) for e in (".xmp", ".XMP") if raw.with_suffix(e).exists()), raw.with_suffix(".xmp"))
        bag = "\n".join(f"     <rdf:li>{escape(i)}</rdf:li>" for i in items)
        if has == "no":
            xmp.write_text(XMP.format(stars=stars, items=bag), encoding="utf-8")
            counts["new"] += 1
            continue
        text = xmp.read_text(encoding="utf-8", errors="replace")
        if owner != "studio" or "Adobe XMP Core" in text:
            counts["user_untouched"] += 1        # the user's .xmp (or opened in Adobe): never changed
            continue
        new = re.sub(r'xmp:Rating="-?\d"', f'xmp:Rating="{stars}"', text, count=1)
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
