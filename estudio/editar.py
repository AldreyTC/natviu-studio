from __future__ import annotations
"""Etapa 7: edição no .xmp (formato Camera Raw) das fotos 4★ e 5★ (e as marcadas Paisagem).

Ajustes de regras/edicao.yaml (base + perfil). Recorte 3:2 em volta da
ave quando ela é pequena no quadro. Só escreve em .xmp do Estúdio que ainda não tem ajustes crs:
(nunca em .xmp do usuário, nunca por cima de ajuste existente). O RAW não é tocado.
"""
import csv
import json
import math
import re
from pathlib import Path

import cv2
import exifread
import numpy as np
import yaml
from PIL import Image

from .avaliar import XMP
from .caminhos import REGRAS
from .inventario import xmp_info
from .triagem import chave
from .formatos import raws as raws_de

ATRIB = {"Exposure2012", "Contrast2012", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012",
         "Texture", "Clarity2012", "Vibrance", "Saturation", "Sharpness", "SharpenRadius", "SharpenDetail",
         "LuminanceSmoothing", "ColorNoiseReduction", "PostCropVignetteAmount", "AutoLateralCA"}
SINAL = {"Exposure2012", "Contrast2012", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012",
         "Texture", "Clarity2012", "Vibrance", "Saturation", "SharpenRadius", "PostCropVignetteAmount"}


def fmt(k, v):
    if k == "Exposure2012":
        return f"{float(v):+.2f}"
    if k == "SharpenRadius":
        return f"+{float(v):.1f}"
    if k in SINAL:
        return "0" if float(v) == 0 else f"{int(v):+d}"
    return str(int(v) if isinstance(v, (int, float)) else v)


def lstar(img: np.ndarray) -> float:
    lab = cv2.cvtColor(img, cv2.COLOR_RGB2LAB)
    return float(np.median(lab[:, :, 0])) * 100.0 / 255.0


def escolher_perfil(D, row, iso, caixa, paisagem, regras, ev):
    base = dict(regras["base"])
    perfis, nomes = regras["perfis"], ["base"]
    if paisagem:
        base.update(perfis["paisagem"]["ajustes"])
        return base, ["base", "paisagem"]
    area = 0
    luz = None
    if caixa:
        x1, y1, x2, y2 = caixa
        area = (x2 - x1) * (y2 - y1)
        crop = np.asarray(Image.open(D / row["crop"]).convert("RGB"))
        ave = lstar(crop)
        prev = np.asarray(Image.open(D / "prev" / (Path(row["arquivo"]).stem + ".jpg")).convert("RGB"))
        h, w = prev.shape[:2]
        mask = np.ones((h, w), bool)
        mask[int(y1 * h):int(y2 * h), int(x1 * w):int(x2 * w)] = False
        fora = float(np.median(cv2.cvtColor(prev, cv2.COLOR_RGB2LAB)[:, :, 0][mask])) * 100 / 255
        if ave < 45 and fora > 70:
            luz = "ave_contra_ceu"
        elif ave < 30:
            luz = "ave_escura"
    if luz:
        base.update(perfis[luz]["ajustes"])
        nomes.append(luz)
    else:  # ajuste leve da exposição pela mediana medida na edição básica (0,85 = típico)
        base["Exposure2012"] = round(float(base["Exposure2012"]) + float(np.clip((ev - 0.85) * 0.25, -0.3, 0.3)), 2)
    if area > 0.25:
        base.update(perfis["retrato"]["ajustes"])
        nomes.append("retrato")
    if iso and iso >= 6400:
        base.update(perfis["iso_alto"]["ajustes"])
        nomes.append("iso_alto")
    return base, nomes


def recorte(caixa, W, H):
    """Recorte 3:2 em volta da ave: só quando ela é pequena. Devolve (top,left,bottom,right,megapixels) ou None."""
    x1, y1, x2, y2 = caixa
    bw, bh = (x2 - x1) * W, (y2 - y1) * H
    if (x2 - x1) * (y2 - y1) > 0.20:
        return None
    min_h = math.sqrt(5.6e6 / 1.5)                 # ao menos "A4 aceitável" (240 dpi)
    ch = max(bh * 2.0, bw * 1.7 / 1.5, min_h)
    cw = ch * 1.5
    if cw > W:
        cw, ch = W, W / 1.5
    ch = min(ch, H)
    if (cw * ch) > 0.9 * W * H:
        return None
    cx, cy = (x1 + x2) / 2 * W, (y1 + y2) / 2 * H
    left = min(max(cx - cw / 2, 0), W - cw)
    top = min(max(cy - ch / 2, 0), H - ch)
    return top / H, left / W, (top + ch) / H, (left + cw) / W, cw * ch / 1e6


def escrever(xmp: Path, aj: dict, corte):
    t = xmp.read_text(encoding="utf-8") if xmp.exists() else XMP.format(estrelas=4, itens="     <rdf:li>Natviu Estudio</rdf:li>")
    if "crs:" in t:
        return "já tem ajustes"
    atr = {"Version": "18.6", "ProcessVersion": "15.4", "WhiteBalance": "As Shot", "ToneCurveName2012": "Custom", "HasSettings": "True", "AlreadyApplied": "False"}
    if aj.get("CameraProfile"):
        atr["CameraProfile"] = aj["CameraProfile"]
    for k, v in aj.items():
        if k in ATRIB:
            atr[k] = fmt(k, v)
    if corte:
        top, left, bottom, right, _ = corte
        atr.update(CropTop=f"{top:.6f}", CropLeft=f"{left:.6f}", CropBottom=f"{bottom:.6f}", CropRight=f"{right:.6f}",
                   CropAngle="0", CropConstrainToWarp="0", CropConstrainToUnitSquare="1", HasCrop="True")
    else:
        atr["HasCrop"] = "False"
    texto = " ".join(f'crs:{k}="{v}"' for k, v in atr.items())
    curva = ("<crs:ToneCurvePV2012><rdf:Seq>" + "".join(f"<rdf:li>{x}, {y}</rdf:li>" for x, y in
             [[0, 0], [64, 58], [128, 128], [192, 198], [255, 255]]) + "</rdf:Seq></crs:ToneCurvePV2012>")
    ns = 'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"'
    m = re.search(r"<rdf:Description[^>]*?(/?)>", t, re.S)
    if not m:
        return "formato não reconhecido"
    abre = t[m.start():m.end()]
    fechado = m.group(1) == "/"
    corpo = abre[:-2] if fechado else abre[:-1]
    novo = corpo + f" {ns} {texto}>" + curva + ("</rdf:Description>" if fechado else "")
    t = t[:m.start()] + novo + t[m.end():]
    import xml.dom.minidom as md
    md.parseString(t)                                   # só grava XML válido
    xmp.write_text(t, encoding="utf-8")
    return "gravado"


def rodar(ficha_path: str, dia: str, simular: bool) -> int:
    ficha = yaml.safe_load(open(ficha_path))
    regras = yaml.safe_load(open(REGRAS / "edicao.yaml"))
    destino = Path(ficha["destino"])
    D = destino / "_estudio" / dia
    tri = {r["arquivo"][:-4]: r for r in csv.DictReader(open(D / "triagem.csv", encoding="utf-8"))}
    ava = {r["arquivo"][:-4]: r for r in csv.DictReader(open(D / "avaliacao.csv", encoding="utf-8"))}
    rv = json.load(open(D / "revisao.json")) if (D / "revisao.json").exists() else {"fotos": {}}
    evf = D / "edicao_basica.csv"
    evs = {r["arquivo"][:-4]: float(r["ev"]) for r in csv.DictReader(open(evf))} if evf.exists() else {}
    raws = {chave(p): p for p in raws_de(destino, f"*_{dia}/RAW*")}
    linhas = []
    for stem, a in ava.items():
        f = rv["fotos"].get(stem, {})
        if f.get("descartada") or stem not in raws:
            continue
        estrelas = f.get("estrelas", int(a["estrelas"]))
        paisagem = bool(f.get("paisagem"))
        if estrelas < 4 and not paisagem:
            continue
        raw, r = raws[stem], tri[stem]
        xmp = raw.with_suffix(".xmp")
        if xmp.exists() and xmp_info(raw)[1] == "usuario":
            linhas.append(dict(arquivo=stem + raw.suffix, estrelas=estrelas, perfil="", exposicao="", recorte="", mp="",
                               resultado="seu .xmp: não alterado"))
            continue
        with open(raw, "rb") as fh:
            tags = exifread.process_file(fh, details=False)
        iso = int(str(tags.get("EXIF ISOSpeedRatings", 0)) or 0)
        orient = str(tags.get("Image Orientation", "Horizontal (normal)"))
        caixa = tuple(map(float, r["caixa"].split(","))) if r["caixa"] else None
        aj, nomes = escolher_perfil(D, r, iso, caixa, paisagem, regras, evs.get(stem, 0.85))
        corte = None
        if caixa and not paisagem and orient.startswith("Horizontal"):
            prevw = Image.open(D / "prev" / f"{stem}.jpg").size
            # tamanho real do enquadramento (o recorte do .xmp é fração dele)
            W = int(str(tags.get("EXIF ExifImageWidth", prevw[0] * 4)))
            H = int(str(tags.get("EXIF ExifImageLength", prevw[1] * 4)))
            corte = recorte(caixa, W, H)
        res = "simulação" if simular else escrever(xmp, aj, corte)
        linhas.append(dict(arquivo=stem + raw.suffix, estrelas=estrelas, perfil="+".join(nomes),
                           exposicao=fmt("Exposure2012", aj["Exposure2012"]), recorte="sim" if corte else "não",
                           mp=round(corte[4], 1) if corte else "", resultado=res))
    if linhas:
        with open(D / "edicao.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, list(linhas[0].keys()))
            w.writeheader()
            w.writerows(linhas)
    from collections import Counter
    print(f"{dia}: {len(linhas)} fotos 4★/5★/paisagem. Resultado: {dict(Counter(l['resultado'] for l in linhas))}; "
          f"com recorte: {sum(1 for l in linhas if l['recorte'] == 'sim')}; perfis: {dict(Counter(l['perfil'] for l in linhas if l['perfil']))}")
    return 0
