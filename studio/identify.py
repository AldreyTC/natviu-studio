"""Step 4: suggests the species of each scene with BioCLIP.

The model first looks at every species of the country (local copy, species.py). Then the species on
the user's eBird checklists of that day weigh more (rules/identify.yaml): the checklists are a
reference, not a filter. A candidate of the model that is on the checklists, with at least
list_candidate_min on the model alone (30%), is chosen and named: the checklist confirms it.
The checklist that covers the time of the photos goes further: when the model's first choice is not
on it but a similar species is (same genus or same popular name), the one on the list is
suggested, however unlikely the model finds it. What the model said is kept and shown beside it, and
the species taken from the list waits for the user: it is not written in any file name by itself.
Per scene: average of its crops. The species is SUGGESTED; the user confirms it. Without a checklist
for the day, the file name says "species pending".
The same crops are also compared with reptiles, butterflies, mammals and amphibians (groups.py): a
scene that looks like another group gets that group and its species as suggestions, never a bird name.
Writes <destination>/_studio/<day>/ids.json.
"""
from __future__ import annotations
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


def day_region(sheet: dict, day: str) -> str:
    """The state where the photos of a day were taken (an eBird code such as BR-SP), said by the user on
    the Identify screen for a day with no eBird checklist. Kept in <destination>/_studio/<day>/where.json."""
    from .species import REGION_CODE
    try:
        r = str(json.loads((Path(sheet["destination"]) / WORK / day / "where.json").read_text(encoding="utf-8")).get("region") or "")
    except (OSError, ValueError, AttributeError):
        r = ""
    return r if REGION_CODE.fullmatch(r) else ""


def set_day_region(sheet: dict, day: str, region: str) -> None:
    from .species import REGION_CODE
    region = str(region or "").strip().upper()
    if region and not REGION_CODE.fullmatch(region):
        raise ValueError(region)
    out = Path(sheet["destination"]) / WORK / day
    out.mkdir(parents=True, exist_ok=True)
    (out / "where.json").write_text(json.dumps({"region": region}), encoding="utf-8")


def region_weights(species: list, codes: set, weight: float) -> np.ndarray:
    """What to add to the model's scores (log scale) for the species recorded in the state: log(weight)
    for them, 0 for the others. All zeros when the state's list is not known."""
    known = np.array([e["code"] in codes for e in species]) if codes else np.zeros(len(species), bool)
    if not known.any() or weight <= 1:
        return np.zeros(len(species))
    return np.log(float(weight)) * known


def confidence(p: float, rules: dict) -> str:
    return "likely" if p >= rules["likely"] else "possible" if p >= rules["possible"] else "no_id"


def covering(lists: list, times: list, margin: int) -> list:
    """The checklists whose time (start to start + duration, with the margin) holds one of the times
    (minutes since midnight)."""
    out = []
    for c in lists:
        try:
            h, m = str(c["time"])[:5].split(":")
            start = int(h) * 60 + int(m)
            end = start + int(float(c.get("duration_min") or 0))
        except (KeyError, ValueError):
            continue                            # a checklist with no time covers nothing
        if any(start - margin <= t <= end + margin for t in times):
            out.append(c)
    return out


def popular_group(e: dict, lang: str, rules: dict) -> set:
    """The popular names a species shares with its look-alikes: the last word in English ("Elegant
    Woodcreeper" → woodcreeper), the first in Portuguese ("arapaçu-elegante" → arapaçu)."""
    out = set()
    en = str(e.get("en") or "").lower().split()
    if len(en) > 1:
        out.add("en:" + en[-1])
    if lang == "pt":
        parts = str(e.get("name") or "").lower().split("/")[0].replace(" ", "-").split("-")
        n = 1
        if parts[0] in rules.get("compound_group_names", []):
            n = 3 if parts[1:2] == ["de"] else 2          # "bico-de-lacre", not every "bico-de-…"
        if parts[0]:
            out.add("pt:" + "-".join(parts[:n]))
    return out


def similar_on_list(first: int, p0, species: list, listed: list, lang: str, rules: dict) -> tuple:
    """(how, [species]) on the checklist that look like the model's first choice, the most likely for
    the model first. how: same (the choice itself is there), genus, name; ("", []) if none."""
    if first in listed:
        return "same", [first]
    a = species[first]
    genus, group = a["sci"].split(" ")[0], popular_group(a, lang, rules)
    tests = (("genus", lambda b: b["sci"].split(" ")[0] == genus),
             ("name", lambda b: bool(group & popular_group(b, lang, rules))))
    for how, alike in tests:                    # the closest kind of likeness wins
        found = [j for j in listed if alike(species[j])]
        if found:
            return how, sorted(found, key=lambda j: -float(p0[j]))
    return "", []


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
    # No checklist for the day: the state the user gave stands in for it, more weakly (rules: region_weight)
    region = "" if lists else day_region(sheet, day)
    cc = country_code(sheet, [c.get("region", "") for c in lists] + [region])
    if not cc:
        raise ValueError(_("Say in which country the photos were taken: the species list depends on it."))
    lang = language()
    species = [e for e in load(cc, lang) if e["code"] not in EXCLUDE]
    in_region = np.zeros(len(species))
    if region and region[:2] == cc:
        from .species import region_codes
        in_region = region_weights(species, region_codes(region), float(rules.get("region_weight", 1)))
    on_list_sci = {e["sci"] for c in lists for e in c.get("species", [])}
    on_list = np.array([e["sci"] in on_list_sci for e in species])
    need_list = rules.get("name_needs_checklist", True)
    result = dict(day=day, country=cc, checklists=len(lists), checklist_species=len(on_list_sci),
                  region=region if in_region.any() else "", region_species=int((in_region > 0).sum()),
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
    elif in_region.any():
        logits = logits + in_region[None, :]
    prob = softmax(logits)
    cand_min = float(rules.get("list_candidate_min", 1.1))
    use_similar = rules.get("suggest_similar_on_list", False)
    margin = int(rules.get("list_margin_minutes", 20))
    by_sci = {e["sci"]: j for j, e in enumerate(species)}

    def minute(r):
        t = r.get("datetime", "")[11:16]
        return int(t[:2]) * 60 + int(t[3:]) if len(t) == 5 else None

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
        # The checklist of the time of the photos (else every checklist of the day) against the model's
        # first choice: a similar species on it is suggested instead.
        first = int(np.argmax(p0))
        how, alike, at_time = "", [], []
        if lists and use_similar:
            at_time = covering(lists, [t for t in (minute(lines[i]) for i in idx) if t is not None], margin)
            there = sorted({by_sci[e["sci"]] for c in (at_time or lists) for e in c.get("species", [])
                            if e["sci"] in by_sci})
            how, alike = similar_on_list(first, p0, species, there, lang, rules)
        if alike:
            best = alike[0]
            confirmed_by_list = confirmed_by_list and best in listed
        doubt = how not in ("", "same") and len(alike) > 1       # more than one look-alike
        replaced = how not in ("", "same")
        first_ones = [best] + ([first] if first != best else []) + alike[1:3]
        top = (first_ones + [j for j in top if j not in first_ones])[:5]
        conf = confidence(max(float(p[best]), float(p0[best])), rules)
        namable = confirmed_by_list or (float(p[best]) >= float(rules.get("name_min_confidence", rules["possible"]))
                                        and (not need_list or (bool(lists) and bool(on_list[best]))))
        if replaced:
            namable = False                     # suggested on screen; in a file name only after the user confirms
            if conf == "no_id":
                conf = "possible"               # the checklist is the evidence, not the model
        shares = {g: float(np.mean([other[i]["shares"].get(g, 0) for i in idx])) for g in other[idx[0]]["shares"]}
        group = max((g for g in shares if g != "bird"), key=shares.get, default="")
        extra = {}
        if group and shares[group] >= min_share:             # not a bird: suggest the group, never a bird name
            namable = False
            extra = dict(group=group, group_p=round(shares[group], 3),
                         group_top=G.suggest(cc, group, np.mean([other[i]["logits"][group] for i in idx], 0), lang))
        if lists:                               # both sides, for the review screen
            extra.setdefault("model", dict(sci=species[first]["sci"], p=round(float(p0[first]), 3)))
            extra.setdefault("list", dict(sci=species[best]["sci"] if alike or on_list[best] else "",
                                          how=how, doubt=doubt, at_time=bool(at_time),
                                          also=[species[j]["sci"] for j in alike[1:3]]))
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
