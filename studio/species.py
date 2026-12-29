"""The species of a country, with names in the user's language. Kept as a local copy, so Studio works
offline after the first download.

Source: the Natviu API (the same eBird taxonomy and names as Natviu's Auvis app).
Copy: <data>/species/<CC>_<locale>.json, a list of {"code", "sci", "en", "name", "order", "family"}.
"""
from __future__ import annotations
import json
import re
import unicodedata
import urllib.request

from .i18n import _
from .paths import DATA

API = "https://natviu-api.natviu.workers.dev/api/ebird/species/{cc}?locale={locale}"
LOCALE = {"pt": "pt_BR", "en": "en"}

# Country names as people type them (English and Portuguese) → ISO code. Others can type the code.
COUNTRIES = {
    "argentina": "AR", "bolivia": "BO", "brasil": "BR", "brazil": "BR", "chile": "CL", "colombia": "CO",
    "colômbia": "CO", "costa rica": "CR", "ecuador": "EC", "equador": "EC", "guyana": "GY", "guiana": "GY",
    "french guiana": "GF", "guiana francesa": "GF", "mexico": "MX", "méxico": "MX", "panama": "PA",
    "panamá": "PA", "paraguay": "PY", "paraguai": "PY", "peru": "PE", "suriname": "SR", "uruguay": "UY",
    "uruguai": "UY", "venezuela": "VE", "united states": "US", "estados unidos": "US", "usa": "US",
    "canada": "CA", "canadá": "CA", "portugal": "PT", "spain": "ES", "espanha": "ES", "united kingdom": "GB",
    "reino unido": "GB", "france": "FR", "frança": "FR", "germany": "DE", "alemanha": "DE", "italy": "IT",
    "itália": "IT", "south africa": "ZA", "áfrica do sul": "ZA", "australia": "AU", "austrália": "AU",
    "angola": "AO", "mozambique": "MZ", "moçambique": "MZ", "cabo verde": "CV", "cape verde": "CV",
    "guatemala": "GT", "honduras": "HN", "nicaragua": "NI", "nicarágua": "NI", "belize": "BZ",
    "el salvador": "SV", "cuba": "CU", "dominican republic": "DO", "república dominicana": "DO",
    "puerto rico": "PR", "porto rico": "PR", "jamaica": "JM", "trinidad and tobago": "TT",
    "trinidad e tobago": "TT", "india": "IN", "índia": "IN", "japan": "JP", "japão": "JP", "kenya": "KE",
    "quênia": "KE", "tanzania": "TZ", "tanzânia": "TZ", "new zealand": "NZ", "nova zelândia": "NZ",
}


def country_code(sheet: dict, checklist_regions=()) -> str:
    """The sheet's country_code; else the country of the eBird checklists; else the typed country name."""
    cc = str(sheet.get("country_code") or "").strip().upper()
    if len(cc) == 2:
        return cc
    for r in checklist_regions:
        if r and len(r) >= 2:
            return r[:2].upper()
    name = str(sheet.get("country") or "").strip().lower()
    if len(name) == 2:
        return name.upper()
    return COUNTRIES.get(name, "")


def fold(s: str) -> str:
    """Lower case without accents, hyphens or apostrophes, for searching names ('Choca-d-agua' finds
    "choca-d'água")."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[-'’_]", " ", s).split())


def load(cc: str, lang: str, download: bool = True) -> list:
    """The country's species. Downloads once; after that, reads the local copy."""
    locale = LOCALE.get(lang, "en")
    f = DATA / "species" / f"{cc}_{locale}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    if not download:
        return []
    req = urllib.request.Request(API.format(cc=cc, locale=locale),
                                 headers={"User-Agent": "Mozilla/5.0 (compatible; NatviuStudio)"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        other = sorted(f.parent.glob(f"{cc}_*.json"))     # offline: a copy in the other language will do
        if other:
            return json.loads(other[0].read_text(encoding="utf-8"))
        raise RuntimeError(_("Could not download the species list for {cc}: {error}", cc=cc, error=e))
    if not isinstance(data, list) or not data or "sci" not in data[0]:
        raise RuntimeError(_("Could not download the species list for {cc}: {error}", cc=cc, error=str(data)[:200]))
    keep = ("code", "sci", "en", "name", "order", "family")
    data = [{k: e.get(k, "") for k in keep} for e in data]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    return data


REGIONS_API = "https://natviu-api.natviu.workers.dev/api/ebird/regions/{cc}"
REGION_CODE = re.compile(r"[A-Z]{2}-[A-Z0-9]{1,3}")


def _get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; NatviuStudio)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def regions(cc: str, download: bool = True) -> list:
    """The states (or provinces) of a country, as eBird names them: [{"code": "BR-SP", "name": "São Paulo"}].
    Kept as a local copy. Empty when the country has none or there is no internet yet."""
    f = DATA / "species" / f"regions_{cc}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    if not download or not re.fullmatch(r"[A-Z]{2}", cc or ""):
        return []
    try:
        data = _get(REGIONS_API.format(cc=cc))
    except Exception:
        return []
    out = sorted(({"code": str(e["code"]), "name": str(e.get("name") or e["code"])} for e in data
                  if isinstance(e, dict) and REGION_CODE.fullmatch(str(e.get("code") or ""))), key=lambda e: fold(e["name"]))
    if out:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    return out


def region_codes(region: str, download: bool = True) -> set:
    """The eBird codes of every species ever recorded in a state (BR-SP). Kept as a local copy.
    Empty when it cannot be had: Identify then looks at the whole country, as before."""
    if not REGION_CODE.fullmatch(region or ""):
        return set()
    f = DATA / "species" / f"region_{region}.json"
    if f.exists():
        return set(json.loads(f.read_text(encoding="utf-8")))
    if not download:
        return set()
    try:
        data = _get(API.format(cc=region, locale="en"))
    except Exception:
        return set()
    codes = sorted({str(e["code"]) for e in data if isinstance(e, dict) and e.get("code")}) if isinstance(data, list) else []
    if codes:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(codes), encoding="utf-8")
    return set(codes)


def display(e: dict, lang: str) -> str:
    """The name shown and used in file names: the local name, or the English one."""
    n = (e.get("name") if lang != "en" else "") or e.get("en") or e["sci"]
    return n[:1].upper() + n[1:]


_INDEX: dict = {}


def entry(name: str, cc: str) -> dict | None:
    """The species entry ({code, sci, en, name, …}) for a name in any language, or None."""
    if not name or not cc:
        return None
    translate(name, cc, "en")
    idx, here = _INDEX[(cc, "en")]
    return here.get(idx.get(fold(name.strip())))


def translate(name: str, cc: str, lang: str) -> str:
    """A species name typed or confirmed in any language → its name in the current language.
    Names Studio does not know stay as typed."""
    if not name or not cc:
        return name
    key = (cc, lang)
    if key not in _INDEX:
        try:
            here = {e["code"]: e for e in load(cc, lang)}
        except RuntimeError:
            here = {}
        idx = {}
        for f in sorted((DATA / "species").glob(f"{cc}_*.json")):
            for e in json.loads(f.read_text(encoding="utf-8")):
                for n in (e.get("en"), e.get("name"), e.get("sci")):
                    if n:
                        idx.setdefault(fold(n), e["code"])
        _INDEX[key] = (idx, here)
    idx, here = _INDEX[key]
    code = idx.get(fold(name.strip()))
    return display(here[code], lang) if code in here else name

