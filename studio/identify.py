from __future__ import annotations
"""Step 4: suggests the species of each scene with BioCLIP.

The model first looks at every species of the country (local copy, species.py). Then the species on
the user's eBird checklists of that day weigh more (rules/identify.yaml): the checklists are a
reference, not a filter. A candidate of the model that is on the checklists, with at least
list_candidate_min on the model alone (30%), is chosen and named: the checklist confirms it. Per scene: average of its crops. The species is SUGGESTED; the user
confirms it. Without a checklist for the day, the file name says "species pending".
The same crops are also compared with reptiles, butterflies, mammals and amphibians (groups.py): a
scene that looks like another group gets that group and its species as suggestions, never a bird name.
Writes <destination>/_studio/<day>/ids.json.
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import yaml

from .i18n import _, language
from .paths import DATA, RULES, WORK
from .species import country_code, display, load

TEMPLATES = ["a photo of {sci}.",
             "a photo of Animalia Chordata Aves {order} {family} {sci} with common name {en}."]
# Exotic, domestic and escaped species (eBird codes): never candidates
EXCLUDE = {"emu1", "empgoo", "cangoo", "mutswa", "rudshe", "comshe", "recpoc", "helgui", "wiltur", "compea", "redjun",
           "emedov2", "diadov1", "rorpar", "pahros1", "budger", "peflov", "fislov1", "yeclov", "labcro1", "piecro1",
           "rewbul", "eursta", "eurrob1", "zebfin2", "eaywag1", "eurgol", "gragoo", "blkswa", "brnpel"}


def day_checklists(day: str) -> list:
    f = DATA / "ebird_checklists" / f"{day}.json"
    if not f.exists():
        return []
    try:
        return json.loads(f.read_text(encoding="utf-8"))["checklists"]
    except (ValueError, KeyError):
        return []


def confidence(p: float, rules: dict) -> str:
    return "likely" if p >= rules["likely"] else "possible" if p >= rules["possible"] else "no_id"


_MODEL = None


def model():
    global _MODEL
    if _MODEL is None:
        import open_clip
        import torch
        torch.set_num_threads(4)
        m, _unused, prep = open_clip.create_model_and_transforms("hf-hub:imageomics/bioclip")
        m.eval()
        _MODEL = m, prep, open_clip.get_tokenizer("hf-hub:imageomics/bioclip")
    return _MODEL


def text_vectors(cc: str, species: list) -> np.ndarray:
    """One vector per species (cached per country: they do not depend on the photos)."""
    import torch
    f = DATA / "species" / f"{cc}_bioclip.npz"
    codes = [e["code"] for e in species]
    if f.exists():
        z = np.load(f, allow_pickle=False)
        if list(z["codes"]) == codes:
            return z["v"]
    m, _prep, tok = model()
    with torch.no_grad():
        vts = []
        for t in TEMPLATES:
            texts = [t.format(**e) for e in species]
            v = torch.cat([m.encode_text(tok(texts[i:i + 128])) for i in range(0, len(texts), 128)])
            vts.append(v / v.norm(dim=-1, keepdim=True))
        vt = sum(vts)
        vt = (vt / vt.norm(dim=-1, keepdim=True)).numpy()
    f.parent.mkdir(parents=True, exist_ok=True)
    np.savez(f, codes=np.array(codes), v=vt)
    return vt


def make(sheet: dict, day: str, progress=None) -> dict:
    import torch
    from PIL import Image
    rules = yaml.safe_load(open(RULES / "identify.yaml", encoding="utf-8"))
    out = Path(sheet["destination"]) / WORK / day
    lines = [r for r in csv.DictReader(open(out / "triage.csv", encoding="utf-8")) if r["crop"]]
    lists = day_checklists(day)
    cc = country_code(sheet, [c.get("region", "") for c in lists])
    if not cc:
        raise ValueError(_("Studio does not know the country's code. Type the country as a two-letter code "
                           "(for example BR) in Organise."))
    lang = language()
    species = [e for e in load(cc, lang) if e["code"] not in EXCLUDE]
    on_list_sci = {e["sci"] for c in lists for e in c.get("species", [])}
    on_list = np.array([e["sci"] in on_list_sci for e in species])
    need_list = rules.get("name_needs_checklist", True)
    result = dict(day=day, country=cc, checklists=len(lists), checklist_species=len(on_list_sci),
                  photos={}, scenes={})
    if not lines:
        (out / "ids.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        return result

    vt = text_vectors(cc, species)
    m, prep, _tok = model()

    def square(im):
        w, h = im.size
        s = max(w, h)
        bg = Image.new("RGB", (s, s), tuple(int(c) for c in np.asarray(im).reshape(-1, 3).mean(0)))
        bg.paste(im, ((s - w) // 2, (s - h) // 2))
        return bg

    vecs = []
    with torch.no_grad():
        for i in range(0, len(lines), 16):
            if progress:
                progress(i, len(lines))
            x = torch.stack([prep(square(Image.open(out / r["crop"]).convert("RGB"))) for r in lines[i:i + 16]])
            v = m.encode_image(x)
            vecs.append(v / v.norm(dim=-1, keepdim=True))
    if progress:
        progress(len(lines), len(lines))
    img = torch.cat(vecs).numpy()
    np.savez(out / "vectors.npz", keys=np.array([Path(r["file"]).stem for r in lines]),
             v=img.astype(np.float16))                     # rate.py tells poses apart with them
    logits = 100.0 * img @ vt.T                              # (crops, species of the country)
    from . import groups as G
    try:
        other = G.score(img, logits, cc)                     # reptiles, butterflies…: share of each group
    except Exception:                                        # no lists for the country, or offline
        other = [dict(shares={}, logits={}) for _i in range(len(lines))]
    min_share = float(G.rules().get("suggest_min_share", 0.5))
    def softmax(z):
        e = np.exp(z - z.max(1, keepdims=True))
        return e / e.sum(1, keepdims=True)
    model_only = softmax(logits)                              # what the model says, before the checklists
    if lists:
        logits = logits + np.log(float(rules["checklist_weight"])) * on_list[None, :]
    prob = softmax(logits)
    cand_min = float(rules.get("list_candidate_min", 1.1))

    by_scene = defaultdict(list)
    for i, r in enumerate(lines):
        by_scene[r["scene"]].append(i)
    per_scene = {}            # a scene with different birds is split: 25, 25.2, 25.3…
    limit = float(rules.get("same_bird_similarity", 0))
    for sc, idx in by_scene.items():
        groups = []
        for i in idx:
            if groups:
                c = img[groups[-1]].mean(0)
                if float(img[i] @ (c / np.linalg.norm(c))) >= limit:
                    groups[-1].append(i)
                    continue
            groups.append([i])
        for n, g in enumerate(groups, 1):
            per_scene[sc if n == 1 else f"{sc}.{n}"] = g
    for sc, idx in per_scene.items():
        p = prob[idx].mean(0)
        top = list(np.argsort(-p)[:5])
        best = top[0]
        # The checklist confirms the model: among the model's own candidates, one on the checklists with
        # at least list_candidate_min is chosen (the most likely of them) and can be named.
        p0 = model_only[idx].mean(0)
        listed = [j for j in np.argsort(-p0)[:5] if lists and on_list[j] and float(p0[j]) >= cand_min]
        confirmed_by_list = bool(listed) and rules.get("promote_listed_candidate", False)
        if confirmed_by_list:
            best = listed[0]
            top = [best] + [j for j in top if j != best][:4]
        conf = confidence(max(float(p[best]), float(p0[best])), rules)
        namable = confirmed_by_list or (float(p[best]) >= float(rules.get("name_min_confidence", rules["possible"]))
                                        and (not need_list or (bool(lists) and bool(on_list[best]))))
        shares = {g: float(np.mean([other[i]["shares"].get(g, 0) for i in idx])) for g in other[idx[0]]["shares"]}
        group = max((g for g in shares if g != "bird"), key=shares.get, default="")
        extra = {}
        if group and shares[group] >= min_share:             # not a bird: suggest the group, never a bird name
            namable = False
            extra = dict(group=group, group_p=round(shares[group], 3),
                         group_top=G.suggest(cc, group, np.mean([other[i]["logits"][group] for i in idx], 0), lang))
        result["scenes"][sc] = dict(
            photos=[Path(lines[i]["file"]).stem for i in idx], confidence=conf, namable=namable,
            model_p=round(float(p0[best]), 3), confirmed_by_list=confirmed_by_list,
            top=[dict(code=species[j]["code"], sci=species[j]["sci"], en=species[j]["en"],
                      name=species[j].get("name", ""), p=round(float(p[j]), 3), on_list=bool(on_list[j]))
                 for j in top], **extra)
        for i in idx:
            result["photos"][Path(lines[i]["file"]).stem] = sc
    (out / "ids.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def run(sheet_path: str, day: str) -> int:
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    print(_("Loading BioCLIP…"), flush=True)
    try:
        r = make(sheet, day)
    except ValueError as e:
        print(e)
        return 1
    conf = [s["confidence"] for s in r["scenes"].values()]
    for sc, s in sorted(r["scenes"].items(), key=lambda x: float(x[0])):
        t = s["top"][0]
        print(f"  {sc:>4}  {s['photos'][0]:<14} {display(t, language()):<32} {t['p']:.2f}  "
              + (_("on your checklist") if t["on_list"] else ""))
    print(_("{n} scenes: likely {a}, possible {b}, no ID {c}. Output: {out}", n=len(conf),
            a=conf.count("likely"), b=conf.count("possible"), c=conf.count("no_id"),
            out=Path(sheet["destination"]) / WORK / day / "ids.json"))
    return 0
