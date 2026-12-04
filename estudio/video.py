"""Leitura de metadados de vídeo MP4/MOV em Python puro (sem ffprobe).

Lê só o átomo `moov` (poucos KB, mesmo em arquivo de 1 GB): data de criação, duração,
dimensões, fps, codec e, no iPhone, data local (com fuso) e GPS (ISO 6709).
"""
import re
import struct
from datetime import datetime, timedelta, timezone

EPOCH_1904 = datetime(1904, 1, 1, tzinfo=timezone.utc)
CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"udta", b"meta"}


def _filhos(f, ini, fim):
    """Itera (tipo, inicio_dados, fim) dos átomos entre ini e fim."""
    pos = ini
    while pos + 8 <= fim:
        f.seek(pos)
        cab = f.read(8)
        if len(cab) < 8:
            return
        tam, tipo = struct.unpack(">I4s", cab)
        dados = pos + 8
        if tam == 1:
            tam = struct.unpack(">Q", f.read(8))[0]
            dados += 8
        elif tam == 0:
            tam = fim - pos
        if tam < 8:
            return
        yield tipo, dados, min(pos + tam, fim)
        pos += tam


def _ler(f, a, b):
    f.seek(a)
    return f.read(b - a)


def _t1904(seg):
    if not seg:
        return None
    return EPOCH_1904 + timedelta(seconds=seg)


def _iso6709(s):
    m = re.match(r"([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)", s)
    return (float(m.group(1)), float(m.group(2))) if m else None


def _meta_keys(f, ini, fim):
    """Átomo `meta` do QuickTime (keys + ilst): devolve {chave: valor texto}."""
    keys, itens = [], {}
    # 'meta' do QuickTime pode ter 4 bytes de versão/flags antes dos filhos
    f.seek(ini)
    primeiros = f.read(8)
    if len(primeiros) >= 8 and primeiros[4:8] in (b"hdlr", b"keys", b"ilst"):
        ini0 = ini
    else:
        ini0 = ini + 4
    for tipo, a, b in _filhos(f, ini0, fim):
        if tipo == b"keys":
            d = _ler(f, a, b)
            n = struct.unpack(">I", d[4:8])[0]
            p = 8
            for _ in range(n):
                tam = struct.unpack(">I", d[p:p + 4])[0]
                keys.append(d[p + 8:p + tam].decode("utf-8", "replace"))
                p += tam
        elif tipo == b"ilst":
            for t2, a2, b2 in _filhos(f, a, b):
                idx = struct.unpack(">I", t2)[0] - 1
                for t3, a3, b3 in _filhos(f, a2, b2):
                    if t3 == b"data":
                        itens[idx] = _ler(f, a3 + 8, b3).decode("utf-8", "replace")
    return {keys[i]: v for i, v in itens.items() if i < len(keys)}


def ler_video(caminho: str) -> dict:
    r = {"codec": "", "largura": "", "altura": "", "fps": "", "duracao_s": "",
         "criacao_utc": "", "data_local": "", "fuso": "", "gps_lat": "", "gps_lon": "",
         "modelo": "", "lente": ""}
    with open(caminho, "rb") as f:
        f.seek(0, 2)
        total = f.tell()
        moov = None
        for tipo, a, b in _filhos(f, 0, total):
            if tipo == b"moov":
                moov = (a, b)
                break
        if not moov:
            return r
        for tipo, a, b in _filhos(f, *moov):
            if tipo == b"mvhd":
                d = _ler(f, a, b)
                ver = d[0]
                if ver == 1:
                    cria, _, esc, dur = struct.unpack(">QQIQ", d[4:32])
                else:
                    cria, _, esc, dur = struct.unpack(">IIII", d[4:20])
                dt = _t1904(cria)
                if dt and dt.year > 1990:
                    r["criacao_utc"] = dt.strftime("%Y-%m-%dT%H:%M:%S")
                if esc:
                    r["duracao_s"] = round(dur / esc, 2)
            elif tipo == b"trak":
                _trak(f, a, b, r)
            elif tipo == b"meta":
                kv = _meta_keys(f, a, b)
                cd = kv.get("com.apple.quicktime.creationdate")
                if cd:
                    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)([+-]\d\d):?(\d\d)", cd)
                    if m:
                        r["data_local"] = m.group(1)
                        r["fuso"] = f"{m.group(2)}:{m.group(3)}"
                loc = kv.get("com.apple.quicktime.location.ISO6709")
                if loc and _iso6709(loc):
                    r["gps_lat"], r["gps_lon"] = _iso6709(loc)
                mod = kv.get("com.apple.quicktime.model")
                if mod:
                    r["modelo"] = mod
            elif tipo == b"udta":
                for t2, a2, b2 in _filhos(f, a, b):
                    if t2 == b"\xa9xyz" and not r["gps_lat"]:
                        s = _ler(f, a2 + 4, b2).decode("latin-1")
                        g = _iso6709(s)
                        if g:
                            r["gps_lat"], r["gps_lon"] = g
    return r


def _trak(f, ini, fim, r):
    tkhd = None
    vide = False
    for tipo, a, b in _filhos(f, ini, fim):
        if tipo == b"tkhd":
            d = _ler(f, a, b)
            tkhd = d
        elif tipo == b"mdia":
            for t2, a2, b2 in _filhos(f, a, b):
                if t2 == b"hdlr":
                    vide = _ler(f, a2 + 8, a2 + 12) == b"vide"
                elif t2 == b"mdhd" and vide:
                    d = _ler(f, a2, b2)
                    if d[0] == 1:
                        esc, dur = struct.unpack(">IQ", d[20:32])
                    else:
                        esc, dur = struct.unpack(">II", d[12:20])
                    r["_mdhd"] = (esc, dur)
                elif t2 == b"minf" and vide:
                    for t3, a3, b3 in _filhos(f, a2, b2):
                        if t3 == b"stbl":
                            for t4, a4, b4 in _filhos(f, a3, b3):
                                if t4 == b"stsd":
                                    r["codec"] = _ler(f, a4 + 12, a4 + 16).decode("latin-1")
                                elif t4 == b"stts":
                                    d = _ler(f, a4, b4)
                                    n = struct.unpack(">I", d[4:8])[0]
                                    amostras = 0
                                    p = 8
                                    for _ in range(n):
                                        c, dl = struct.unpack(">II", d[p:p + 8])
                                        amostras += c
                                        p += 8
                                    r["_amostras"] = amostras
    if vide and tkhd:
        ver = tkhd[0]
        off = 76 if ver == 0 else 88
        w, h = struct.unpack(">II", tkhd[off:off + 8])
        r["largura"], r["altura"] = w >> 16, h >> 16
        esc_dur = r.pop("_mdhd", None)
        am = r.pop("_amostras", None)
        if esc_dur and esc_dur[1] and am:
            r["fps"] = round(am / (esc_dur[1] / esc_dur[0]), 2)
