"""Accepted file formats. One place only: the rest of the code asks here.

RAW: Sony (.ARW), Canon (.CR2, .CR3) and Nikon (.NEF). .dng is treated as RAW too.
"""
import io
import struct
from pathlib import Path

RAW = {".arw": "Sony", ".cr2": "Canon", ".cr3": "Canon", ".nef": "Nikon", ".dng": ""}


def is_raw(p) -> bool:
    return Path(str(p)).suffix.lower() in RAW


def raws(folder: Path, pattern: str) -> list:
    """RAW files of any brand inside the folders matching the pattern (e.g. '*_2026-09-06/RAW*')."""
    return sorted(p for p in Path(folder).glob(f"{pattern}/*") if is_raw(p))


def has_raw_sibling(source: str, destinations: dict) -> bool:
    """Is a RAW (any extension) with the same name going to the same place as this .xmp?"""
    base = source[:-4]
    for ext in RAW:
        for e in (ext, ext.upper()):
            d = destinations.get(base + e)
            if d and d.rsplit(".", 1)[0] == destinations[source].rsplit(".", 1)[0]:
                return True
    return False


def _boxes(f, end):
    """Walks the ISO boxes (used by .CR3) between the current position and `end`."""
    while f.tell() + 8 <= end:
        start = f.tell()
        size, kind = struct.unpack(">I4s", f.read(8))
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
        elif size == 0:
            size = end - start
        if size < 8:
            return
        yield kind, start, f.tell(), start + size
        f.seek(start + size)


CR3_UUID = bytes.fromhex("85c0b687820f11e08111f4ce462b6a48")


def exif_cr3(path) -> dict:
    """Reads the EXIF of a Canon .CR3, which exifread does not understand.

    The data is in the CMT1 (camera) and CMT2 (EXIF) boxes, inside moov/uuid.
    Returns a dict with exifread's keys ("Image Model", "EXIF DateTimeOriginal"…).
    """
    import exifread
    tags = {}
    with open(path, "rb") as f:
        f.seek(0, 2)
        total = f.tell()
        f.seek(0)
        for kind, _start, data, end in list(_boxes(f, total)):
            if kind != b"moov":
                continue
            f.seek(data)
            for k2, _s2, d2, e2 in list(_boxes(f, end)):
                if k2 != b"uuid":
                    continue
                f.seek(d2)
                if f.read(16) != CR3_UUID:
                    continue
                for k3, _s3, d3, e3 in list(_boxes(f, e2)):
                    if k3 not in (b"CMT1", b"CMT2"):
                        continue
                    f.seek(d3)
                    read = exifread.process_file(io.BytesIO(f.read(e3 - d3)), details=False)
                    prefix = "Image " if k3 == b"CMT1" else "EXIF "
                    for k, v in read.items():
                        tags[prefix + k.split(" ", 1)[1]] = v
            break
    return tags
