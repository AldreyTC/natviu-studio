from __future__ import annotations
"""`estudio exportar`: gera os JPEG das 5★ de um dia em <expedição>/Editadas/<pasta do dia>/.

Motor: LightCraft (regras/edicao.yaml › exportacao_lightcraft); o modelo RawNIND de ruído é opcional.
Trabalha SEMPRE em cópia do RAW e do .xmp. Se o .xmp é do usuário (ou foi regravado pela Adobe), recorte e luz
dele são respeitados; senão o recorte sai do assunto marcado em _estudio/<dia>/assunto.json e a luz é medida no
próprio assunto.
"""
import csv
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path

import cv2
import exifread
import numpy as np
import rawpy
import yaml
from PIL import Image

from .caminhos import REGRAS
from .detector import detectar
from .inventario import xmp_info
from .triagem import chave
from .formatos import raws as raws_de


def limpo(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")
    return s[:1].upper() + s[1:]


def previa(raw: Path) -> Image.Image:
    with rawpy.imread(str(raw)) as r:
        t = r.extract_thumb()
    return Image.open(io.BytesIO(t.data)).convert("RGB")


def orientacao(raw: Path) -> int:
    """Orientação EXIF da câmera (1 deitada, 3 invertida, 6 e 8 em pé)."""
    with open(raw, "rb") as fh:
        o = exifread.process_file(fh, details=False).get("Image Orientation")
    return o.values[0] if o else 1


def girar_caixa(c, o):
    """Caixa do quadro do sensor (miniatura) para o quadro como a foto é vista, que é o que o LightCraft recorta."""
    a, b, d, e = c
    if o == 8:
        return [b, 1 - d, e, 1 - a]
    if o == 6:
        return [1 - e, a, 1 - b, d]
    if o == 3:
        return [1 - d, 1 - e, 1 - a, 1 - b]
    return [a, b, d, e]


def em_pe(img: Image.Image, o: int) -> Image.Image:
    t = {8: Image.ROTATE_90, 6: Image.ROTATE_270, 3: Image.ROTATE_180}.get(o)
    return img.transpose(t) if t is not None else img


def juntar_vizinhas(caixas, outras, alcance):
    """Acrescenta ao assunto as aves detectadas que encostam nele ou estão perto, mesmo desfocadas."""
    todas = [list(c) for c in caixas]
    M = todas[0]
    perto = alcance * max(M[2] - M[0], M[3] - M[1])
    limite = 6 * (M[2] - M[0]) * (M[3] - M[1])
    for c in outras:
        if (c[2] - c[0]) * (c[3] - c[1]) > limite:          # detecção enorme em volta de ave miúda: engano
            continue
        dx = max(M[0] - c[2], c[0] - M[2], 0)
        dy = max(M[1] - c[3], c[1] - M[3], 0)
        if max(dx, dy) <= perto:
            todas.append(c)
    return todas


def recorte(tipo, caixas, W, H, regra):
    """(left, top, right, bottom) em fração do quadro visto, ou None (sem recorte).
    Mantém a proporção da câmera, por isso largura e altura usam a mesma fração s."""
    if tipo == "p" or not caixas:
        return None
    U = (min(c[0] for c in caixas), min(c[1] for c in caixas), max(c[2] for c in caixas), max(c[3] for c in caixas))
    uw, uh = U[2] - U[0], U[3] - U[1]
    cx, cy = (U[0] + U[2]) / 2, (U[1] + U[3]) / 2
    centrado = 2 * min(cx, 1 - cx, cy, 1 - cy)                            # maior corte que ainda centraliza
    piso = math.sqrt(regra["megapixels_minimos"] * 1e6 / (W * H))
    piso = min(piso, max(centrado, regra["piso_para_centralizar"]))       # ave fora do centro: pode cortar mais
    piso = max(piso, max(uw, uh) / (1 - 2 * regra["margem_minima"]))      # nenhuma ave encosta na borda
    quero = max(piso, max(uw, uh) * regra["folga_em_volta_do_assunto"])
    s = max(piso, min(quero, centrado))
    if s > 0.92:
        return None
    left = min(max(cx - s / 2, 0), 1 - s)
    top = min(max(cy - s / 2, 0), 1 - s)
    return left, top, left + s, top + s


def horizonte(img: Image.Image) -> float:
    """Inclinação (graus) das linhas quase horizontais; positivo = lado direito mais baixo."""
    g = img.convert("L")
    g.thumbnail((1600, 1600))
    a = cv2.Canny(np.asarray(g), 40, 120)
    L = cv2.HoughLinesP(a, 1, np.pi / 1800, 120, minLineLength=g.width // 6, maxLineGap=12)
    if L is None:
        return 0.0
    angs, pesos = [], []
    for x1, y1, x2, y2 in L.reshape(-1, 4):
        if x2 == x1:
            continue
        if x2 < x1:
            x1, y1, x2, y2 = x2, y2, x1, y1
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
        if abs(ang) <= 5:
            angs.append(ang)
            pesos.append(math.hypot(x2 - x1, y2 - y1))
    if not angs:
        return 0.0
    ordem = np.argsort(angs)
    acum = np.cumsum(np.array(pesos)[ordem])
    return float(np.array(angs)[ordem][np.searchsorted(acum, acum[-1] / 2)])


def endireitar(jpg: Path, ang: float):
    im = Image.open(jpg)
    extra = {k: im.info[k] for k in ("exif", "icc_profile") if k in im.info}
    w, h = im.size
    r = im.convert("RGB").rotate(ang, resample=Image.BICUBIC, expand=False)
    t = math.radians(abs(ang))
    k = min(1 / (math.cos(t) + h / w * math.sin(t)), 1 / (math.cos(t) + w / h * math.sin(t)))
    cw, ch = int(w * k), int(h * k)
    r = r.crop(((w - cw) // 2, (h - ch) // 2, (w - cw) // 2 + cw, (h - ch) // 2 + ch))
    r.save(jpg, quality=95, **extra)


def xmp_com_recorte(texto: str, corte) -> str:
    texto = re.sub(r'\s+crs:(Crop(Top|Left|Bottom|Right|Angle|ConstrainToWarp|ConstrainToUnitSquare)|HasCrop)="[^"]*"', "", texto)
    if corte:
        l, t, r, b = corte
        novo = (f' crs:CropTop="{t:.6f}" crs:CropLeft="{l:.6f}" crs:CropBottom="{b:.6f}" crs:CropRight="{r:.6f}"'
                ' crs:CropAngle="0" crs:CropConstrainToWarp="0" crs:CropConstrainToUnitSquare="1" crs:HasCrop="True"')
    else:
        novo = ' crs:HasCrop="False"'
    return texto.replace(' crs:Version=', novo + ' crs:Version=', 1)


def valor(texto, k, padrao):
    m = re.search(rf'crs:{k}(?:="|>)\+?(-?[\d.]+)', texto)
    return float(m.group(1)) if m else padrao


def medir(jpg: Path, tipo, caixas, corte):
    a = np.asarray(Image.open(jpg).convert("RGB"), dtype=np.float32) / 255
    y = a @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    h, w = y.shape
    quadro = (float(np.median(y)), float((y > 0.85).mean()))          # a foto inteira, para não lavar o resto
    if tipo != "p" and caixas:
        l, t, r, b = corte or (0, 0, 1, 1)
        x1, y1, x2, y2 = caixas[0]
        X1, X2 = [int(np.clip((v - l) / (r - l), 0, 1) * w) for v in (x1, x2)]
        Y1, Y2 = [int(np.clip((v - t) / (b - t), 0, 1) * h) for v in (y1, y2)]
        if X2 - X1 > 4 and Y2 - Y1 > 4:
            y, a = y[Y1:Y2, X1:X2], a[Y1:Y2, X1:X2]
    return float(np.percentile(y, 25)), float(np.percentile(y, 97)), float((a.max(axis=2) > 0.985).mean()), quadro


def ajustar_luz(atual: dict, tom, alto, estourado, quadro, tipo, regra) -> bool:
    antes = dict(atual)
    if estourado > regra["max_fracao_estourada_assunto"] or alto > 0.90:
        atual["light.exposure"] -= float(np.clip((alto - 0.84) * 2.5, 0.15, 0.55))
        atual["light.highlights"] = -100
        atual["light.whites"] = min(atual["light.whites"], -10)
    elif (tipo == "a" and tom < regra["alvo_brilho_assunto"] - 0.08
          and quadro[0] < regra["quadro_mediana_max"] - 0.04 and quadro[1] < regra["quadro_claros_max"]):
        atual["light.exposure"] += float(np.clip((regra["alvo_brilho_assunto"] - tom) * 1.6, 0.1, 0.35))
        atual["light.shadows"] = 100
        atual["light.exposure"] = min(atual["light.exposure"], atual["teto"])
    elif tipo == "a" and tom < regra["high_key_assunto_abaixo"] and quadro[0] >= regra["high_key_fundo_acima"]:
        atual["light.exposure"] += float(np.clip((regra["alvo_brilho_assunto"] - tom) * 2.0, 0.15, 0.6))
        atual["light.shadows"] = 100
        atual["light.exposure"] = min(atual["light.exposure"], atual["teto"] + 0.8)
    atual["light.exposure"] = round(float(np.clip(atual["light.exposure"], -1.0, 2.5)), 2)
    return atual != antes


def fotao(info, corte, iso, linha) -> str:
    """Candidata a edição manual: ave grande no quadro final, nítida e pouco ruído."""
    if info["tipo"] != "a" or not info["caixas"] or iso > 3200:
        return ""
    t, b = (corte[1], corte[3]) if corte else (0, 1)
    alt = (info["caixas"][0][3] - info["caixas"][0][1]) / (b - t)
    return "sim" if alt >= 0.28 and float(linha.get("nitidez") or 0) >= 200 else ""


def rodar(ficha_path: str, dia: str, apenas=None) -> int:
    ficha = yaml.safe_load(open(ficha_path))
    regras = yaml.safe_load(open(REGRAS / "edicao.yaml"))
    motor, rec, luz, ruido = (regras[k] for k in ("exportacao_lightcraft", "recorte", "luz", "ruido"))
    dest = Path(ficha["destino"])
    D = dest / "_estudio" / dia
    tri = {r["arquivo"][:-4]: r for r in csv.DictReader(open(D / "triagem.csv", encoding="utf-8"))}
    assunto = json.load(open(D / "assunto.json"))
    especies = json.load(open(D / "especies.json"))          # {stem: nome para o arquivo}
    raws = {chave(p): p for p in raws_de(dest, f"*_{dia}/RAW*")}
    env = dict(os.environ)
    if motor.get("modelos_de_ruido"):
        env["LIGHTCRAFT_DENOISE_MODELS"] = str(Path(motor["modelos_de_ruido"]).expanduser())
    cli = os.environ.get("ESTUDIO_LIGHTCRAFT") or motor["cli"]
    data = datetime.fromisoformat(dia).strftime("%d%m%y")
    linhas = []
    for n, stem in enumerate(sorted(assunto), 1):
        if apenas and stem not in apenas:
            continue
        raw = raws[stem]
        info = dict(assunto[stem])
        local = tri[stem]["local"]
        pasta = dest / "Editadas" / raw.parent.parent.name
        nome = f"{limpo(especies.get(stem, 'especie-pendente'))}_{limpo(local)}_{stem}_{data}.jpg"
        saida = pasta / nome
        if saida.exists():
            continue
        pasta.mkdir(parents=True, exist_ok=True)
        with open(raw, "rb") as fh:
            iso = int(str(exifread.process_file(fh, details=False).get("EXIF ISOSpeedRatings", 0)) or 0)
        texto = raw.with_suffix(".xmp").read_text(encoding="utf-8", errors="replace")
        respeitar = xmp_info(raw)[1] == "usuario" or "Adobe XMP Core" in texto
        o = orientacao(raw)
        pv = em_pe(previa(raw), o)
        corte, ang = None, 0.0
        caixas = [girar_caixa(c, o) for c in info["caixas"]]
        with tempfile.TemporaryDirectory(dir=str(dest / "_estudio")) as w:
            w = Path(w)
            shutil.copy2(raw, w / raw.name)
            if respeitar:
                if re.search(r'HasCrop(="|>)True', texto):
                    corte = tuple(valor(texto, f"Crop{k}", d) for k, d in (("Left", 0), ("Top", 0), ("Right", 1), ("Bottom", 1)))
                (w / (raw.stem + ".xmp")).write_text(texto, encoding="utf-8")
            else:
                if info["tipo"] == "a" and caixas and not info.get("corte_manual"):
                    caixas = juntar_vizinhas(caixas, [c[1:] for c in detectar(pv, rec["vizinhas_confianca"])], rec["vizinhas_alcance"])
                corte = None if info.get("sem_corte") else recorte(info["tipo"], caixas, *pv.size, rec)
                (w / (raw.stem + ".xmp")).write_text(xmp_com_recorte(texto, corte), encoding="utf-8")
                if info["tipo"] == "p" and rec["paisagem"]["endireitar_horizonte"]:
                    ang = horizonte(pv)
                    if not 0.15 <= abs(ang) <= 4:
                        ang = 0.0
                    ang = info.get("angulo", ang)
            aj = {"light.exposure": valor(texto, "Exposure2012", 0.5), "light.highlights": valor(texto, "Highlights2012", -60),
                  "light.shadows": valor(texto, "Shadows2012", 95), "light.whites": valor(texto, "Whites2012", 15)}
            aj["teto"] = aj["light.exposure"] + 0.6      # clarear no máximo 0,6 além do ponto de partida

            def correr(destino, forca, lado, lib):
                cmd = [cli, "run", "--library", str(w / lib), "--import", str(w / raw.name)]
                if not respeitar:
                    for k, v in aj.items():
                        if k == "teto":
                            continue
                        cmd += ["develop.set", f"control={k}", f"value={v}"]
                cmd += ["develop.set", "control=detail.nrLuminance", f"value={ruido['reducao_comum_de_luminancia']}"]
                if forca:
                    cmd += ["develop.set", "control=enhance.denoise", f"value={forca}"]
                cmd += ["app.export", f"path={destino}", f"longEdge={lado}", f"quality={motor['qualidade_jpeg']}"]
                r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=900)
                if r.returncode:
                    raise RuntimeError(f"{stem}: {r.stdout[-300:]} {r.stderr[-300:]}")

            if not respeitar:
                for volta in range(3):
                    try:
                        correr(w / f"m{volta}.jpg", 0, 1400, f"libm{volta}")
                    except (subprocess.TimeoutExpired, RuntimeError) as ex:
                        print(f"sem medida de luz {stem}: {str(ex)[:200]}", flush=True)
                        break
                    if not ajustar_luz(aj, *medir(w / f"m{volta}.jpg", info["tipo"], caixas, corte), info["tipo"], luz):
                        break
            for k, v in info.get("ajuste", {}).items():                 # pedido na revisão: soma ao medido
                aj[k] = round(float(np.clip(aj[k] + v, -100 if k != "light.exposure" else -2, 100 if k != "light.exposure" else 3)), 2)
            forca = next(f for teto, f in ruido["ia_por_iso"] if iso <= teto)
            try:
                correr(saida, forca, 0, "lib")
            except (subprocess.TimeoutExpired, RuntimeError) as ex:      # uma foto travada não para o dia
                print(f"FALHOU {stem}: {str(ex)[:200]}", flush=True)
                continue
        if ang:
            endireitar(saida, ang)
        mp = Image.open(saida).size
        linhas.append(dict(arquivo=stem + raw.suffix, saida=str(saida.relative_to(dest)), iso=iso, ruido_ia=forca,
                           exposicao="do seu .xmp" if respeitar else aj["light.exposure"],
                           horizonte_graus=round(ang, 2) or "", pixels=f"{mp[0]}x{mp[1]}",
                           editar_a_mao=fotao(dict(info, caixas=caixas), corte, iso, tri[stem])))
        print(f"{n}/{len(assunto)} {nome} iso {iso} ia {forca} exp {linhas[-1]['exposicao']} {mp[0]}x{mp[1]}"
              + (f" horizonte {ang:+.1f}" if ang else ""), flush=True)
    if linhas:
        rel = D / "exportacao.csv"
        novo = not rel.exists()
        with open(rel, "a", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, list(linhas[0].keys()))
            if novo:
                wr.writeheader()
            wr.writerows(linhas)
    print(f"FIM {len(linhas)} JPEG")
    return 0
