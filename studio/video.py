"""MP4/MOV video metadata in pure Python (no ffprobe).

Reads only the `moov` atom (a few KB, even in a 1 GB file): creation date, duration, size, fps,
codec and, on iPhone, local date (with time zone) and GPS (ISO 6709).
"""
import re
import struct
from datetime import datetime, timedelta, timezone

EPOCH_1904 = datetime(1904, 1, 1, tzinfo=timezone.utc)
CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"udta", b"meta"}


def _children(f, start, end):
    """Yields (type, data_start, end) for the atoms between start and end."""
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        head = f.read(8)
        if len(head) < 8:
            return
        size, kind = struct.unpack(">I4s", head)
        data = pos + 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
            data += 8
        elif size == 0:
            size = end - pos
        if size < 8:
            return
        yield kind, data, min(pos + size, end)
        pos += size


def _read(f, a, b):
    f.seek(a)
    return f.read(b - a)


def _t1904(seconds):
    if not seconds:
        return None
    return EPOCH_1904 + timedelta(seconds=seconds)


def _iso6709(s):
    m = re.match(r"([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)", s)
    return (float(m.group(1)), float(m.group(2))) if m else None


def _meta_keys(f, start, end):
    """QuickTime `meta` atom (keys + ilst): returns {key: text value}."""
    keys, items = [], {}
    # QuickTime 'meta' may have 4 bytes of version/flags before its children
    f.seek(start)
    first = f.read(8)
    start0 = start if len(first) >= 8 and first[4:8] in (b"hdlr", b"keys", b"ilst") else start + 4
    for kind, a, b in _children(f, start0, end):
        if kind == b"keys":
            d = _read(f, a, b)
            n = struct.unpack(">I", d[4:8])[0]
            p = 8
            for _ in range(n):
                size = struct.unpack(">I", d[p:p + 4])[0]
                keys.append(d[p + 8:p + size].decode("utf-8", "replace"))
                p += size
        elif kind == b"ilst":
            for t2, a2, b2 in _children(f, a, b):
                idx = struct.unpack(">I", t2)[0] - 1
                for t3, a3, b3 in _children(f, a2, b2):
                    if t3 == b"data":
                        items[idx] = _read(f, a3 + 8, b3).decode("utf-8", "replace")
    return {keys[i]: v for i, v in items.items() if i < len(keys)}


def read_video(path: str) -> dict:
    r = {"codec": "", "width": "", "height": "", "fps": "", "duration_s": "",
         "created_utc": "", "local_datetime": "", "tz": "", "gps_lat": "", "gps_lon": "",
         "model": "", "lens": ""}
    with open(path, "rb") as f:
        f.seek(0, 2)
        total = f.tell()
        moov = None
        for kind, a, b in _children(f, 0, total):
            if kind == b"moov":
                moov = (a, b)
                break
        if not moov:
            return r
        for kind, a, b in _children(f, *moov):
            if kind == b"mvhd":
                d = _read(f, a, b)
                if d[0] == 1:
                    created, _, scale, dur = struct.unpack(">QQIQ", d[4:32])
                else:
                    created, _, scale, dur = struct.unpack(">IIII", d[4:20])
                dt = _t1904(created)
                if dt and dt.year > 1990:
                    r["created_utc"] = dt.strftime("%Y-%m-%dT%H:%M:%S")
                if scale:
                    r["duration_s"] = round(dur / scale, 2)
            elif kind == b"trak":
                _trak(f, a, b, r)
            elif kind == b"meta":
                kv = _meta_keys(f, a, b)
                cd = kv.get("com.apple.quicktime.creationdate")
                if cd:
                    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)([+-]\d\d):?(\d\d)", cd)
                    if m:
                        r["local_datetime"] = m.group(1)
                        r["tz"] = f"{m.group(2)}:{m.group(3)}"
                loc = kv.get("com.apple.quicktime.location.ISO6709")
                if loc and _iso6709(loc):
                    r["gps_lat"], r["gps_lon"] = _iso6709(loc)
                model = kv.get("com.apple.quicktime.model")
                if model:
                    r["model"] = model
            elif kind == b"udta":
                for t2, a2, b2 in _children(f, a, b):
                    if t2 == b"\xa9xyz" and not r["gps_lat"]:
                        g = _iso6709(_read(f, a2 + 4, b2).decode("latin-1"))
                        if g:
                            r["gps_lat"], r["gps_lon"] = g
    return r


def _trak(f, start, end, r):
    tkhd = None
    is_video = False
    for kind, a, b in _children(f, start, end):
        if kind == b"tkhd":
            tkhd = _read(f, a, b)
        elif kind == b"mdia":
            for t2, a2, b2 in _children(f, a, b):
                if t2 == b"hdlr":
                    is_video = _read(f, a2 + 8, a2 + 12) == b"vide"
                elif t2 == b"mdhd" and is_video:
                    d = _read(f, a2, b2)
                    if d[0] == 1:
                        scale, dur = struct.unpack(">IQ", d[20:32])
                    else:
                        scale, dur = struct.unpack(">II", d[12:20])
                    r["_mdhd"] = (scale, dur)
                elif t2 == b"minf" and is_video:
                    for t3, a3, b3 in _children(f, a2, b2):
                        if t3 == b"stbl":
                            for t4, a4, b4 in _children(f, a3, b3):
                                if t4 == b"stsd":
                                    r["codec"] = _read(f, a4 + 12, a4 + 16).decode("latin-1")
                                elif t4 == b"stts":
                                    d = _read(f, a4, b4)
                                    n = struct.unpack(">I", d[4:8])[0]
                                    samples, p = 0, 8
                                    for _ in range(n):
                                        c, _dl = struct.unpack(">II", d[p:p + 8])
                                        samples += c
                                        p += 8
                                    r["_samples"] = samples
    if is_video and tkhd:
        off = 76 if tkhd[0] == 0 else 88
        w, h = struct.unpack(">II", tkhd[off:off + 8])
        r["width"], r["height"] = w >> 16, h >> 16
        scale_dur = r.pop("_mdhd", None)
        samples = r.pop("_samples", None)
        if scale_dur and scale_dur[1] and samples:
            r["fps"] = round(samples / (scale_dur[1] / scale_dur[0]), 2)
