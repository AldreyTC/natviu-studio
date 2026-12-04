from __future__ import annotations
"""Edição básica automática, SÓ para ver melhor as fotos na revisão (não altera RAW nem .xmp).

Clareia foto subexposta e recupera o céu estourado, parecido com o ponto de partida da `base` e do perfil
`ave_escura` de regras/edicao.yaml: exposição pela mediana do recorte da ave, sombras levantadas, altas luzes
comprimidas e uma curva S suave. O mesmo EV serve depois, na etapa 7, como Exposure2012 do .xmp.
"""
import csv
import json
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

ALVO = 0.20          # luminância linear desejada para a mediana da ave (cinza médio ≈ 0,18)
EV_MIN, EV_MAX = -0.7, 2.6


def _lin(a):
    return np.power(np.clip(a, 0, 1), 2.2)


def _srgb(a):
    return np.power(np.clip(a, 0, 1), 1 / 2.2)


def ev_automatico(arr_u8: np.ndarray, caixa=None) -> float:
    """EV para levar a mediana da ave (ou do centro) ao alvo."""
    h, w = arr_u8.shape[:2]
    if caixa:
        x1, y1, x2, y2 = caixa
        reg = arr_u8[int(y1 * h):max(int(y2 * h), int(y1 * h) + 1), int(x1 * w):max(int(x2 * w), int(x1 * w) + 1)]
    else:
        reg = arr_u8[h // 4: 3 * h // 4, w // 4: 3 * w // 4]
    lum = _lin(reg.astype(np.float32).mean(axis=2) / 255.0)
    med = float(np.median(lum)) or 1e-4
    return float(np.clip(np.log2(ALVO / med), EV_MIN, EV_MAX))


def ajustar(arr_u8: np.ndarray, ev: float, sombras=0.35, altas=0.6) -> np.ndarray:
    """Aplica exposição, levanta sombras, comprime altas luzes e dá uma curva S leve."""
    x = _lin(arr_u8.astype(np.float32) / 255.0) * (2.0 ** ev)
    lum = x.mean(axis=2, keepdims=True) + 1e-6
    # sombras: levanta o escuro sem estourar o claro
    l2 = lum + sombras * 0.25 * (1 - np.clip(lum, 0, 1)) ** 3 * lum
    # altas luzes: joelho suave a partir de 0,6
    joelho = 0.6
    l3 = np.where(l2 > joelho, joelho + (1 - joelho) * (1 - np.exp(-(l2 - joelho) / ((1 - joelho) * (1 + 1 - altas)))), l2)
    x = np.clip(x * (l3 / lum), 0, 1)
    y = _srgb(x)
    y = y + 0.06 * np.sin((y - 0.5) * np.pi) * (1 - np.abs(2 * y - 1)) * 0 + 0.0  # (sem curva extra: mantém cores)
    return (np.clip(y, 0, 1) * 255 + 0.5).astype(np.uint8)


def rodar(ficha_path: str, dia: str) -> int:
    ficha = yaml.safe_load(open(ficha_path))
    D = Path(ficha["destino"]) / "_estudio" / dia
    tri = list(csv.DictReader(open(D / "triagem.csv", encoding="utf-8")))
    (D / "prev_ed").mkdir(exist_ok=True)
    (D / "crops_ed").mkdir(exist_ok=True)
    linhas, n = [], 0
    for r in tri:
        stem = r["arquivo"][:-4]
        prev = D / "prev" / f"{stem}.jpg"
        if not prev.exists():
            continue
        im = np.asarray(Image.open(prev).convert("RGB"))
        caixa = tuple(map(float, r["caixa"].split(","))) if r["caixa"] else None
        ev = ev_automatico(im, caixa)
        Image.fromarray(ajustar(im, ev)).save(D / "prev_ed" / f"{stem}.jpg", quality=88)
        if r["crop"]:
            c = np.asarray(Image.open(D / r["crop"]).convert("RGB"))
            Image.fromarray(ajustar(c, ev_automatico(c))).save(D / "crops_ed" / f"{stem}.jpg", quality=90)
        linhas.append(dict(arquivo=r["arquivo"], ev=round(ev, 2),
                           perfil="ave_escura" if ev >= 0.9 else "base"))
        n += 1
    with open(D / "edicao_basica.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["arquivo", "ev", "perfil"])
        w.writeheader()
        w.writerows(linhas)
    evs = np.array([float(l["ev"]) for l in linhas])
    print(f"{n} fotos. EV sugerido: mediana {np.median(evs):+.2f}, p10 {np.percentile(evs,10):+.2f}, p90 {np.percentile(evs,90):+.2f}; "
          f"{int((evs >= 0.9).sum())} escuras (perfil ave_escura)")
    return 0
