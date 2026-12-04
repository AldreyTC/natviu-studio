"""Formatos de arquivo aceitos. Um lugar só: o resto do código pergunta aqui.

RAW: Sony (.ARW), Canon (.CR2, .CR3) e Nikon (.NEF). O .dng é tratado como RAW também.
"""
import io
import struct
from pathlib import Path

RAW = {".arw": "Sony", ".cr2": "Canon", ".cr3": "Canon", ".nef": "Nikon", ".dng": ""}


def eh_raw(p) -> bool:
    return Path(str(p)).suffix.lower() in RAW


def raws(pasta: Path, padrao: str) -> list:
    """RAW de qualquer marca que casam com o padrão de pastas (ex.: '*_2026-09-06/RAW*')."""
    return sorted(p for p in Path(pasta).glob(f"{padrao}/*") if eh_raw(p))


def irmao(origem: str, destinos: dict) -> bool:
    """O .xmp tem um RAW (de qualquer extensão) indo para o mesmo lugar?"""
    base = origem[:-4]
    for ext in RAW:
        for e in (ext, ext.upper()):
            d = destinos.get(base + e)
            if d and d.rsplit(".", 1)[0] == destinos[origem].rsplit(".", 1)[0]:
                return True
    return False


def _caixas(f, fim):
    """Percorre as caixas (formato ISO, usado no .CR3) entre a posição atual e `fim`."""
    while f.tell() + 8 <= fim:
        ini = f.tell()
        tam, tipo = struct.unpack(">I4s", f.read(8))
        if tam == 1:
            tam = struct.unpack(">Q", f.read(8))[0]
        elif tam == 0:
            tam = fim - ini
        if tam < 8:
            return
        yield tipo, ini, f.tell(), ini + tam
        f.seek(ini + tam)


CR3_UUID = bytes.fromhex("85c0b687820f11e08111f4ce462b6a48")


def exif_cr3(caminho) -> dict:
    """Lê o EXIF do .CR3 (Canon), que o exifread não entende.

    Os dados ficam nas caixas CMT1 (dados da câmera) e CMT2 (EXIF), dentro de moov/uuid.
    Devolve um dicionário com as mesmas chaves do exifread ("Image Model", "EXIF DateTimeOriginal"…).
    """
    import exifread
    tags = {}
    with open(caminho, "rb") as f:
        f.seek(0, 2)
        total = f.tell()
        f.seek(0)
        for tipo, ini, dados, fim in list(_caixas(f, total)):
            if tipo != b"moov":
                continue
            f.seek(dados)
            for t2, i2, d2, f2 in list(_caixas(f, fim)):
                if t2 != b"uuid":
                    continue
                f.seek(d2)
                if f.read(16) != CR3_UUID:
                    continue
                for t3, i3, d3, f3 in list(_caixas(f, f2)):
                    if t3 not in (b"CMT1", b"CMT2"):
                        continue
                    f.seek(d3)
                    lidas = exifread.process_file(io.BytesIO(f.read(f3 - d3)), details=False)
                    prefixo = "Image " if t3 == b"CMT1" else "EXIF "
                    for k, v in lidas.items():
                        tags[prefixo + k.split(" ", 1)[1]] = v
            break
    return tags
