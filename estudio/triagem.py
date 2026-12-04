from __future__ import annotations
"""Etapa 3: triagem automática de um dia (detector de aves + contas; sem IA generativa).

Para cada RAW do dia, na pasta do destino:
 1. prévia JPEG embutida no ARW (a Sony guarda uma em resolução quase total, já com o
    enquadramento escolhido na câmera, ex. 4:3) → prev/ em 1600 px;
 2. detector de aves (detector.py) → caixas;
 3. recorte da ave (15% de margem) tirado da prévia em resolução total; nitidez =
    percentil 99 do gradiente Sobel do recorte normalizado para 800 px → crops/;
 4. cenas: intervalo > 10 s abre cena nova;
 5. nota automática: 1★ sem ave em cena de 1 foto; 2★ sem ave em rajada; o resto "candidata".
Só LÊ os RAW. Grava em <destino>/_estudio/<dia>/ (prev/, crops/, triagem.csv, sharp.json).
Não escreve .xmp (isso é a etapa 5).
"""
import csv
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np
import rawpy
import yaml
from PIL import Image

from .caminhos import DADOS, REGRAS
from .detector import detectar, principal
from .formatos import eh_raw

MARGEM = 0.15


def chave(p) -> str:
    """Nome da foto dentro do _estudio. A câmera pode repetir o número no mesmo dia (contador reiniciado):
    os arquivos ficam em RAW-2, RAW-3… com o mesmo nome, e aqui ganham o sufixo -2, -3. O RAW não é renomeado."""
    p = Path(p)
    m = re.fullmatch(r"RAW-(\d+)", p.parent.name)
    return p.stem + (f"-{m.group(1)}" if m else "")


def abrir_previa(arq: str) -> Image.Image:
    with rawpy.imread(arq) as r:
        t = r.extract_thumb()
        if t.format != rawpy.ThumbFormat.JPEG:
            raise ValueError("prévia não é JPEG")
        return Image.open(io.BytesIO(t.data)).convert("RGB")


def nitidez(img: Image.Image) -> float:
    g = np.asarray(img.convert("L"), dtype=np.float32)
    h, w = g.shape
    m = max(h, w)
    if m != 800:
        k = 800 / m
        g = cv2.resize(g, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    return float(np.percentile(np.hypot(gx, gy), 99))


def xmp_rating(arq: str):
    x = Path(arq).with_suffix(".xmp")
    if not x.exists():
        return ""
    m = re.search(r'xmp:Rating="(-?\d)"|<xmp:Rating>(-?\d)</xmp:Rating>', x.read_text(errors="replace"))
    return (m.group(1) or m.group(2)) if m else ""


def rodar(ficha_path: str, dia: str, processos: int) -> int:
    ficha = yaml.safe_load(open(ficha_path))
    regras = yaml.safe_load(open(REGRAS / "estrelas.yaml"))["automatico"]
    gap = regras["cena_nova_apos_segundos"]
    nit_min = regras.get("nitidez_minima")
    destino = Path(ficha["destino"])
    plano = [r for r in csv.DictReader(open(DADOS / "plano_pastas.csv", encoding="utf-8"))
             if r["dia"] == dia and r["acao"] == "mover" and eh_raw(r["destino"]) and "/_to_delete/" not in r["destino"]]
    inv = {r["caminho"]: r for r in csv.DictReader(open(DADOS / "inventario.csv", encoding="utf-8"))}
    itens = []
    for r in plano:
        i = inv[r["origem"]]
        t = datetime.fromisoformat(i["data_hora"]) + timedelta(milliseconds=int((i["subseg"] or "0").ljust(3, "0")[:3]))
        itens.append(dict(arq=r["destino"], nome=chave(r["destino"]) + Path(r["destino"]).suffix, t=t, local=r["local"],
                          pasta=r["pasta"], lente=i["lente"], focal=i["focal_mm"]))
    itens.sort(key=lambda x: (x["t"], x["nome"]))
    if not itens:
        print(f"Nenhum RAW no plano para {dia}.")
        return 1
    out = destino / "_estudio" / dia
    (out / "prev").mkdir(parents=True, exist_ok=True)
    (out / "crops").mkdir(exist_ok=True)
    print(f"{dia}: {len(itens)} RAW. Carregando o detector…", flush=True)

    # cenas
    cena, ult = 0, None
    for it in itens:
        if ult is None or (it["t"] - ult).total_seconds() > gap:
            cena += 1
        it["cena"], ult = cena, it["t"]
    tam = {}
    for it in itens:
        tam[it["cena"]] = tam.get(it["cena"], 0) + 1

    def prepara(it):
        try:
            img = abrir_previa(it["arq"])
        except Exception as e:
            return it, None, f"erro: {type(e).__name__} {e}"
        it["prev_wh"] = img.size
        peq = img.copy()
        peq.thumbnail((1600, 1600))
        peq.save(out / "prev" / (Path(it["nome"]).stem + ".jpg"), quality=85)
        return it, img, ""

    # Uma foto por vez (a prévia tem ~87 MB na memória), imagem liberada logo depois.
    # Cada resultado vai para progresso.jsonl: se o Mac travar, é só rodar de novo e ele retoma.
    prog = out / "progresso.jsonl"
    feitos = {}
    if prog.exists():
        for linha in prog.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(linha)
                feitos[d["arquivo"]] = d
            except Exception:
                pass
    if feitos:
        print(f"Retomando: {len(feitos)} já feitas.", flush=True)
    resultados = []
    with open(prog, "a", encoding="utf-8") as pf:
        for k, it in enumerate(itens, 1):
            if it["nome"] in feitos:
                resultados.append(feitos[it["nome"]])
                continue
            it, img, erro = prepara(it)
            row = dict(arquivo=it["nome"], data_hora=it["t"].isoformat(timespec="milliseconds"),
                       cena=it["cena"], fotos_na_cena=tam[it["cena"]], local=it["local"],
                       lente=it["lente"], focal_mm=it["focal"], ave="", conf="", n_aves="",
                       caixa="", nitidez="", crop="", nota_auto="", motivo=erro,
                       rating_xmp_existente=xmp_rating(it["arq"]))
            if img is not None:
                W, H = img.size
                peq = img.resize((1600, round(1600 * H / W))) if W > 1600 else img
                caixas = detectar(peq)
                row["n_aves"] = len(caixas)
                if caixas:
                    c, x1, y1, x2, y2 = principal(caixas)
                    bw, bh = (x2 - x1) * W, (y2 - y1) * H
                    px1, py1 = max(0, x1 * W - bw * MARGEM), max(0, y1 * H - bh * MARGEM)
                    px2, py2 = min(W, x2 * W + bw * MARGEM), min(H, y2 * H + bh * MARGEM)
                    crop = img.crop((round(px1), round(py1), round(px2), round(py2)))
                    row.update(ave="sim", conf=round(c, 3), caixa=f"{x1:.3f},{y1:.3f},{x2:.3f},{y2:.3f}",
                               nitidez=round(nitidez(crop), 1))
                    sm = crop.copy()
                    sm.thumbnail((1024, 1024))
                    nome_crop = Path(it["nome"]).stem + ".jpg"
                    sm.save(out / "crops" / nome_crop, quality=90)
                    row["crop"] = f"crops/{nome_crop}"
                    del crop, sm
                else:
                    row["ave"] = "nao"
                del img, peq
            pf.write(json.dumps(row, ensure_ascii=False) + "\n")
            pf.flush()
            resultados.append(row)
            if k % 25 == 0:
                print(f"  {k}/{len(itens)}", flush=True)

    for row in resultados:
        if row["ave"] == "nao":
            sozinha = row["fotos_na_cena"] == 1
            row["nota_auto"] = 1 if sozinha else 2
            row["motivo"] = "sem ave, foto isolada" if sozinha else "sem ave, dentro de rajada"
        elif row["ave"] == "sim":
            if nit_min is not None and row["nitidez"] < nit_min:
                row["nota_auto"], row["motivo"] = 2, "nitidez abaixo do limite"
            else:
                row["nota_auto"], row["motivo"] = "candidata", ""
    with open(out / "triagem.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(resultados[0].keys()))
        w.writeheader()
        w.writerows(resultados)
    json.dump({r["arquivo"]: r["nitidez"] for r in resultados if r["nitidez"] != ""},
              open(out / "sharp.json", "w"), indent=1)
    print(resumo(resultados, out))
    return 0


def resumo(rs, out) -> str:
    n = len(rs)
    com = [r for r in rs if r["ave"] == "sim"]
    sem = [r for r in rs if r["ave"] == "nao"]
    cenas = len({r["cena"] for r in rs})
    cand = [r for r in rs if r["nota_auto"] == "candidata"]
    s = [f"Triagem: {n} fotos em {cenas} cenas. Com ave: {len(com)}. Sem ave: {len(sem)} "
         f"(1★: {sum(1 for r in rs if r['nota_auto'] == 1)}, 2★: {sum(1 for r in rs if r['nota_auto'] == 2)}). "
         f"Candidatas: {len(cand)}. Erros: {sum(1 for r in rs if str(r['motivo']).startswith('erro'))}."]
    if com:
        v = np.array([r["nitidez"] for r in com])
        s.append("Nitidez (p99 Sobel) das aves: p10 %.0f, mediana %.0f, p90 %.0f" % tuple(np.percentile(v, [10, 50, 90])))
    # confronto com as notas que já existem no .xmp
    ex = [r for r in rs if r["rating_xmp_existente"] != ""]
    if ex:
        s.append(f"\nConfronto com os {len(ex)} .xmp já existentes :")
        for nota in sorted({r['rating_xmp_existente'] for r in ex}):
            g = [r for r in ex if r["rating_xmp_existente"] == nota]
            s.append(f"  xmp {nota}★: {len(g)} fotos; o detector viu ave em {sum(1 for r in g if r['ave']=='sim')}")
    s.append(f"\nSaída: {out}")
    return "\n".join(s)
