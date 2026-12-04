from __future__ import annotations
"""Step 4: suggests the species with BioCLIP, only among the species on the user's eBird checklists.

The region's species list comes from the file named in `species_list` in the expedition sheet:
JSON [{"code", "sci", "en", "name", "order", "family", "states"}] ("name" = local name, optional;
"states" optional). The day's checklists come from `ebird-import`. With no checklist covering the
photo, the suggestion is only a guess among the state's species.
Per scene: average of the crops' probabilities. Confidence: ≥0.5 likely; 0.3–0.5 possible;
< 0.3 no ID. The species is SUGGESTED, never asserted (the user confirms it in review).
Writes ids_photos.csv and ids_scenes.csv to <destination>/_studio/<day>/.
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import yaml

from .i18n import _, language
from .organize import clean
from .paths import DATA, WORK

TEMPLATES = ["a photo of {sci}.",
             "a photo of Animalia Chordata Aves {order} {family} {sci} with common name {en}."]
# Exotic, domestic and escaped species (eBird codes): never candidates
EXCLUDE = {"emu1", "empgoo", "cangoo", "mutswa", "rudshe", "comshe", "recpoc", "helgui", "wiltur", "compea", "redjun",
           "emedov2", "diadov1", "rorpar", "pahros1", "budger", "peflov", "fislov1", "yeclov", "labcro1", "piecro1",
           "rewbul", "eursta", "eurrob1", "zebfin2", "eaywag1", "eurgol", "gragoo", "blkswa", "brnpel"}


def label(p):
    return "likely" if p >= 0.5 else "possible" if p >= 0.3 else "no_id"


def run(sheet_path: str, day: str) -> int:
    import open_clip
    import torch
    from PIL import Image
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    state_code = sheet.get("state_code", "")
    out = Path(sheet["destination"]) / WORK / day
    lines = [r for r in csv.DictReader(open(out / "triage.csv", encoding="utf-8")) if r["crop"]]
    if not lines:
        print(_("No crops."))
        return 1
    # itinerary place -> eBird hotspot
    hotspot = {clean(s["place"]): s["hotspot"] for d in sheet["itinerary"] for s in d["segments"] if s.get("hotspot")}

    species = [e for e in json.loads(Path(sheet["species_list"]).expanduser().read_text(encoding="utf-8"))
               if e["code"] not in EXCLUDE and (not e.get("states") or state_code in e["states"])]
    print(_("{n} species in the state; {c} crops. Loading BioCLIP…", n=len(species), c=len(lines)), flush=True)
    torch.set_num_threads(4)
    model, _unused, prep = open_clip.create_model_and_transforms("hf-hub:imageomics/bioclip")
    tok = open_clip.get_tokenizer("hf-hub:imageomics/bioclip")
    model.eval()
    with torch.no_grad():
        vts = []
        for t in TEMPLATES:
            texts = [t.format(**e) for e in species]
            v = torch.cat([model.encode_text(tok(texts[i:i + 128])) for i in range(0, len(texts), 128)])
            vts.append(v / v.norm(dim=-1, keepdim=True))
        vt = sum(vts)
        vt = (vt / vt.norm(dim=-1, keepdim=True)).numpy()

    def square(im):
        w, h = im.size
        s = max(w, h)
        bg = Image.new("RGB", (s, s), tuple(int(c) for c in np.asarray(im).reshape(-1, 3).mean(0)))
        bg.paste(im, ((s - w) // 2, (s - h) // 2))
        return bg

    vecs = []
    with torch.no_grad():
        for i in range(0, len(lines), 16):
            x = torch.stack([prep(square(Image.open(out / r["crop"]).convert("RGB"))) for r in lines[i:i + 16]])
            v = model.encode_image(x)
            vecs.append(v / v.norm(dim=-1, keepdim=True))
    logits = 100.0 * torch.cat(vecs).numpy() @ vt.T          # (crops, state species)

    def softmax(l, mask=None):
        if mask is not None:
            l = np.where(mask[None, :], l, -1e9)
        e = np.exp(l - l.max(1, keepdims=True))
        return e / e.sum(1, keepdims=True)

    # The day's eBird checklists (<data>/ebird_checklists/<day>.json), if any
    day_file = DATA / "ebird_checklists" / f"{day}.json"
    day_lists = []   # [(locId, {scientific names}, {codes}, time, duration)]
    if day_file.exists():
        for c in json.loads(day_file.read_text(encoding="utf-8"))["checklists"]:
            sci = {e["sci"] for e in c.get("species", [])}
            codes = set(c["codes"].split(",")) if c.get("codes") else set()
            day_lists.append((c["locId"], sci, codes, c.get("time", ""), c.get("duration_min", "")))
        print("  " + _("eBird checklists for the day: {n} checklist(s), {s} species", n=len(day_lists),
                       s=len(set().union(*[x[1] for x in day_lists] or [set()]))))

    def minutes(h):
        a, b = h.split(":")[:2]
        return int(a) * 60 + int(b)

    def checklist_mask(loc, hhmm=""):
        """The checklist is the reference. First the checklists covering the time (±20 min);
        otherwise those at the same place; otherwise none."""
        covering = []
        if hhmm:
            m = minutes(hhmm)
            covering = [x for x in day_lists if x[3] and minutes(x[3]) - 20 <= m <= minutes(x[3]) + int(float(x[4] or 0)) + 20]
        ls = covering or [x for x in day_lists if x[0] == loc]
        if not ls:
            return None
        sci = set().union(*[x[1] for x in ls])
        codes = set().union(*[x[2] for x in ls])
        return np.array([(e["sci"] in sci) or (e["code"] in codes) for e in species])
    state_p = softmax(logits)
    local = language() != "en"

    def name(j):
        e = species[j]
        n = ((e.get("name") or e.get("pt")) if local else "") or e["en"]
        return f"{n[:1].upper()}{n[1:]} ({e['sci']})"

    per_scene = defaultdict(list)
    for i, r in enumerate(lines):
        per_scene[r["scene"]].append(i)
    scenes_out, photo_source = [], {}
    for sc, idx in per_scene.items():
        place = lines[idx[0]]["place"]
        loc = hotspot.get(place)
        source, p = "state", state_p[idx].mean(0)
        hhmm = lines[idx[0]]["datetime"][11:16]
        m = checklist_mask(loc, hhmm) if day_lists else None
        if m is not None and m.sum() >= 1:
            mass = float(p[m].sum())          # informative only: how much the model puts on the checklist unrestricted
            source, p = f"checklist {loc} (state weight {mass:.2f})", softmax(logits[idx], m).mean(0)
        top = np.argsort(-p)[:5]
        scenes_out.append([sc, lines[idx[0]]["file"], lines[idx[-1]]["file"], lines[idx[0]]["datetime"][11:19],
                           len(idx), place, source, label(p[top[0]])]
                          + [x for j in top for x in (name(j), f"{p[j]:.2f}")])
        for i in idx:
            photo_source[i] = (source, checklist_mask(loc, lines[i]["datetime"][11:16]) if source.startswith("checklist") else None)

    head5 = [x for k in range(1, 6) for x in (f"sp{k}", f"p{k}")]
    with open(out / "ids_scenes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["scene", "first", "last", "time", "n_crops", "place", "source", "confidence"] + head5)
        w.writerows(sorted(scenes_out, key=lambda x: int(x[0])))
    with open(out / "ids_photos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file", "scene", "source", "confidence"] + head5)
        for i, r in enumerate(lines):
            source, m = photo_source[i]
            p = softmax(logits[i:i + 1], m)[0]
            top = np.argsort(-p)[:5]
            w.writerow([r["file"], r["scene"], source, label(p[top[0]])] + [x for j in top for x in (name(j), f"{p[j]:.2f}")])
    conf = [x[7] for x in scenes_out]
    print(_("{n} scenes: likely {a}, possible {b}, no ID {c}. Output: {out}", n=len(scenes_out),
            a=conf.count("likely"), b=conf.count("possible"), c=conf.count("no_id"), out=out))
    return 0
