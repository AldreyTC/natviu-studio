"""Photos that are not of a bird (rules/groups.yaml).

Groups with a species list (reptiles, butterflies, mammals, amphibians) use the lists of Natviu's
Auvis app: the country's species from iNaturalist, names in the user's language and BioCLIP vectors
(the same model Studio uses for birds). Kept as a local copy in <data>/species/groups/, so Studio works
offline after the first download. A country without lists, or no network: groups can still be chosen
by hand; Studio just does not suggest them.

Per day, the user's choice is kept in <destination>/_studio/<day>/groups.json: {photo key: group}.
A photo not in it is a bird.
"""
from __future__ import annotations
import json
import math
import urllib.request

import numpy as np
import yaml

from .i18n import language
from .paths import DATA, RULES
from .species import fold

LOCALE = {"pt": "pt_BR"}
DIM = 512


def rules() -> dict:
    return yaml.safe_load(open(RULES / "groups.yaml", encoding="utf-8"))


def label(group: str, lang: str | None = None) -> str:
    g = rules()["groups"].get(group, {})
    lang = lang or language()
    return g.get(lang) or g.get("en") or group


def labels(lang: str | None = None) -> list:
    """[{id, label, has_list}] in the order of the rules."""
    return [dict(id=k, label=label(k, lang), has_list=bool(v.get("auvis")))
            for k, v in rules()["groups"].items()]


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; NatviuStudio)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def _file(cc: str, auvis: str, ext: str, download: bool) -> bytes | None:
    folder = DATA / "species" / "groups"
    f = folder / f"{cc}-{auvis}.{ext}"
    if f.exists():
        return f.read_bytes()
    if not download:
        return None
    try:
        data = _get(f"{rules()['source']}/{cc}-{auvis}.{ext}")
    except Exception:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)
    return data


_CACHE: dict = {}


def species(cc: str, group: str, lang: str | None = None, download: bool = True) -> dict | None:
    """{"list": [{id, sci, en, name, records, snake}], "vectors": (n, 512) float32} or None."""
    auvis = rules()["groups"].get(group, {}).get("auvis")
    lang = lang or language()
    if not auvis or not cc:
        return None
    key = (cc, group, lang)
    if key in _CACHE:
        return _CACHE[key]
    raw = _file(cc, auvis, "json", download)
    vet = _file(cc, auvis, "vet", download)
    if not raw or not vet:
        return None
    try:
        rows = json.loads(raw.decode("utf-8"))["especies"]
    except (ValueError, KeyError):
        return None
    n = len(rows)
    if len(vet) != n * (4 + DIM):
        return None
    names = {}
    if lang in LOCALE:
        txt = _file(cc, auvis, f"{LOCALE[lang]}.json", download)
        try:
            names = json.loads(txt.decode("utf-8")) if txt else {}
        except ValueError:
            names = {}
    scale = np.frombuffer(vet[:4 * n], dtype="<f4")
    q = np.frombuffer(vet[4 * n:], dtype=np.int8).reshape(n, DIM).astype(np.float32)
    v = q * scale[:, None]
    v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
    lst = [dict(id=f"in:{r[0]}", sci=r[1], en=r[2] or "", name=names.get(str(r[0]), ""),
                records=int(r[5] or 0), snake=bool(r[7]) if len(r) > 7 else False) for r in rows]
    _CACHE[key] = dict(list=lst, vectors=v)
    return _CACHE[key]


def display(e: dict, lang: str | None = None) -> str:
    lang = lang or language()
    n = (e.get("name") if lang != "en" else "") or e.get("en") or e["sci"]
    return n[:1].upper() + n[1:]


def find(name: str, cc: str) -> str:
    """The group of a name typed by the user: a group label ("Réptil") or a species of a group list
    ("Iguana", "Iguana iguana"). '' when unknown."""
    f = fold(name or "")
    if not f:
        return ""
    for g, v in rules()["groups"].items():
        if f in {fold(x) for k, x in v.items() if k != "auvis"} | {fold(g)}:
            return g
    for g in rules()["groups"]:
        s = species(cc, g, download=False)
        if s and any(f in (fold(e["sci"]), fold(e["en"]), fold(e["name"])) for e in s["list"]):
            return g
    return ""


def local_name(name: str, group: str, cc: str, lang: str | None = None) -> str:
    """A non-bird name in the language asked for: the group's own label ("Reptile" → "Réptil"), or the
    species of the group's list ("Dusky Owl-Butterfly" → its Portuguese name). Unknown names stay."""
    f = fold(name or "")
    if not f or not group:
        return name
    v = rules()["groups"].get(group, {})
    if f in {fold(x) for k, x in v.items() if k != "auvis"} | {fold(group)}:
        return label(group, lang)
    s = species(cc, group, lang, download=False)
    for e in (s or {}).get("list", []):
        if f in (fold(e["sci"]), fold(e["en"]), fold(e["name"])):
            return display(e, lang)
    return name


def score(img: np.ndarray, bird_logits: np.ndarray, cc: str) -> list:
    """For each crop (img: crops × 512, unit vectors; bird_logits: crops × bird species, scale 100):
    the share of each group and the group's species logits. Returns per crop
    {"shares": {"bird": p, group: p…}, "logits": {group: array}}; groups without a list are left out."""
    out = [dict(shares={}, logits={}) for _i in range(len(img))]
    zs = {}
    for g in rules()["groups"]:
        s = species(cc, g)
        if s:
            zs[g] = 100.0 * img @ s["vectors"].T
    for i in range(len(img)):
        allz = [bird_logits[i]] + [z[i] for z in zs.values()]
        top_z = max(float(z.max()) for z in allz)
        sums = {"bird": float(np.exp(bird_logits[i] - top_z).sum())}
        for g, z in zs.items():
            sums[g] = float(np.exp(z[i] - top_z).sum())
        total = sum(sums.values())
        out[i]["shares"] = {g: x / total for g, x in sums.items()}
        out[i]["logits"] = {g: z[i] for g, z in zs.items()}
    return out


def suggest(cc: str, group: str, logits: np.ndarray, lang: str | None = None, top: int = 5) -> list:
    """The group's most likely species for a scene (mean logits of its crops). Snakes left out."""
    s = species(cc, group, lang)
    if not s:
        return []
    w = float(rules().get("records_weight", 0.5))
    ok = [i for i, e in enumerate(s["list"]) if not e["snake"]]
    z = np.array([logits[i] + w * math.log(1 + s["list"][i]["records"]) for i in ok])
    p = np.exp(z - z.max())
    p /= p.sum()
    order = np.argsort(-p)[:top]
    return [dict(sci=s["list"][ok[j]]["sci"], name=display(s["list"][ok[j]], lang), p=round(float(p[j]), 3))
            for j in order]
