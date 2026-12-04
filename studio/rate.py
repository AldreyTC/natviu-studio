from __future__ import annotations
"""Step 5: stars on top of the triage. If the day has a manual_ratings.txt (`photo:stars:reason`, one per
line), it wins; the other candidates get 2★.

Writes ratings.json and rating.csv. Writes a NEW .xmp only for RAW files without one. Never changes an
existing .xmp: for those, the suggestion stays in the CSV only.
"""
import csv
import json
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

import yaml

from .formats import raws
from .i18n import _
from .paths import WORK
from .triage import key, xmp_rating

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


def run(sheet_path: str, day: str, write_xmp: bool) -> int:
    sheet = yaml.safe_load(open(sheet_path, encoding="utf-8"))
    out = Path(sheet["destination"]) / WORK / day
    tri = {r["file"][:-4]: r for r in csv.DictReader(open(out / "triage.csv", encoding="utf-8"))}
    idf = out / "ids_scenes.csv"
    ids = {r["scene"]: r for r in csv.DictReader(open(idf, encoding="utf-8"))} if idf.exists() else {}
    seen = {}
    manual = out / "manual_ratings.txt"
    if manual.exists():
        for line in manual.read_text(encoding="utf-8").splitlines():
            n, s, m = line.split(":", 2)
            seen[n] = (int(s), m)
    elif write_xmp:
        raise SystemExit(_("No manual_ratings.txt for this day: no .xmp written (run without --write)."))
    raw_of = {key(p): p for p in raws(Path(sheet["destination"]), f"*_{day}/RAW*")}
    lines, new = [], 0
    for stem, r in tri.items():
        if stem in seen:
            stars, reason = seen[stem]
            origin = "visual"
        elif r["auto_stars"] in ("1", "2"):
            stars, reason, origin = int(r["auto_stars"]), r["reason"], "automatic"
        elif manual.exists():
            stars, reason, origin = 2, "burst_repeat_not_reviewed", "automatic"
        else:  # triage only: no stars until someone rates it
            stars, reason, origin = 0, "not_rated_yet", "none"
        c = ids.get(r["scene"], {})
        sp = c.get("sp1", "") if (c.get("confidence") in ("likely", "possible") and r["bird"] == "yes") else ""
        raw = raw_of.get(stem)
        existing = xmp_rating(str(raw)) if raw else ""
        action = "suggestion_only" if (raw and raw.with_suffix(".xmp").exists()) else "new_xmp"
        if action == "new_xmp" and raw and write_xmp:
            items = ["Natviu Studio", _("Expedition {name}", name=sheet["expedition"]), _("Place {name}", name=r["place"])]
            items.append(_("Suggested species (not confirmed): {sp}", sp=sp) if sp else _("ID-pending"))
            raw.with_suffix(".xmp").write_text(XMP.format(
                stars=stars, items="\n".join(f"     <rdf:li>{escape(i)}</rdf:li>" for i in items)), encoding="utf-8")
            new += 1
        lines.append(dict(file=stem + (raw.suffix if raw else ""), scene=r["scene"], stars=stars, origin=origin,
                          reason=reason, suggested_species=sp, confidence=c.get("confidence", ""),
                          existing_xmp_rating=existing, action=action))
    lines.sort(key=lambda x: x["file"])
    with open(out / "rating.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(lines[0].keys()))
        w.writeheader()
        w.writerows(lines)
    json.dump({l["file"]: {"stars": l["stars"], "reason": l["reason"]} for l in lines},
              open(out / "ratings.json", "w"), ensure_ascii=False, indent=1)
    print(_("Stars:"), dict(sorted(Counter(l["stars"] for l in lines).items())))
    print(_("New .xmp written: {n}", n=new) if write_xmp else _("(simulation: no .xmp written)"))
    ex = [l for l in lines if l["existing_xmp_rating"] != ""]
    if ex:
        same = sum(1 for l in ex if str(l["stars"]) == l["existing_xmp_rating"])
        off1 = sum(1 for l in ex if abs(l["stars"] - int(l["existing_xmp_rating"])) == 1)
        print(_("Compared with the {n} existing .xmp: same stars in {a}; 1 star apart in {b}", n=len(ex), a=same, b=off1))
    return 0
