"""Posts for Instagram and Facebook (stage 1): Studio makes them, the user posts them.

A post is one photo or a carousel (up to 10) of developed photos of the expedition, each turned into
an Instagram-sized image (1080 × 1350 or square) with the user's texts and icons on top, plus a
caption. Posts can get a date and time: the agenda of the Posts tab, and a calendar file (.ics)
that reminds the user to post. Nothing is sent anywhere: "Save the images" writes the JPEGs and the
caption to <expedition>/Posts/<post>/, for the phone, Meta Business Suite or another scheduler.

Kept in <expedition>/_studio/posts.json (never in the user's .xmp):
  {"posts": [{id, created, when, status, format, caption, hide_place, campaign, note, slides: [
      {day, key, fit, ox, oy, zoom, layers: [{kind: "text"|"icon", ...}]}]}],
   "campaigns": [{id, name, created}], "removed": [...]}
A slide is a developed photo of the expedition (day, key), a ready image ("file": a JPEG, PNG or
WebP made elsewhere, such as a designed card) or a video ("video": an MP4 or MOV, alone in its post,
posted as a Reel). Files and videos are copied to <expedition>/_studio/media/ when added, so the
post never depends on the folder they came from; their paths are kept relative to the expedition.

Campaigns group posts (a trip told over weeks, a launch): made one post at a time in the Posts tab
or all at once by the user's AI (make_campaign in mcp_server.py). Status "approved" means the user
checked the post and it may go out at its date and time (by the user's own cloud, cloud.py).
Removing a post keeps it under "removed" (nothing is deleted); a folder of images saved before goes
to _to_delete/ when the images are saved again.

Rules (sizes, limits, hashtags, what a post may not carry) are in rules/posts.yaml.
"""
from __future__ import annotations
import json
import math
import re
import secrets
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path

import yaml
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .i18n import _, language
from .paths import RULES, WORK

_LOCK = threading.RLock()
FILE = "posts.json"
ICONS = ("natviu", "pin", "star", "heart", "camera")
STYLES = ("serif_bold", "serif", "serif_italic", "sans")
STATUSES = ("draft", "ready", "approved", "posted")
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXT = {".mp4", ".mov"}
MEDIA = "media"            # <expedition>/_studio/media/<campaign or "posts">/


def rules() -> dict:
    return yaml.safe_load(open(RULES / "posts.yaml", encoding="utf-8"))


# ---------- storage ----------

def _file(sheet: dict) -> Path:
    return Path(sheet["destination"]) / WORK / FILE


def load(sheet: dict) -> dict:
    f = _file(sheet)
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        data = {}
    data.setdefault("posts", [])
    data.setdefault("removed", [])
    data.setdefault("campaigns", [])
    return data


def _save(sheet: dict, data: dict) -> None:
    f = _file(sheet)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def _find(data: dict, pid: str) -> dict:
    for p in data["posts"]:
        if p["id"] == pid:
            return p
    raise KeyError(_("This post no longer exists."))


# ---------- ready images and videos (made elsewhere) ----------

def kind_of(s: dict) -> str:
    return "video" if s.get("video") else "file" if s.get("file") else "photo"


def media_path(sheet: dict, s: dict) -> Path:
    """The file of a ready-image or video slide (kept relative to the expedition)."""
    rel = s.get("video") or s.get("file") or ""
    return Path(sheet["destination"]) / rel


def _copy_in(sheet: dict, src: str, folder: str) -> tuple[str, str]:
    """Copies a file chosen by the user (or their AI) into _studio/media/<folder>/ and returns
    ("file"|"video", its path relative to the expedition). Only images and videos are taken."""
    f = Path(str(src or "")).expanduser()
    ext = f.suffix.lower()
    if ext not in IMAGE_EXT | VIDEO_EXT:
        raise ValueError(_("{name}: a post takes JPEG, PNG or WebP images, or MP4 or MOV videos.", name=f.name))
    if not f.is_file():
        raise ValueError(_("{name}: the file was not found.", name=f.name))
    dest = Path(sheet["destination"])
    try:                                          # already inside the expedition's media folder
        rel = f.resolve().relative_to((dest / WORK / MEDIA).resolve())
        return ("video" if ext in VIDEO_EXT else "file"), str(Path(WORK) / MEDIA / rel)
    except ValueError:
        pass
    out = dest / WORK / MEDIA / re.sub(r"[^A-Za-z0-9_-]+", "-", folder or "posts")
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{secrets.token_hex(3)}_{re.sub(r'[^A-Za-z0-9._-]+', '-', f.name)}"
    shutil.copy2(f, target)
    return ("video" if ext in VIDEO_EXT else "file"), str(target.relative_to(dest))


def _file_slide(kind: str, rel: str) -> dict:
    if kind == "video":
        return dict(video=rel)
    return dict(file=rel, fit="fill", ox=0.5, oy=0.5, zoom=1.0, layers=[])


# ---------- campaigns ----------

def _campaign(data: dict, cid: str) -> dict:
    for c in data["campaigns"]:
        if c["id"] == cid:
            return c
    raise KeyError(_("This campaign no longer exists."))


def create_campaign(sheet: dict, name: str) -> dict:
    name = str(name or "").strip()[:80]
    if not name:
        raise ValueError(_("Give the campaign a name."))
    c = dict(id=secrets.token_hex(4), name=name, created=datetime.now().isoformat(timespec="seconds"))
    with _LOCK:
        data = load(sheet)
        data["campaigns"].append(c)
        _save(sheet, data)
    return c


def rename_campaign(sheet: dict, cid: str, name: str) -> dict:
    name = str(name or "").strip()[:80]
    if not name:
        raise ValueError(_("Give the campaign a name."))
    with _LOCK:
        data = load(sheet)
        c = _campaign(data, cid)
        c["name"] = name
        _save(sheet, data)
        return c


def _when(w) -> str:
    w = str(w or "").strip()
    if not w:
        return ""
    try:
        d = datetime.fromisoformat(w.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(_("The date and time are not valid.")) from None
    if d.tzinfo:                                  # a time with a zone: kept in the computer's own time
        d = d.astimezone().replace(tzinfo=None)
    return d.isoformat(timespec="minutes")


def add_files_post(sheet: dict, files: list, caption: str = "", when: str = "", note: str = "",
                   campaign: str = "", status: str = "draft") -> dict:
    """A new post made of ready images (a carousel of up to 10) or of one video, in the order given.
    The files are copied into the expedition; the post can join a campaign."""
    r = rules()
    if not isinstance(files, list) or not files:
        raise ValueError(_("Choose at least one photo."))
    if status not in ("draft", "ready", "approved"):
        raise ValueError(_("The status is not valid."))
    w = _when(when)
    with _LOCK:
        data = load(sheet)
        if campaign:
            _campaign(data, campaign)
    slides = [_file_slide(*_copy_in(sheet, f, campaign or "posts")) for f in files]
    if any(kind_of(x) == "video" for x in slides) and len(slides) > 1:
        raise ValueError(_("A video goes alone in its post."))
    if len(slides) > r["max_slides"]:
        raise ValueError(_("A post takes up to {n} photos.", n=r["max_slides"]))
    post = dict(id=secrets.token_hex(4), created=datetime.now().isoformat(timespec="seconds"), when=w,
                status="draft", format=r.get("default_format", "4:5"), hide_place=False,
                caption=str(caption or "")[: r["caption_max"] + 500], slides=slides,
                campaign=campaign or "", note=str(note or "")[:200])
    if status == "approved":
        bad = problems(sheet, post) + ([] if w else [_("Give the post a date and time first.")])
        if bad:
            raise ValueError(" ".join(bad))
    post["status"] = status
    with _LOCK:
        data = load(sheet)
        data["posts"].append(post)
        _save(sheet, data)
    return post


def approve_campaign(sheet: dict, cid: str) -> dict:
    """Approves every post of the campaign that has a date and nothing to fix; says which were left."""
    with _LOCK:
        data = load(sheet)
        _campaign(data, cid)
        pm = _photo_map(sheet) if any(kind_of(x) == "photo" for p in data["posts"] if p.get("campaign") == cid
                                      for x in p["slides"]) else {}
        done, left = 0, []
        for p in data["posts"]:
            if p.get("campaign") != cid or p["status"] in ("approved", "posted"):
                continue
            bad = problems(sheet, p, pm) + ([] if p.get("when") else [_("Give the post a date and time first.")])
            if bad:
                left.append(dict(id=p["id"], note=p.get("note") or (p.get("caption") or "")[:60], problems=bad))
            else:
                p["status"] = "approved"
                done += 1
        _save(sheet, data)
    return dict(approved=done, left=left)


# ---------- the photos a post can use ----------

def photos(sheet: dict) -> list:
    """The expedition's developed photos (as in the book), each with "ok" or the reason it cannot go
    in a post (species pending, captive place)."""
    from . import book
    from .export import with_species
    r = rules()
    out = []
    species = with_species(sheet)          # travel and event photos have no species to confirm
    for d in book.collect(sheet)["days"]:
        for p in d["photos"]:
            why = ""
            if species and r.get("block_pending", True) and not p["name"] and not p["group"]:
                why = _("Species pending: confirm it first.")
            elif r.get("block_captive", True) and p["captive"]:
                why = _("Taken at a place marked as captive.")
            out.append(dict(p, ok=not why, why=why))
    return out


def _photo_map(sheet: dict) -> dict:
    return {(p["day"], p["key"]): p for p in photos(sheet)}


def _tag(name: str) -> str:
    """#pitiguari from "Pitiguari" (no accents, spaces or hyphens, as hashtags need)."""
    import unicodedata
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "", s).lower()
    return "#" + s if s else ""


def default_caption(sheet: dict, picked: list, hide_place: bool = False) -> str:
    """The caption of a new post: the species (common and scientific name), the place and month,
    then hashtags. The user changes it freely."""
    from . import book
    lang = language()
    names, tags, places = [], [], []
    for p in picked:
        label = p["name"] or p["group_label"]
        line = f"{label} ({p['sci']})" if p["sci"] else label
        if line and line not in names:
            names.append(line)
            tags.append(_tag(p["name"] or p["group_label"]))
        if p["place"] and book.pretty(p["place"]) not in places:
            places.append(book.pretty(p["place"]))
    where = book.trip_title(sheet, lang)
    if places and not hide_place:
        where = ", ".join(places) + " · " + where
    base = rules().get("hashtags", {})
    tags = list(dict.fromkeys([t for t in tags if t] + list(base.get(lang, base.get("en", [])))))
    return "\n".join(names) + "\n📍 " + where + "\n\n" + " ".join(tags)


# ---------- posts ----------

def _slide(day: str, key: str) -> dict:
    return dict(day=day, key=key, fit="fill", ox=0.5, oy=0.5, zoom=1.0, layers=[])


def create(sheet: dict, picks: list) -> dict:
    """A new post from [[day, key], ...] (in the order given)."""
    pm = _photo_map(sheet)
    chosen = []
    for day, key in picks:
        p = pm.get((str(day), str(key)))
        if not p:
            raise ValueError(_("A photo is not among the developed photos."))
        if not p["ok"]:
            raise ValueError(f"{p['key']}: {p['why']}")
        chosen.append(p)
    if not chosen:
        raise ValueError(_("Choose at least one photo."))
    r = rules()
    if len(chosen) > r["max_slides"]:
        raise ValueError(_("A post takes up to {n} photos.", n=r["max_slides"]))
    post = dict(id=secrets.token_hex(4), created=datetime.now().isoformat(timespec="seconds"), when="",
                status="draft", format=r.get("default_format", "4:5"), hide_place=False,
                caption=default_caption(sheet, chosen), slides=[_slide(p["day"], p["key"]) for p in chosen])
    with _LOCK:
        data = load(sheet)
        data["posts"].append(post)
        _save(sheet, data)
    return post


def _num(v, lo: float, hi: float, default: float) -> float:
    if isinstance(v, bool):
        raise ValueError(_("A setting is not a number."))
    try:
        x = float(v if v is not None else default)
    except (TypeError, ValueError):
        raise ValueError(_("A setting is not a number.")) from None
    if not math.isfinite(x):
        raise ValueError(_("A setting is not a number."))
    return min(hi, max(lo, x))


def _clean_layer(l: dict) -> dict:
    if not isinstance(l, dict):
        raise ValueError(_("A text or icon is not valid."))
    kind = l.get("kind")
    out = dict(kind=kind, x=_num(l.get("x"), 0, 1, 0.5), y=_num(l.get("y"), 0, 1, 0.85),
               color="dark" if l.get("color") == "dark" else "light")
    if kind == "text":
        out.update(text=str(l.get("text") or "")[:300], size=_num(l.get("size"), 0.02, 0.2, 0.055),
                   style=l.get("style") if l.get("style") in STYLES else "serif_bold", band=bool(l.get("band")))
    elif kind == "icon":
        if l.get("icon") not in ICONS:
            raise ValueError(_("A text or icon is not valid."))
        out.update(icon=l["icon"], size=_num(l.get("size"), 0.03, 0.4, 0.1))
    else:
        raise ValueError(_("A text or icon is not valid."))
    return out


def _clean_slide(s: dict, old: dict) -> dict:
    out = dict(old)
    if kind_of(old) == "video":
        return out
    if "fit" in s:
        out["fit"] = "fit" if s["fit"] == "fit" else "fill"
    for k, lo, hi, d in (("ox", 0, 1, 0.5), ("oy", 0, 1, 0.5), ("zoom", 1, 3, 1.0)):
        if k in s:
            out[k] = _num(s[k], lo, hi, d)
    if "layers" in s:
        if not isinstance(s["layers"], list) or len(s["layers"]) > 12:
            raise ValueError(_("A text or icon is not valid."))
        out["layers"] = [_clean_layer(l) for l in s["layers"]]
    return out


def update(sheet: dict, pid: str, changes: dict) -> dict:
    """Changes one post: caption, when ("2026-12-10T19:00" or ""), status, format, hide_place,
    slides (same photos, new settings), order (a new order of its slides, by index), add ([day, key]
    pairs) and drop (a slide index)."""
    r = rules()
    with _LOCK:
        data = load(sheet)
        post = _find(data, pid)
        if "caption" in changes:
            post["caption"] = str(changes["caption"] or "")[: r["caption_max"] + 500]
        if "when" in changes:
            post["when"] = _when(changes["when"])
            if not post["when"] and post["status"] == "approved":
                post["status"] = "ready"              # an approved post needs its date and time
        if "note" in changes:
            post["note"] = str(changes["note"] or "")[:200]
        if "campaign" in changes:
            cid = str(changes["campaign"] or "")
            if cid:
                _campaign(data, cid)
            post["campaign"] = cid
        if "format" in changes:
            if changes["format"] not in r["formats"]:
                raise ValueError(_("The size is not valid."))
            post["format"] = changes["format"]
        if "hide_place" in changes:
            post["hide_place"] = bool(changes["hide_place"])
        if changes.get("reset_caption"):              # the caption made again from the photos
            pm = _photo_map(sheet)
            picked = [pm[(x["day"], x["key"])] for x in post["slides"] if (x.get("day"), x.get("key")) in pm]
            post["caption"] = default_caption(sheet, picked, post.get("hide_place", False))
        if "slides" in changes:
            new = changes["slides"]
            if not isinstance(new, list) or len(new) != len(post["slides"]):
                raise ValueError(_("The photos of the post changed. Open it again."))
            post["slides"] = [_clean_slide(n if isinstance(n, dict) else {}, o) for n, o in zip(new, post["slides"])]
        if "order" in changes:
            order = changes["order"]
            if sorted(order) != list(range(len(post["slides"]))):
                raise ValueError(_("The photos of the post changed. Open it again."))
            post["slides"] = [post["slides"][i] for i in order]
        if "add" in changes:
            pm = _photo_map(sheet)
            for day, key in changes["add"]:
                p = pm.get((str(day), str(key)))
                if not p:
                    raise ValueError(_("A photo is not among the developed photos."))
                if not p["ok"]:
                    raise ValueError(f"{p['key']}: {p['why']}")
                post["slides"].append(_slide(p["day"], p["key"]))
            if len(post["slides"]) > r["max_slides"]:
                raise ValueError(_("A post takes up to {n} photos.", n=r["max_slides"]))
        if "add_files" in changes:                # ready images chosen on the computer
            if any(Path(str(f)).suffix.lower() in VIDEO_EXT for f in changes["add_files"] or []):
                raise ValueError(_("A video goes alone in its post."))
            for f in changes["add_files"] or []:
                post["slides"].append(_file_slide(*_copy_in(sheet, f, post.get("campaign") or "posts")))
            if len(post["slides"]) > r["max_slides"]:
                raise ValueError(_("A post takes up to {n} photos.", n=r["max_slides"]))
        if "drop" in changes:
            i = int(changes["drop"])
            if len(post["slides"]) <= 1 or not 0 <= i < len(post["slides"]):
                raise ValueError(_("A post needs at least one photo."))
            post["slides"].pop(i)
        if "replace" in changes:                  # {"i": n, "photo": [day, key]} or {"i": n, "file": path}
            rp = changes["replace"] if isinstance(changes["replace"], dict) else {}
            i = rp.get("i")
            if not isinstance(i, int) or not 0 <= i < len(post["slides"]):
                raise ValueError(_("The photos of the post changed. Open it again."))
            if rp.get("photo"):
                day, key = rp["photo"]
                p = _photo_map(sheet).get((str(day), str(key)))
                if not p:
                    raise ValueError(_("A photo is not among the developed photos."))
                if not p["ok"]:
                    raise ValueError(f"{p['key']}: {p['why']}")
                new = _slide(p["day"], p["key"])
            else:
                if Path(str(rp.get("file") or "")).suffix.lower() in VIDEO_EXT and len(post["slides"]) > 1:
                    raise ValueError(_("A video goes alone in its post."))    # before copying anything
                kind, rel = _copy_in(sheet, rp.get("file"), post.get("campaign") or "posts")
                new = _file_slide(kind, rel)
            if kind_of(new) == "video" and len(post["slides"]) > 1:
                raise ValueError(_("A video goes alone in its post."))
            old = post["slides"][i]
            if kind_of(new) != "video" and kind_of(old) != "video":
                new.update({k: old[k] for k in ("fit", "ox", "oy", "zoom") if k in old and kind_of(old) == kind_of(new)})
            post["slides"][i] = new
        if any(kind_of(x) == "video" for x in post["slides"]) and len(post["slides"]) > 1:
            raise ValueError(_("A video goes alone in its post."))
        if "status" in changes:
            if changes["status"] not in STATUSES:
                raise ValueError(_("The status is not valid."))
            if changes["status"] == "approved":
                bad = problems(sheet, post) + ([] if post.get("when") else [_("Give the post a date and time first.")])
                if bad:
                    raise ValueError(" ".join(bad))
            post["status"] = changes["status"]
        _save(sheet, data)
        return post


def remove(sheet: dict, pid: str) -> None:
    """Takes a post off the list; it stays in posts.json under "removed" (nothing is deleted)."""
    with _LOCK:
        data = load(sheet)
        post = _find(data, pid)
        data["posts"].remove(post)
        data["removed"].append(dict(post, removed=datetime.now().isoformat(timespec="seconds")))
        _save(sheet, data)


def problems(sheet: dict, post: dict, pm: dict | None = None) -> list:
    """What would stop the post (empty list: ready to save). pm: the photo map, when the caller
    already has it (reading the expedition's photos is slow); only looked up for developed photos."""
    r, out = rules(), []
    if pm is None and any(kind_of(x) == "photo" for x in post["slides"]):
        pm = _photo_map(sheet)
    for s in post["slides"]:
        if kind_of(s) != "photo":
            if not media_path(sheet, s).is_file():
                out.append(_("{key}: the file is missing.", key=Path(s.get("video") or s.get("file")).name))
            continue
        p = pm.get((s["day"], s["key"]))
        if not p:
            out.append(_("{key}: the developed photo is missing.", key=s["key"]))
        elif not p["ok"]:
            out.append(f"{p['key']}: {p['why']}")
    cap = post.get("caption") or ""
    if len(cap) > r["caption_max"]:
        out.append(_("The caption has {n} characters; Instagram takes up to {max}.", n=len(cap), max=r["caption_max"]))
    tags = len(re.findall(r"(?<!\w)#\w", cap))
    if tags > r["hashtags_max"]:
        out.append(_("The caption has {n} hashtags; Instagram takes up to {max}.", n=tags, max=r["hashtags_max"]))
    if len(post["slides"]) > r["max_slides"]:
        out.append(_("A post takes up to {n} photos.", n=r["max_slides"]))
    return out


# ---------- drawing ----------

def size_of(post: dict) -> tuple:
    w, h = rules()["formats"].get(post.get("format"), (1080, 1350))
    return int(w), int(h)


def _base(path: str, W: int, H: int, s: dict) -> Image.Image:
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    if s.get("fit") == "fit":
        bg = ImageOps.fit(im, (W, H)).filter(ImageFilter.GaussianBlur(40))
        bg = Image.blend(bg, Image.new("RGB", (W, H), (12, 14, 10)), 0.45)
        fg = ImageOps.contain(im, (W, H))
        bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
        return bg
    zoom = float(s.get("zoom") or 1)
    scale = max(W / im.width, H / im.height) * zoom
    cw, ch = W / scale, H / scale                       # the window of the photo that fills the frame
    x0 = (im.width - cw) * float(s.get("ox", 0.5))
    y0 = (im.height - ch) * float(s.get("oy", 0.5))
    return im.resize((W, H), Image.LANCZOS, box=(x0, y0, x0 + cw, y0 + ch))


LIGHT, DARK = (255, 255, 255), (18, 20, 16)
GREEN = (143, 196, 106)


def _wrap(d, text: str, f, width: int) -> list:
    lines = []
    for para in text.split("\n"):
        line = ""
        for w in para.split():
            t = (line + " " + w).strip()
            if line and d.textlength(t, font=f) > width:
                lines.append(line)
                line = w
            else:
                line = t
        lines.append(line)
    return lines


def _text(im: Image.Image, l: dict) -> None:
    from .book import font
    W, H = im.size
    f = font(l["style"], max(8, int(l["size"] * W)))
    d = ImageDraw.Draw(im, "RGBA")
    lines = _wrap(d, l["text"], f, int(W * 0.86))
    asc, desc = f.getmetrics()
    lh = int((asc + desc) * 1.15)
    tw = max((d.textlength(s, font=f) for s in lines), default=0)
    th = lh * len(lines)
    cx, cy = l["x"] * W, l["y"] * H
    x0 = min(max(cx - tw / 2, W * 0.04), W * 0.96 - tw)
    y0 = min(max(cy - th / 2, H * 0.03), H * 0.97 - th)
    ink = LIGHT if l["color"] == "light" else DARK
    if l.get("band"):
        pad = lh * 0.35
        back = (0, 0, 0, 120) if l["color"] == "light" else (255, 255, 255, 150)
        d.rounded_rectangle((x0 - pad, y0 - pad * 0.6, x0 + tw + pad, y0 + th + pad * 0.4), radius=int(pad), fill=back)
    for i, s in enumerate(lines):
        x = cx - d.textlength(s, font=f) / 2
        x = min(max(x, x0), x0 + tw)
        y = y0 + i * lh
        if not l.get("band"):
            shade = (0, 0, 0, 110) if l["color"] == "light" else (255, 255, 255, 110)
            off = max(1, int(l["size"] * W / 22))
            d.text((x + off, y + off), s, font=f, fill=shade)
        d.text((x, y), s, font=f, fill=ink)


def _icon(im: Image.Image, l: dict) -> None:
    W, H = im.size
    s = l["size"] * W
    cx, cy = l["x"] * W, l["y"] * H
    cx = min(max(cx, s / 2), W - s / 2)
    cy = min(max(cy, s / 2), H - s / 2)
    ink = LIGHT if l["color"] == "light" else DARK
    d = ImageDraw.Draw(im, "RGBA")
    P = lambda pts, u=32: [(cx + (x - u / 2) * s / u, cy + (y - u / 2) * s / u) for x, y in pts]
    kind = l["icon"]
    if kind == "natviu":                         # the Natviu mark of the site: a green disc and a leaf-bird
        d.ellipse((cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2), fill=GREEN)
        d.polygon(P([(8, 19), (10, 15), (13, 12.5), (17, 10.6), (20.5, 10.4), (23, 11), (21.2, 11.9), (20.3, 13),
                     (20, 15), (19, 17.6), (16.8, 20), (13.6, 21.6), (11, 21.8), (9.4, 21), (8, 19)]), fill=(18, 21, 15))
        r = s * 1.2 / 32
        ex, ey = P([(19.5, 13.5)])[0]
        d.ellipse((ex - r, ey - r, ex + r, ey + r), fill=GREEN)
    elif kind == "star":
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            rr = s / 2 if i % 2 == 0 else s / 5
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a) + s * 0.04))
        d.polygon(pts, fill=ink)
    elif kind == "heart":
        r = s * 0.26
        d.ellipse((cx - 2 * r, cy - s * 0.38, cx, cy - s * 0.38 + 2 * r), fill=ink)
        d.ellipse((cx, cy - s * 0.38, cx + 2 * r, cy - s * 0.38 + 2 * r), fill=ink)
        d.polygon([(cx - 2 * r + s * 0.01, cy - s * 0.38 + r * 1.25), (cx + 2 * r - s * 0.01, cy - s * 0.38 + r * 1.25),
                   (cx, cy + s * 0.42)], fill=ink)
    elif kind == "pin":
        r = s * 0.3
        top = cy - s * 0.45
        d.ellipse((cx - r, top, cx + r, top + 2 * r), fill=ink)
        d.polygon([(cx - r * 0.92, top + r * 1.35), (cx + r * 0.92, top + r * 1.35), (cx, cy + s * 0.48)], fill=ink)
        hole = r * 0.42
        d.ellipse((cx - hole, top + r - hole, cx + hole, top + r + hole), fill=DARK if ink == LIGHT else LIGHT)
    elif kind == "camera":
        w, h = s, s * 0.66
        x0, y0 = cx - w / 2, cy - h / 2 + s * 0.06
        d.rounded_rectangle((cx - w * 0.2, y0 - s * 0.12, cx + w * 0.2, y0 + s * 0.04), radius=int(s * 0.04), fill=ink)
        d.rounded_rectangle((x0, y0, x0 + w, y0 + h), radius=int(s * 0.1), fill=ink)
        back = DARK if ink == LIGHT else LIGHT
        r = h * 0.32
        d.ellipse((cx - r, y0 + h / 2 - r, cx + r, y0 + h / 2 + r), fill=back)
        r2 = r * 0.6
        d.ellipse((cx - r2, y0 + h / 2 - r2, cx + r2, y0 + h / 2 + r2), fill=ink)


def render(sheet: dict, post: dict, i: int, width: int = 0) -> Image.Image:
    """Slide i of a post as it will be saved (or smaller, with width)."""
    s = post["slides"][i]
    if kind_of(s) == "video":
        raise FileNotFoundError(_("A video has no image to draw."))
    if kind_of(s) == "file":
        path = media_path(sheet, s)
        if not path.is_file():
            raise FileNotFoundError(_("{key}: the file is missing.", key=path.name))
    else:
        p = _photo_map(sheet).get((s["day"], s["key"]))
        if not p:
            raise FileNotFoundError(_("{key}: the developed photo is missing.", key=s["key"]))
        path = p["file"]
    W, H = size_of(post)
    im = _base(path, W, H, s)
    for l in s.get("layers") or []:
        if l["kind"] == "text" and l.get("text", "").strip():
            _text(im, l)
        elif l["kind"] == "icon":
            _icon(im, l)
    if width and width < W:
        im = im.resize((width, round(H * width / W)), Image.LANCZOS)
    return im


# ---------- saving the images, and the agenda ----------

def _folder(sheet: dict) -> Path:
    from .export import localized
    return Path(sheet["destination"]) / localized(rules().get("folder", {"en": "Posts"}))


def post_folder(sheet: dict, post: dict) -> Path:
    from . import book
    stamp = post["when"][:16].replace("T", "_").replace(":", "") if post.get("when") else post["created"][:10]
    s0 = post["slides"][0]
    first = _photo_map(sheet).get((s0.get("day"), s0.get("key"))) or {}
    import unicodedata
    label = first.get("name") or first.get("group_label") or (post.get("note") or "")[:40]
    label = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    name = re.sub(r"[^A-Za-z0-9-]+", "-", label).strip("-") or "post"
    return _folder(sheet) / f"{stamp}_{name}_{post['id']}"


def save_images(sheet: dict, pid: str) -> dict:
    """Writes the post's JPEGs (01.jpg, 02.jpg…) and its caption (caption.txt) to its own folder.
    A folder saved before goes to _to_delete/ first."""
    with _LOCK:
        data = load(sheet)
        post = _find(data, pid)
        bad = problems(sheet, post)
        if bad:
            raise ValueError(" ".join(bad))
        dest = Path(sheet["destination"])
        old = post.get("saved") and dest / post["saved"]
        out = post_folder(sheet, post)
        for f in {old, out} - {None}:
            if f and f.exists():
                trash = dest / "_to_delete" / "Posts" / f"{f.name}_{datetime.now():%Y%m%d-%H%M%S}"
                trash.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(trash))
        out.mkdir(parents=True)
        q = int(rules().get("jpeg_quality", 92))
        files = []
        for i, sl in enumerate(post["slides"]):
            if kind_of(sl) == "video":
                src = media_path(sheet, sl)
                f = out / f"{i + 1:02d}{src.suffix.lower()}"
                shutil.copy2(src, f)
            else:
                f = out / f"{i + 1:02d}.jpg"
                render(sheet, post, i).save(f, "JPEG", quality=q, optimize=True, progressive=True)
            files.append(f.name)
        cap = post.get("caption") or ""
        (out / ("legenda.txt" if language() == "pt" else "caption.txt")).write_text(cap + "\n", encoding="utf-8")
        post["saved"] = str(out.relative_to(dest))
        post["saved_at"] = datetime.now().isoformat(timespec="seconds")
        if post["status"] == "draft":
            post["status"] = "ready"
        _save(sheet, data)
        return dict(folder=str(out), files=files, post=post)


def _ics_text(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics(sheet: dict) -> str:
    """A calendar file with every scheduled post not yet posted, each with a reminder, so the
    phone or computer calendar says when to post."""
    r = rules()
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Natviu//Natviu Studio//EN", "CALSCALE:GREGORIAN"]
    now = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    for p in load(sheet)["posts"]:
        if not p.get("when") or p.get("status") == "posted":
            continue
        start = datetime.fromisoformat(p["when"])
        end = start + timedelta(minutes=15)
        first = (p.get("caption") or "").strip().split("\n")[0][:80]
        where = str(Path(sheet["destination"]) / p["saved"]) if p.get("saved") else ""
        desc = (_("Images: {folder}", folder=where) + "\n\n" if where else "") + (p.get("caption") or "")
        lines += ["BEGIN:VEVENT", f"UID:{p['id']}@natviu-studio", f"DTSTAMP:{now}",
                  f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{end:%Y%m%dT%H%M%S}",
                  "SUMMARY:" + _ics_text(_("Post: {what}", what=first)),
                  "DESCRIPTION:" + _ics_text(desc),
                  "BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER:-PT{int(r.get('reminder_minutes', 30))}M",
                  "DESCRIPTION:" + _ics_text(_("Time to post: {what}", what=first)), "END:VALARM", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def save_ics(sheet: dict) -> Path:
    f = _folder(sheet) / "agenda.ics"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(ics(sheet), encoding="utf-8")
    return f


def cloud_stale(sheet: dict, p: dict, pm: dict) -> bool:
    from .cloud import settings, stale
    return bool(settings().get("url")) and stale(sheet, p, pm)


def view(sheet: dict) -> dict:
    """For the Posts tab: the posts (agenda order: dated first, by date; then the others), the
    photos that can go in a post, and the rules the screen shows."""
    data = load(sheet)
    r = rules()
    all_photos = photos(sheet)
    pm = {(p["day"], p["key"]): p for p in all_photos}
    posts = sorted(data["posts"], key=lambda p: (not p.get("when"), p.get("when") or "", p["created"]))
    for p in posts:
        p["problems"] = problems(sheet, p, pm)
        p["size"] = list(size_of(p))
        p["kinds"] = [kind_of(x) for x in p["slides"]]
        p["cloud_stale"] = cloud_stale(sheet, p, pm) if p.get("cloud") or p["status"] == "approved" else False
        p.setdefault("campaign", "")
        p.setdefault("note", "")
    ph = [dict(day=p["day"], key=p["key"], name=p["name"] or p["group_label"], sci=p["sci"], time=p["time"], place=p["place"],
               ok=p["ok"], why=p["why"]) for p in all_photos]
    return dict(posts=posts, photos=ph, campaigns=data["campaigns"], icons=list(ICONS), styles=list(STYLES), formats=list(r["formats"]),
                max_slides=r["max_slides"], caption_max=r["caption_max"], hashtags_max=r["hashtags_max"],
                folder=str(_folder(sheet)))
