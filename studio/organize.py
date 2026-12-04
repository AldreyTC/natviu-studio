from __future__ import annotations
"""Step 2: folder plan (`organize`) and `undo`.

Without --run (default): reads the inventory only and writes <data>/folder_plan.csv plus a summary.
Never touches the photos.
--run: moves (os.rename on the same volume) exactly what is in the approved folder_plan.csv and
       writes <data>/organize_log_<date>.csv. `undo <log>` puts everything back.

The plan's `reason` column holds a code and, after ":", a detail (a path, a folder). `describe()`
turns it into text in the interface language.
"""
import csv
import os
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from .formats import has_raw_sibling
from .i18n import _
from .paths import DATA

PLAN_FIELDS = ["source", "destination", "day", "folder", "place", "kind", "camera", "datetime",
               "action", "reason"]


def clean(s: str) -> str:
    """Name fit for a folder or file: no accents, spaces become '-'."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s.strip()).strip("-")


def segment_at(day: dict, hhmm: str) -> dict:
    current = day["segments"][0]
    for seg in day["segments"]:
        if str(seg["from"]) <= hhmm:
            current = seg
    return current


def describe(reason: str) -> str:
    """Plan reason code → text in the interface language."""
    code, _sep, detail = reason.partition(":")
    texts = {
        "duplicate_of": _("duplicate of {detail}", detail=detail),
        "no_date": _("no date"),
        "outside_itinerary": _("outside the itinerary days"),
        "video_sidecar": _("video sidecar"),
        "xmp_of_user": _("your .xmp (never changed)"),
        "xmp_of_studio": _(".xmp written by Studio"),
        "phone_copy_of": _("phone copy of {detail}", detail=detail),
        "same_name_as": _("same name as another file: goes to {detail}", detail=detail),
        "repeated_destination": _("repeated destination name: {detail}", detail=detail),
    }
    return texts.get(code, reason)


def build(sheet: dict, lines: list[dict]):
    state = clean(sheet["state"])
    dest = Path(sheet["destination"])
    offset = timedelta(seconds=sheet.get("clock_offset_seconds", 0) or 0)
    days = {str(d["date"]): d for d in sheet["itinerary"]}
    plan = []

    def add(source, target, day, folder, place, r, action, reason=""):
        plan.append(dict(source=source, destination=str(target) if target else "", day=day, folder=folder,
                         place=place, kind=r["kind"], camera=r["camera"], datetime=r["datetime"],
                         action=action, reason=reason))

    for r in lines:
        p = Path(r["path"])
        if r["duplicate_of"]:
            add(r["path"], None, "", "", "", r, "review", f"duplicate_of:{r['duplicate_of']}")
            continue
        if not r["datetime"]:
            add(r["path"], None, "", "", "", r, "review", "no_date")
            continue
        dt = datetime.fromisoformat(r["datetime"])
        if r["source"] != "phone" and r["date_source"] != "xml":
            dt += offset  # the camera clock correction does not apply to phones
        day = dt.strftime("%Y-%m-%d")
        if day not in days:
            add(r["path"], None, day, "", "", r, "review", "outside_itinerary")
            continue
        d = days[day]
        seg = segment_at(d, dt.strftime("%H:%M"))
        day_folder = f"{state}_{clean(seg.get('folder') or d['folder'])}_{day}"
        place = clean(seg["place"])
        ddmmyy = dt.strftime("%d%m%y")
        base = dest / day_folder
        if r["kind"] == "video":
            add(r["path"], base / "Videos" / f"{state}_{place}_{ddmmyy}_{p.name}", day, day_folder, place, r, "move")
            xml = next((c for c in list(p.parent.glob(p.stem + "M01.[Xx][Mm][Ll]")) + [p.with_suffix(".XML"), p.with_suffix(".xml")]
                        if c.exists()), None)
            if xml:
                add(str(xml), base / "Videos" / f"{state}_{place}_{ddmmyy}_{xml.name}", day,
                    day_folder, place, r, "move", "video_sidecar")
        else:
            sub = "RAW" if r["kind"] in ("raw", "dng") else "JPG"
            add(r["path"], base / sub / p.name, day, day_folder, place, r, "move")
            if r["xmp"] == "yes":
                for ext in (".xmp", ".XMP"):
                    x = p.with_suffix(ext)
                    if x.exists():
                        add(str(x), base / sub / x.name, day, day_folder, place, r, "move",
                            f"xmp_of_{r['xmp_owner'] or 'user'}")
                        break
    # Same destination name. 1) a phone copy of the same instant: left for review.
    # 2) different files with the same name (the camera counter restarted): the 2nd, 3rd… go to
    #    RAW-2, RAW-3 (the file name and the RAW+xmp pair do not change).
    by_dest = defaultdict(list)
    for r in plan:
        if r["action"] == "move" and r["kind"] != "video" and not r["source"].lower().endswith((".xmp", ".xml")):
            by_dest[r["destination"].lower()].append(r)
    from_phone = {r["path"] for r in lines if r["source"] == "phone"}
    xmp_of = {r["source"][:-4]: r for r in plan if r["source"].lower().endswith(".xmp")}
    for rs in by_dest.values():
        if len(rs) < 2:
            continue
        rs.sort(key=lambda x: (x["source"] in from_phone, x["datetime"], x["source"]))
        kept = []
        for r in rs:
            same = next((k for k in kept if k["datetime"] == r["datetime"]), None)
            if same and r["source"] in from_phone:
                r["action"], r["reason"], r["destination"] = "review", f"phone_copy_of:{same['source']}", ""
            else:
                kept.append(r)
        for n, r in enumerate(kept[1:], 2):
            d = Path(r["destination"])
            new = d.parent.with_name(f"{d.parent.name}-{n}") / d.name
            r["destination"] = str(new)
            r["reason"] = f"same_name_as:{new.parent.name}"
            x = xmp_of.get(r["source"][:-4])
            if x:
                x["destination"] = str(new.parent / Path(x["destination"]).name)
    seen = defaultdict(list)
    for r in plan:
        if r["action"] == "move":
            seen[r["destination"].lower()].append(r)
    for rs in seen.values():
        if len(rs) > 1:
            for r in rs:
                r["action"] = "review"
                r["reason"] = "repeated_destination:" + " | ".join(x["source"] for x in rs)
    return plan


def summary(plan) -> str:
    out = [_("FOLDER PLAN (simulation: nothing was moved)"), ""]
    per = defaultdict(Counter)
    for r in plan:
        if r["action"] == "move" and r["folder"]:
            per[r["folder"]][(r["kind"] if r["kind"] == "video" else r["camera"] or "other")
                             + ("/xmp" if r["reason"].startswith("xmp_of") else "")] += 1
    out.append(f"{_('destination folder'):<44}{_('day'):<12}{_('files')}")
    day_of = {r["folder"]: r["day"] for r in plan if r["folder"]}
    for folder in sorted(per, key=lambda x: (day_of[x], x)):
        out.append(f"{folder:<44}{day_of[folder]:<12}" + ", ".join(f"{k} {v}" for k, v in sorted(per[folder].items())))
    moves = sum(1 for r in plan if r["action"] == "move")
    out += ["", _("To move: {n} (including .xmp and .XML next to the file). Left for review: {r}",
                  n=moves, r=sum(1 for r in plan if r["action"] == "review")), ""]
    reasons = Counter(r["reason"].split(":")[0] for r in plan if r["action"] == "review")
    for code, n in reasons.items():
        out.append(f"  {describe(code)}: {n}")
    out.append("")
    dests = {r["source"]: r["destination"] for r in plan if r["action"] == "move"}
    alone = [o for o in dests if o.lower().endswith(".xmp") and not has_raw_sibling(o, dests)]
    out.append(_(".xmp that would end up apart from their RAW: {n}", n=len(alone)))
    return "\n".join(out) + "\n"


def simulate(sheet: dict) -> list[dict]:
    """Builds the plan from <data>/inventory.csv and saves folder_plan.csv. Moves nothing."""
    lines = list(csv.DictReader(open(DATA / "inventory.csv", encoding="utf-8")))
    plan = build(sheet, lines)
    with open(DATA / "folder_plan.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, PLAN_FIELDS)
        w.writeheader()
        w.writerows(plan)
    (DATA / "folder_plan_summary.txt").write_text(summary(plan), encoding="utf-8")
    return plan


def execute(progress=None) -> tuple[int, list[str], Path]:
    """Moves what the saved plan (the one the user approved) says; never recomputes it.
    Returns (files moved, skipped sources, log)."""
    plan = [r for r in csv.DictReader(open(DATA / "folder_plan.csv", encoding="utf-8")) if r["action"] == "move"]
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    log, n = DATA / f"organize_log_{stamp}.csv", 1
    while log.exists():  # never overwrite an earlier log: it is what makes undo possible
        n += 1
        log = DATA / f"organize_log_{stamp}-{n}.csv"
    done, skipped = 0, []
    with open(log, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source", "destination"])
        for i, r in enumerate(plan, 1):
            o, d = Path(r["source"]), Path(r["destination"])
            if not o.exists() or d.exists():
                skipped.append(str(o))
            else:
                d.parent.mkdir(parents=True, exist_ok=True)
                os.rename(o, d)  # same volume: only renames; never overwrites (checked above)
                w.writerow([str(o), str(d)])
                f.flush()
                done += 1
            if progress:
                progress(i, len(plan))
    return done, skipped, log


def put_back(log: Path, progress=None) -> tuple[int, list[str]]:
    """Undoes a log: each file goes back where it came from. Returns (files put back, skipped)."""
    lines = list(csv.DictReader(open(log, encoding="utf-8")))
    n, skipped = 0, []
    for i, r in enumerate(reversed(lines), 1):
        o, d = Path(r["source"]), Path(r["destination"])
        if d.exists() and not o.exists():
            o.parent.mkdir(parents=True, exist_ok=True)
            os.rename(d, o)
            n += 1
        else:
            skipped.append(str(d))
        if progress:
            progress(i, len(lines))
    return n, skipped


def run(sheet_path: str, run_it: bool) -> int:
    if not run_it:
        simulate(yaml.safe_load(open(sheet_path, encoding="utf-8")))
        print(_("Saved: {path}", path=DATA / "folder_plan.csv") + "\n")
        print((DATA / "folder_plan_summary.txt").read_text(encoding="utf-8"))
        return 0
    done, skipped, log = execute()
    for o in skipped:
        print(_("SKIPPED (source gone or destination already exists):"), o)
    print(_("{n} files moved. Log: {log}", n=done, log=log))
    return 0


def undo(log: str) -> int:
    n, skipped = put_back(Path(log))
    for d in skipped:
        print(_("SKIPPED:"), d)
    print(_("{n} files put back where they came from.", n=n))
    return 0
