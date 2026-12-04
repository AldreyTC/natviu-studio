from __future__ import annotations
"""Etapa 1: inventário. SÓ LÊ arquivos; nada é movido, renomeado, apagado ou alterado.

Saída: <dados>/inventario.csv (um arquivo por linha) e _estudio/inventario_resumo.txt.
"""
import csv
import fnmatch
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import exifread
import yaml
from PIL import Image

from .caminhos import DADOS
from .formatos import exif_cr3
from .video import ler_video

EXT_FOTO = {".arw": "raw", ".cr2": "raw", ".cr3": "raw", ".nef": "raw", ".dng": "dng", ".jpg": "jpg", ".jpeg": "jpg",
            ".heic": "heic", ".png": "png"}
EXT_VIDEO = {".mp4", ".mov"}
CAMPOS = ["caminho", "origem", "pasta_origem", "tipo", "camera", "modelo", "lente",
          "data_hora", "subseg", "fuso", "data_fonte", "data_mtime", "gps_lat", "gps_lon",
          "tamanho_bytes", "largura", "altura", "focal_mm", "focal_35mm", "duracao_s", "fps",
          "codec", "xmp", "xmp_dono", "duplicata_de", "avisos"]


def _num(v):
    """Valor exifread (racional) para float."""
    try:
        x = v.values[0] if hasattr(v, "values") else v
        return float(x.num) / float(x.den) if hasattr(x, "num") else float(x)
    except Exception:
        return None


def _gps(t):
    try:
        def graus(tag):
            d, m, s = (float(x.num) / float(x.den) for x in t[tag].values)
            return d + m / 60 + s / 3600
        lat = graus("GPS GPSLatitude") * (-1 if str(t["GPS GPSLatitudeRef"]) == "S" else 1)
        lon = graus("GPS GPSLongitude") * (-1 if str(t["GPS GPSLongitudeRef"]) == "W" else 1)
        return round(lat, 6), round(lon, 6)
    except Exception:
        return "", ""


def _camera(make, model):
    s = f"{make} {model}".lower()
    if "sony" in s or "ilce" in s:
        return "Sony"
    if "canon" in s:
        return "Canon"
    if "nikon" in s:
        return "Nikon"
    if "apple" in s or "iphone" in s:
        return "iPhone"
    return "outra" if s.strip() else ""


def xmp_info(raw: Path):
    """Procura o .xmp do mesmo nome e diz de quem é (quem o criou)."""
    for ext in (".xmp", ".XMP"):
        p = raw.with_suffix(ext)
        if p.exists():
            try:
                txt = p.read_text(errors="replace")
            except Exception:
                return "sim", "ilegivel"
            if "Natviu Estudio" in txt:
                return "sim", "estudio"
            return "sim", "usuario"
    return "nao", ""


def ler_foto(p: Path) -> dict:
    r = {}
    ext = p.suffix.lower()
    if ext == ".cr3":
        t = exif_cr3(p)
    else:
        with open(p, "rb") as f:
            t = exifread.process_file(f, details=False)
    g = lambda k: str(t[k]).strip() if k in t else ""
    r["camera"] = _camera(g("Image Make"), g("Image Model"))
    r["modelo"] = g("Image Model")
    r["lente"] = g("EXIF LensModel")
    dt = g("EXIF DateTimeOriginal") or g("EXIF DateTimeDigitized") or g("Image DateTime")
    if dt and not dt.startswith("0000"):
        try:
            r["data_hora"] = datetime.strptime(dt, "%Y:%m:%d %H:%M:%S").strftime("%Y-%m-%dT%H:%M:%S")
            r["data_fonte"] = "exif"
        except ValueError:
            pass
    r["subseg"] = g("EXIF SubSecTimeOriginal") or g("EXIF SubSecTime")
    r["fuso"] = g("EXIF OffsetTimeOriginal") or g("EXIF OffsetTime")
    r["gps_lat"], r["gps_lon"] = _gps(t)
    w = g("EXIF ExifImageWidth") or g("IFD 2 ImageWidth") or g("Image ImageWidth")
    h = g("EXIF ExifImageLength") or g("IFD 2 ImageLength") or g("Image ImageLength")
    if not (w and h) and ext in (".jpg", ".jpeg", ".png", ".heic"):
        try:
            with Image.open(p) as im:
                w, h = im.size
        except Exception:
            pass
    r["largura"], r["altura"] = w, h
    if "EXIF FocalLength" in t:
        f_ = _num(t["EXIF FocalLength"])
        r["focal_mm"] = round(f_, 1) if f_ else ""
    r["focal_35mm"] = g("EXIF FocalLengthIn35mmFilm")
    return r


def ler_video_arquivo(p: Path) -> dict:
    v = ler_video(str(p))
    r = {"largura": v["largura"], "altura": v["altura"], "duracao_s": v["duracao_s"],
         "fps": v["fps"], "codec": v["codec"], "modelo": v["modelo"], "lente": v["lente"],
         "gps_lat": v["gps_lat"], "gps_lon": v["gps_lon"], "fuso": v["fuso"]}
    # Sony: o XML ao lado traz a data local, o modelo e a lente
    xml = p.with_suffix(".XML")
    if not xml.exists():
        xml = p.with_suffix(".xml")
    if not xml.exists():  # Sony: C0001.MP4 ↔ C0001M01.XML
        cand = list(p.parent.glob(p.stem + "M01.[Xx][Mm][Ll]"))
        xml = cand[0] if cand else xml
    cam = ""
    if xml.exists():
        try:
            root = ET.parse(xml).getroot()
            ns = {"n": root.tag.split("}")[0][1:]}
            cd = root.find("n:CreationDate", ns)
            if cd is not None:
                m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)([+-]\d\d:\d\d)", cd.get("value", ""))
                if m:
                    r["data_hora"], r["fuso"], r["data_fonte"] = m.group(1), m.group(2), "xml"
            dev = root.find("n:Device", ns)
            if dev is not None:
                r["modelo"] = dev.get("modelName", "")
                cam = _camera(dev.get("manufacturer", ""), r["modelo"])
            lens = root.find("n:Lens", ns)
            if lens is not None:
                r["lente"] = lens.get("modelName", "")
        except Exception:
            pass
    if "data_hora" not in r:
        if v["data_local"]:
            r["data_hora"], r["data_fonte"] = v["data_local"], "quicktime"
        elif v["criacao_utc"]:
            # só UTC: converte para o fuso do arquivo se conhecido, senão marca para conferir
            r["data_hora"] = v["criacao_utc"]
            r["data_fonte"] = "container_utc"
    if not cam:
        cam = _camera("", r.get("modelo", "")) or ("iPhone" if v["data_local"] else "")
    r["camera"] = cam
    return r


def descobrir(ficha: dict):
    """Lista (caminho, origem) de tudo que a ficha manda varrer, menos o ignorado."""
    ign = ficha.get("ignorar", [])
    ignorado = lambda s: any(fnmatch.fnmatch(s, pat) for pat in ign)
    alvos = [(c, origem) for origem in ("fotos", "videos_camera", "celular")
             for c in ficha["origens"].get(origem, []) if os.path.isdir(c)]
    arquivos, outros = [], Counter()
    for pasta, origem in alvos:
        for dp, dns, fns in os.walk(pasta):
            dns[:] = sorted(d for d in dns if not d.startswith(".") and not ignorado(os.path.join(dp, d)))
            for fn in sorted(fns):
                if fn.startswith("."):
                    continue
                p = Path(dp) / fn
                ext = p.suffix.lower()
                if ext in EXT_FOTO or ext in EXT_VIDEO:
                    arquivos.append((p, origem, pasta))
                else:
                    outros[ext or "(sem extensão)"] += 1
    return arquivos, outros


def linha(args):
    p, origem, pasta = args
    ext = p.suffix.lower()
    st = p.stat()
    r = {c: "" for c in CAMPOS}
    r.update(caminho=str(p), origem=origem, pasta_origem=os.path.relpath(pasta, os.path.dirname(pasta)),
             tamanho_bytes=st.st_size,
             data_mtime=datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%dT%H:%M:%S"))
    av = []
    try:
        if ext in EXT_VIDEO:
            r["tipo"] = "video"
            r.update(ler_video_arquivo(p))
        else:
            r["tipo"] = EXT_FOTO[ext]
            r.update(ler_foto(p))
            r["xmp"], r["xmp_dono"] = xmp_info(p)
    except Exception as e:
        av.append(f"erro de leitura: {type(e).__name__}")
    if not r["data_hora"]:
        av.append("sem data")
    if not r["camera"] and r["tipo"] != "png":
        av.append("câmera desconhecida")
    r["avisos"] = "; ".join(av)
    return r


def rodar(ficha_path: str, saida: str | None, processos: int) -> int:
    ficha = yaml.safe_load(open(ficha_path))
    arquivos, outros = descobrir(ficha)
    print(f"{len(arquivos)} arquivos de foto/vídeo a ler (só leitura)…", flush=True)
    with ThreadPoolExecutor(processos) as ex:
        linhas = []
        for i, r in enumerate(ex.map(linha, arquivos), 1):
            linhas.append(r)
            if i % 500 == 0:
                print(f"  {i}/{len(arquivos)}", flush=True)

    # duplicatas: mesmo nome e mesmo instante em origens diferentes (ex.: RAW copiado também para a pasta do celular)
    vistos = {}
    for r in sorted(linhas, key=lambda x: (x["origem"] != "fotos", x["caminho"])):
        if r["tipo"] == "video" and r["origem"] != "videos_camera":
            continue
        chave = (os.path.basename(r["caminho"]).lower(), r["data_hora"], r["subseg"], r["tamanho_bytes"])
        if r["data_hora"] and chave in vistos:
            r["duplicata_de"] = vistos[chave]
            r["avisos"] = "; ".join(filter(None, [r["avisos"], "duplicata"]))
        else:
            vistos.setdefault(chave, r["caminho"])

    saida_p = Path(saida) if saida else DADOS / "inventario.csv"
    saida_p.parent.mkdir(parents=True, exist_ok=True)
    with open(saida_p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, CAMPOS)
        w.writeheader()
        w.writerows(linhas)
    print(f"Gravado: {saida_p}")

    resumo = montar_resumo(ficha, linhas, outros)
    (saida_p.parent / "inventario_resumo.txt").write_text(resumo, encoding="utf-8")
    print(resumo)
    return 0


def montar_resumo(ficha, linhas, outros) -> str:
    dias_roteiro = {str(d["data"]): d for d in ficha["roteiro"]}
    por_dia = defaultdict(Counter)
    fora, sem_data = [], []
    for r in linhas:
        if not r["data_hora"]:
            sem_data.append(r)
            continue
        dia = r["data_hora"][:10]
        if dia not in dias_roteiro:
            fora.append(r)
            continue
        tipo = r["tipo"]
        if r["camera"] == "Sony" and tipo != "video":
            k = "fotos_sony"
        elif r["camera"] == "Sony":
            k = "videos_sony"
        elif r["camera"] == "iPhone":
            k = "celular_videos" if tipo == "video" else "celular_fotos"
        else:
            k = "outros"
        por_dia[dia][k] += 1
    out = ["RESUMO POR DIA (data local lida do arquivo)", ""]
    out.append(f"{'dia':<12}{'tipo':<10}{'pasta do roteiro':<26}{'fotos Sony':>11}{'vídeos Sony':>12}"
               f"{'celular foto':>13}{'celular vídeo':>14}{'outros':>7}")
    tot = Counter()
    for dia, d in dias_roteiro.items():
        c = por_dia.get(dia, Counter())
        tot.update(c)
        out.append(f"{dia:<12}{d.get('tipo',''):<10}{d.get('pasta',''):<26}{c['fotos_sony']:>11}"
                   f"{c['videos_sony']:>12}{c['celular_fotos']:>13}{c['celular_videos']:>14}{c['outros']:>7}")
    out.append(f"{'TOTAL':<48}{tot['fotos_sony']:>11}{tot['videos_sony']:>12}"
               f"{tot['celular_fotos']:>13}{tot['celular_videos']:>14}{tot['outros']:>7}")
    out += ["", f"Arquivos lidos: {len(linhas)}"]
    dup = [r for r in linhas if r["duplicata_de"]]
    out.append(f"Duplicatas (mesmo nome, instante e tamanho de outro arquivo): {len(dup)}")
    for r in dup[:20]:
        out.append(f"  {r['caminho']}  =  {r['duplicata_de']}")
    out += ["", f"SEM DATA ({len(sem_data)})"]
    for r in sem_data:
        out.append(f"  {r['caminho']}  [{r['tipo']}, mtime {r['data_mtime']}]")
    out += ["", f"FORA DOS DIAS DO ROTEIRO ({len(fora)})"]
    por_data = defaultdict(list)
    for r in fora:
        por_data[r["data_hora"][:10]].append(r)
    for dia in sorted(por_data):
        rs = por_data[dia]
        cs = Counter(f"{x['camera'] or '?'}/{x['tipo']}" for x in rs)
        out.append(f"  {dia}: {len(rs)} arquivos ({', '.join(f'{k} {v}' for k, v in sorted(cs.items()))}); "
                   f"ex.: {rs[0]['caminho']}")
    out += ["", "Arquivos de outro tipo ignorados (não são foto nem vídeo): "
            + (", ".join(f"{k} {v}" for k, v in sorted(outros.items())) or "nenhum")]
    return "\n".join(out) + "\n"
