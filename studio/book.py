"""The expedition book (phase 7): one printable A4 PDF made from an expedition.

  - cover: the expedition's title, dates, number of days, species and photos, one big photo;
  - one section per day: date and places, then the edited photos of the day (5★ and developed),
    2 or 4 per page, each with species (common and scientific name), place and time;
  - at the end, the species of the trip (first day seen, page of the photo) and, apart, the other
    animals; photos from places marked as captive carry a mark.

Only what Studio already has: the itinerary, triage.csv (time and place), species.json and
groups.json (the user's names), develop.json (the exported JPEGs), the sheet's captive places.
Pages are drawn with Pillow and written as PDF one page at a time (JpegPdf: each page is one JPEG,
so memory stays low even for a long trip). Text uses a font
already on the computer (Georgia or Arial on Mac and Windows, DejaVu on Linux).
"""
from __future__ import annotations
import csv
import os
from datetime import date
from pathlib import Path

import yaml
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .i18n import _, language
from .paths import RULES, WORK

DPI = 200
W = 1654                             # 21 cm at 200 dpi: the width of both sizes
SIZES = {"a4": 2339, "square": 1654}  # page height of each size, at 200 dpi (A4; 21 × 21 cm)
PER_PAGE = (1, 2, 4)
M = 140                              # margin
INK, SOFT, LINE = (24, 22, 18), (110, 104, 94), (200, 194, 184)

MONTHS = {"pt": ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
                 "outubro", "novembro", "dezembro"],
          "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                 "October", "November", "December"]}


# ---------- fonts ----------

def _font_dirs() -> list:
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    return [Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"), win,
            Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu")]


FACES = {   # style → candidate files, first found wins
    "serif": ["Georgia.ttf", "georgia.ttf", "DejaVuSerif.ttf", "Arial.ttf", "arial.ttf", "DejaVuSans.ttf"],
    "serif_bold": ["Georgia Bold.ttf", "georgiab.ttf", "DejaVuSerif-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
    "serif_italic": ["Georgia Italic.ttf", "georgiai.ttf", "DejaVuSerif-Italic.ttf", "Arial Italic.ttf", "ariali.ttf", "DejaVuSans-Oblique.ttf"],
    "sans": ["Arial.ttf", "arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"],
}
_fonts: dict = {}


def font(style: str, size: int):
    key = (style, size)
    if key not in _fonts:
        path = next((d / n for n in FACES[style] for d in _font_dirs() if (d / n).is_file()), None)
        _fonts[key] = ImageFont.truetype(str(path), size) if path else ImageFont.load_default(size)
    return _fonts[key]


# ---------- what goes in the book ----------

def _read_json(f: Path, empty):
    import json
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else empty
    except ValueError:
        return empty


def long_date(day: str, lang: str) -> str:
    d = date.fromisoformat(day)
    m = MONTHS.get(lang, MONTHS["en"])[d.month - 1]
    return f"{d.day} de {m} de {d.year}" if lang == "pt" else f"{m} {d.day}, {d.year}"


def trip_title(sheet: dict, lang: str) -> str:
    """"Pará · setembro de 2026" from the trip's state and first day (as the app's header), not the folder code."""
    try:
        d = date.fromisoformat(str(sheet.get("start")))
    except ValueError:
        return pretty(sheet.get("expedition", ""))
    m = MONTHS.get(lang, MONTHS["en"])[d.month - 1]
    when = f"{m} de {d.year}" if lang == "pt" else f"{m} {d.year}"
    place = sheet.get("state") or sheet.get("country") or ""
    return f"{place} · {when}" if place else when


def pretty(place: str) -> str:
    return (place or "").replace("-", " ").replace("_", " ").strip()


def collect(sheet: dict) -> dict:
    """{days: [{day, places, photos: [...]}], species: {...}} from what Studio already wrote."""
    from . import develop as dv
    from . import groups as G
    from .library import day_folders
    from .species import entry, translate
    lang = language()
    dest = Path(sheet["destination"])
    captive = {str(p) for p in sheet.get("captive_places") or []}
    itinerary = {str(d["date"]): d for d in sheet.get("itinerary", [])}
    days = []
    for day in sorted(day_folders(sheet)):
        w = dest / WORK / day
        ids = _read_json(w / "ids.json", {})
        cc = ids.get("country", "") or sheet.get("country_code", "")
        names = _read_json(w / "species.json", {})
        groups = _read_json(w / "groups.json", {})
        captions = _read_json(w / CAPTIONS, {})
        data = dv.load(sheet, day)
        auto = _read_json(w / "ratings.json", {})
        tri = {}
        if (w / "triage.csv").exists():
            with open(w / "triage.csv", encoding="utf-8") as fh:
                tri = {Path(r["file"]).stem: r for r in csv.DictReader(fh)}
        photos = []
        for k in dv.to_develop(sheet, day, 5):
            files = data.get(k, {}).get("exported", {}).get("files") or []
            jpg = dest / files[0] if files else None
            if not jpg or not jpg.is_file():
                continue                                  # not developed yet: not in the book
            r = tri.get(k, {})
            name, group = names.get(k, ""), groups.get(k, "")
            e = entry(name, cc) if name and not group else None
            shown = translate(name, cc, lang) if e else (G.local_name(name, group, cc, lang) if group else name)
            place = r.get("place", "")
            score = next((v.get("score") or 0 for f, v in auto.items() if Path(f).stem == k), 0)
            photos.append(dict(key=k, file=str(jpg), name=shown, sci=e["sci"] if e else "", group=group,
                               group_label=G.label(group, lang) if group else "", place=place,
                               time=(r.get("datetime") or "")[11:16], captive=place in captive, score=float(score or 0), day=day,
                               caption=str(captions.get(k) or "")))
        photos.sort(key=lambda p: (p["time"], p["key"]))
        it = itinerary.get(day, {})
        places = [s.get("place") for s in it.get("segments", []) if s.get("place")] or [it.get("folder", "")]
        places = list(dict.fromkeys(p for p in places if p))
        days.append(dict(day=day, places=places, photos=photos))
    return dict(days=days)


CAPTIONS = "captions.json"           # the user's own captions of one day: {key: text}
CAPTION_MAX = 160


def save_caption(sheet: dict, day: str, key: str, text: str) -> str:
    """Keeps (or, when empty, removes) the user's caption of one photo; returns the text kept."""
    import json
    f = Path(sheet["destination"]) / WORK / day / CAPTIONS
    caps = _read_json(f, {})
    text = " ".join((text or "").split())[:CAPTION_MAX]
    if text:
        caps[key] = text
    else:
        caps.pop(key, None)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(caps, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)
    return text


def summary(sheet: dict) -> dict:
    """For the Book screen: days, photos, species and pages, without drawing anything."""
    c = collect(sheet)
    birds = {p["sci"] for d in c["days"] for p in d["photos"] if p["sci"]}
    n = sum(len(d["photos"]) for d in c["days"])
    return dict(days=len(c["days"]), days_with_photos=sum(1 for d in c["days"] if d["photos"]),
                photos=n, species=len(birds), others=len({p["name"] for d in c["days"] for p in d["photos"] if p["group"]}),
                missing=[d["day"] for d in c["days"] if not d["photos"]],
                pages={pp: _page_count(c, pp) for pp in (2, 4)},       # A4, by day (as before)
                pages_by={z: {o: {pp: _page_count(c, pp, o, z) for pp in PER_PAGE} for o in ORDERS} for z in SIZES}, file=str(out_file(sheet)) if out_file(sheet).exists() else "",
                covers=[dict(key=p["key"], name=p["name"] or p["group_label"], day=d["day"])
                        for d in c["days"] for p in sorted(d["photos"], key=lambda p: -p["score"])],
                book_photos=[dict(key=p["key"], day=d["day"], name=p["name"] or p["group_label"], time=p["time"],
                             caption=p["caption"]) for d in c["days"] for p in d["photos"]],
                best=(default_cover([p for d in c["days"] for p in d["photos"]]) or {}).get("key", ""))


def default_cover(photos: list):
    """The cover photo when the user picks none: the best-scored bird (another animal only if there
    is no bird)."""
    birds = [p for p in photos if not p["group"]]
    return max(birds or photos, key=lambda p: p["score"], default=None)


ORDERS = ("day", "species")


def _sections(days: list, order: str, lang: str) -> list:
    """The body of the book as sections, each opening with a heading: one per day, or one with all
    the photos by species (birds from A to Z, then the other animals, then those still unnamed)."""
    if order != "species":
        return [dict(label=_("Day {n}", n=n).upper(), title=long_date(d["day"], lang),
                     sub=" · ".join(pretty(p) for p in d["places"]), photos=d["photos"], dated=False)
                for n, d in enumerate(days, 1)]
    photos = [p for d in days for p in d["photos"]]
    photos.sort(key=lambda p: (2 if not p["name"] else 1 if p["group"] else 0,
                               (p["group_label"] if p["group"] else "").lower(), p["name"].lower(), p["day"], p["time"]))
    first, last = days[0]["day"], days[-1]["day"]
    return [dict(label=_("The species").upper(), title=_("From A to Z"),
                 sub=long_date(first, lang) + ("" if first == last else " – " + long_date(last, lang)),
                 photos=photos, dated=True)]


def _page_count(c: dict, per_page: int, order: str = "day", size: str = "a4") -> int:
    from math import ceil
    days = [d for d in c["days"] if d["photos"]]
    if not days:
        return 0
    body = sum(max(1, ceil(len(s["photos"]) / per_page)) for s in _sections(days, order, "en"))
    # the same lines as the species list in build(): a heading, the birds, then the other animals
    photos = [p for d in c["days"] for p in d["photos"]]
    birds = {p["sci"] or p["name"] for p in photos if p["name"] and not p["group"]}
    others = {(p["name"] or p["group_label"], p["group_label"]) for p in photos if p["group"]}
    lines = [("h", None)] + [("b", None)] * len(birds) + ([("gap", None), ("h", None)] + [("o", None)] * len(others) if others else [])
    return 1 + body + len(_list_pages(lines, SIZES.get(size, SIZES["a4"])))


def out_file(sheet: dict) -> Path:
    from .export import localized
    names = yaml.safe_load(open(RULES / "names.yaml", encoding="utf-8"))
    folder = localized(names.get("book_folder", {"en": "Book"}))
    return Path(sheet["destination"]) / folder / f"{sheet.get('expedition', 'expedition')}.pdf"


PREVIEW_SIDE = 900                   # page width of the on-screen preview, in pixels


def preview_dir(sheet: dict) -> Path:
    """The pages of the on-screen preview (cached images Studio made; rebuilt on demand)."""
    return Path(sheet["destination"]) / WORK / "book_preview"


# ---------- a small PDF writer: one JPEG per page ----------

class JpegPdf:
    """Writes pages as they come; Pillow's own PDF append rewrites every earlier page each time."""

    def __init__(self, path: Path):
        self.f = open(path, "wb")
        self.offsets, self.kids = {}, []
        self.f.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        self.next = 3                                     # 1 catalog, 2 page tree

    def _obj(self, n: int, body: bytes, stream: bytes | None = None):
        self.offsets[n] = self.f.tell()
        self.f.write(b"%d 0 obj\n" % n + body)
        if stream is not None:
            self.f.write(b"\nstream\n" + stream + b"\nendstream")
        self.f.write(b"\nendobj\n")

    def add(self, img: Image.Image, quality: int = 88):
        import io
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=quality, dpi=(DPI, DPI))
        w_pt, h_pt = img.width * 72 / DPI, img.height * 72 / DPI
        page, content, image = self.next, self.next + 1, self.next + 2
        self.next += 3
        self._obj(image, b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
                         b"/BitsPerComponent 8 /Filter /DCTDecode /Length %d >>" % (img.width, img.height, buf.tell()),
                  buf.getvalue())
        draw = b"q %.2f 0 0 %.2f 0 0 cm /Im Do Q" % (w_pt, h_pt)
        self._obj(content, b"<< /Length %d >>" % len(draw), draw)
        self._obj(page, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                        b"/Resources << /XObject << /Im %d 0 R >> >> >>" % (w_pt, h_pt, content, image))
        self.kids.append(page)

    def __del__(self):
        # a build that stopped half way (an unreadable JPEG) must not keep the .part file locked on Windows
        if not self.f.closed:
            self.f.close()

    def close(self):
        self._obj(2, b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(self.kids), b" ".join(b"%d 0 R" % k for k in self.kids)))
        self._obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
        xref = self.f.tell()
        n = self.next
        self.f.write(b"xref\n0 %d\n0000000000 65535 f \n" % n)
        for i in range(1, n):
            self.f.write(b"%010d 00000 n \n" % self.offsets[i])
        self.f.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (n, xref))
        self.f.close()


# ---------- drawing ----------

def _text_w(d: ImageDraw.ImageDraw, s: str, f) -> int:
    return int(d.textlength(s, font=f))


def _fit(d, s: str, f, width: int) -> str:
    if _text_w(d, s, f) <= width:
        return s
    while s and _text_w(d, s + "…", f) > width:
        s = s[:-1]
    return s + "…"


def _photo(path: str, box_w: int, box_h: int) -> Image.Image:
    with Image.open(path) as im:
        im.draft("RGB", (box_w, box_h))           # a JPEG is decoded at a smaller size: faster, less memory
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((box_w, box_h), Image.LANCZOS)
        return im.copy()


def _footer(d, page: int, title: str, H: int):
    f = font("sans", 26)
    d.line((M, H - M + 30, W - M, H - M + 30), fill=LINE, width=2)
    d.text((M, H - M + 48), _fit(d, title, f, W - 2 * M - 120), font=f, fill=SOFT)
    s = str(page)
    d.text((W - M - _text_w(d, s, f), H - M + 48), s, font=f, fill=SOFT)


def _caption(d, p: dict, x: int, y: int, width: int, big: bool, dated: bool = False) -> None:
    f1, f2, f3 = font("serif_bold", 40 if big else 32), font("serif_italic", 32 if big else 26), font("sans", 28 if big else 24)
    name = p["name"] or _("Species pending")
    if p["group"] and p["name"] != p["group_label"]:
        name = f"{name} ({p['group_label'].lower()})"
    d.text((x, y), _fit(d, name, f1, width), font=f1, fill=INK)
    y += int(f1.size * 1.3)
    if p["sci"]:
        d.text((x, y), _fit(d, p["sci"], f2, width), font=f2, fill=INK)
        y += int(f2.size * 1.3)
    when = f"{p['day'][8:10]}/{p['day'][5:7]} {p['time']}".strip() if dated else p["time"]
    where = " · ".join(s for s in (pretty(p["place"]), when) if s)
    if p["captive"]:
        where += " · " + _("captive")
    d.text((x, y), _fit(d, where, f3, width), font=f3, fill=SOFT)
    if p.get("caption"):
        y += int(f3.size * 1.5)
        f4 = font("serif_italic", 30 if big else 25)
        lines = _wrap(d, p["caption"], f4, width)
        if len(lines) > 2:
            lines = [lines[0], _fit(d, " ".join(lines[1:]), f4, width)]
        for line in lines:
            d.text((x, y), line, font=f4, fill=INK)
            y += int(f4.size * 1.3)


CAPTION_H = {True: 170, False: 140}
OWN_CAPTION_H = {True: 100, False: 85}   # room for two lines of the user's own caption


def _section_pages(sec: dict, per_page: int, H: int):
    """Yields (Image, photos on it) for the pages of one section (a day, or all by species). H: the
    page height (A4 or square). On a square page two photos stand side by side, not one above."""
    photos = sec["photos"]
    head_h = 230
    for start in range(0, len(photos), per_page):
        page = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(page)
        top = M
        if start == 0:
            d.text((M, top), sec["label"], font=font("sans", 30), fill=SOFT)
            d.text((M, top + 44), sec["title"], font=font("serif_bold", 64), fill=INK)
            d.text((M, top + 130), _fit(d, sec["sub"], font("serif_italic", 36), W - 2 * M),
                   font=font("serif_italic", 36), fill=SOFT)
            top += head_h
        chunk = photos[start:start + per_page]
        area_h = H - M - top - 40
        if per_page > 1:
            # the same photo size on every page of the book: the room left on a page with a heading;
            # on the other pages the photos are centred in the extra room
            first = H - M - (M + head_h) - 40
            top += (area_h - first) // 2
            area_h = first
        if per_page == 1:
            cells = [(M, top, W - 2 * M, area_h)]
        elif per_page == 2 and H > W:
            cells = [(M, top + i * area_h // 2, W - 2 * M, area_h // 2) for i in range(2)]
            if len(chunk) == 1:                 # the last photo alone: in the middle of the page
                cells = [(M, top + area_h // 4, W - 2 * M, area_h // 2)]
        elif per_page == 2:
            cw = (W - 2 * M - 60) // 2
            cells = [(M + i * (cw + 60), top, cw, area_h) for i in range(2)]
            if len(chunk) == 1:
                cells = [(M + (W - 2 * M - cw) // 2, top, cw, area_h)]
        else:
            cw, ch = (W - 2 * M - 60) // 2, area_h // 2
            cells = [(M + (i % 2) * (cw + 60), top + (i // 2) * ch, cw, ch) for i in range(4)]
            mid = M + (W - 2 * M - cw) // 2
            if len(chunk) == 1:
                cells = [(mid, top + ch // 2, cw, ch)]
            elif len(chunk) == 3:               # the third one centred under the first two
                cells[2] = (mid, top + ch, cw, ch)
        big = per_page <= 2
        cap_h = CAPTION_H[big] + (OWN_CAPTION_H[big] if any(p["caption"] for p in chunk) else 0)
        for p, (x, y, cw, ch) in zip(chunk, cells):
            img = _photo(p["file"], cw, ch - cap_h - 30)
            page.paste(img, (x + (cw - img.width) // 2, y))
            left = x + (cw - img.width) // 2
            _caption(d, p, left, y + img.height + 20, x + cw - left, big, sec["dated"])
        yield page, chunk


LINE_H = {"h": 90, "gap": 40, "b": 52, "o": 52}       # height of each line of the species list


def _list_pages(lines: list, H: int) -> list:
    """The species list cut into pages by the height of its lines (the footer stays clear)."""
    pages, page, y = [], [], M
    for line in lines:
        step = LINE_H[line[0]]
        if page and y + step > H - M:
            pages.append(page)
            page, y = [], M
        if not page and line[0] == "gap":
            continue                                # no blank line at the top of a page
        page.append(line)
        y += step
    if page:
        pages.append(page)
    return pages


def build(sheet: dict, per_page: int = 2, cover: str = "", progress=None, preview: bool = False,
          order: str = "day", cover_text: str = "", size: str = "a4") -> dict:
    """Draws the book and writes it to <expedition>/Book/<expedition>.pdf (an older one goes to
    _to_delete/). per_page: 1, 2 or 4 photos a page. size: "a4" or "square" (21 × 21 cm). preview=True: the same pages, smaller, as JPEGs in
    _studio/book_preview/ to show on screen; no PDF is written. order: "day" (a chapter a day) or
    "species" (A to Z, each caption with its date). cover_text: a line of the user's under the title."""
    from .develop import keep_old
    if per_page not in PER_PAGE:
        per_page = 2
    size = size if size in SIZES else "a4"
    H = SIZES[size]
    lang = language()
    c = collect(sheet)
    days = [d for d in c["days"] if d["photos"]]
    if not days:
        raise RuntimeError(_("No developed 5★ photo yet. Develop and export some photos first."))
    all_photos = [p for d in days for p in d["photos"]]
    title = sheet.get("title") or ""
    if not title or title == sheet.get("expedition"):      # the folder code is the default title
        title = trip_title(sheet, lang)
    order = order if order in ORDERS else "day"
    cover_text = " ".join((cover_text or "").split())[:200]
    total = _page_count(c, per_page, order, size)
    f = out_file(sheet)
    dest = Path(sheet["destination"])
    tmp = f.with_name(f.stem + ".part.pdf")
    pages = 0
    if preview:
        pdf, shown = None, preview_dir(sheet)
        shown.mkdir(parents=True, exist_ok=True)
        for old in shown.glob("page-*.jpg"):
            old.unlink()
    else:
        f.parent.mkdir(parents=True, exist_ok=True)
        pdf = JpegPdf(tmp)

    def add(img: Image.Image):
        nonlocal pages
        if pdf is None:
            small = img.resize((PREVIEW_SIDE, round(PREVIEW_SIDE * H / W)), Image.LANCZOS)
            small.save(shown / f"page-{pages + 1:03d}.jpg", quality=82)
        else:
            pdf.add(img)
        pages += 1
        if progress:
            progress(min(pages, total), total)

    # cover
    birds = {}
    for n, d in enumerate(days, 1):
        for p in d["photos"]:
            if p["name"] and not p["group"]:
                birds.setdefault(p["sci"] or p["name"], dict(name=p["name"], sci=p["sci"], day=d["day"], page=None))
    page = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(page)
    best = next((p for p in all_photos if p["key"] == cover), None) or default_cover(all_photos)
    ft, fc = font("serif_bold", 96), font("serif_italic", 52)
    def two(text, f):                      # at most two lines; a longer text ends in "…"
        lines = _wrap(dr, text, f, W - 2 * M)
        return lines if len(lines) <= 2 else [lines[0], _fit(dr, " ".join(lines[1:]), f, W - 2 * M)]
    t_lines = two(title, ft)
    c_lines = two(cover_text, fc) if cover_text else []
    text_h = 90 + 112 * len(t_lines) + (66 * len(c_lines) + 20 if c_lines else 0) + 160 + 80
    img = _photo(best["file"], W - 2 * M, min(int(H * 0.55), H - 2 * M - 40 - text_h))
    page.paste(img, ((W - img.width) // 2, M + 40))
    y = M + 40 + img.height + 90
    for line in t_lines:
        dr.text((M, y), line, font=ft, fill=INK)
        y += 112
    if c_lines:
        for line in c_lines:
            dr.text((M, y + 10), line, font=fc, fill=INK)
            y += 66
        y += 20
    first, last = days[0]["day"], days[-1]["day"]
    dr.text((M, y + 20), long_date(first, lang) + ("" if first == last else " – " + long_date(last, lang)),
            font=font("serif_italic", 44), fill=SOFT)
    stats = (_("1 day · {s} species · {p} photos", s=len(birds), p=len(all_photos)) if len(days) == 1
             else _("{d} days · {s} species · {p} photos", d=len(days), s=len(birds), p=len(all_photos)))
    dr.text((M, y + 100), stats, font=font("sans", 36), fill=INK)
    dr.text((M, H - M), _("Natviu Studio"), font=font("sans", 28), fill=SOFT)
    add(page)

    # the photos: a chapter a day, or all by species
    for sec in _sections(days, order, lang):
        for img, chunk in _section_pages(sec, per_page, H):
            _footer(ImageDraw.Draw(img), pages + 1, title, H)
            for p in chunk:
                b = birds.get(p["sci"] or p["name"])
                if b and b["page"] is None and not p["group"]:
                    b["page"] = pages + 1
            add(img)

    # species list, then other animals
    rows = sorted(birds.values(), key=lambda b: b["name"].lower())
    others = sorted({(p["name"] or p["group_label"], p["group_label"]) for p in all_photos if p["group"]})
    lines = [("h", _("Species of the trip ({n})", n=len(rows)))] + [("b", b) for b in rows]
    if others:
        lines += [("gap", None), ("h", _("Other animals and subjects"))] + [("o", o) for o in others]
    for chunk in _list_pages(lines, H):
        page = Image.new("RGB", (W, H), "white")
        dr = ImageDraw.Draw(page)
        y = M
        for kind, v in chunk:
            if kind == "h":
                dr.text((M, y), v, font=font("serif_bold", 48), fill=INK)
                y += 90
            elif kind == "gap":
                y += 40
            elif kind == "b":
                fn, fs = font("serif", 30), font("serif_italic", 28)
                dr.text((M, y), _fit(dr, v["name"], fn, 620), font=fn, fill=INK)
                dr.text((M + 640, y + 2), _fit(dr, v["sci"], fs, 520), font=fs, fill=SOFT)
                right = f"{v['day'][8:10]}/{v['day'][5:7]}" + (f" · p. {v['page']}" if v["page"] else "")
                fr = font("sans", 26)
                dr.text((W - M - _text_w(dr, right, fr), y + 4), right, font=fr, fill=SOFT)
                y += 52
            else:
                fn = font("serif", 30)
                dr.text((M, y), _fit(dr, v[0], fn, 900), font=fn, fill=INK)
                if v[1] != v[0]:                # "Réptil", not "Réptil · Réptil"
                    fr = font("sans", 26)
                    dr.text((W - M - _text_w(dr, v[1], fr), y + 4), v[1], font=fr, fill=SOFT)
                y += 52
        _footer(dr, pages + 1, title, H)
        add(page)

    if pdf is None:
        return dict(pages=pages, photos=len(all_photos), species=len(birds), per_page=per_page, size=size,
                    cover=best["key"], preview=True)
    pdf.close()
    keep_old(dest, f)
    tmp.replace(f)
    return dict(file=str(f), pages=pages, photos=len(all_photos), species=len(birds))


def _wrap(d, s: str, f, width: int) -> list:
    out, cur = [], ""
    words = []
    for word in s.split():                    # a word wider than the line (a link) is cut into pieces
        while _text_w(d, word, f) > width and len(word) > 1:
            n = len(word) - 1
            while n > 1 and _text_w(d, word[:n], f) > width:
                n -= 1
            words.append(word[:n])
            word = word[n:]
        words.append(word)
    for word in words:
        t = f"{cur} {word}".strip()
        if cur and _text_w(d, t, f) > width:
            out.append(cur)
            cur = word
        else:
            cur = t
    return out + ([cur] if cur else [])
