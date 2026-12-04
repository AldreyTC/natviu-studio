"""Acha as aves na foto. Ajustes em regras/detector.yaml.

Padrão: YOLOv8m (ultralytics, licença AGPL-3.0), o que acertou mais no teste da Fase 0.
Alternativa: RT-DETR (transformers, licença Apache-2.0), com `tipo: transformers`.
As caixas são [confiança, x1, y1, x2, y2], em fração do quadro. O modelo é baixado na primeira vez.
"""
import os

import yaml

from .caminhos import REGRAS

_CARREGADO = None
AVE_COCO = 14  # classe "bird" do YOLOv8


def regras() -> dict:
    return yaml.safe_load(open(REGRAS / "detector.yaml", encoding="utf-8"))


def _aparelho():
    import torch
    return os.environ.get("ESTUDIO_APARELHO") or (
        "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")


def _carregar():
    global _CARREGADO
    if _CARREGADO is None:
        r = regras()
        if r.get("tipo", "yolo") == "yolo":
            from ultralytics import YOLO
            _CARREGADO = YOLO(r["modelo"]), None, AVE_COCO, _aparelho(), r
        else:
            from transformers import AutoImageProcessor, AutoModelForObjectDetection
            aparelho = _aparelho()
            proc = AutoImageProcessor.from_pretrained(r["modelo"])
            modelo = AutoModelForObjectDetection.from_pretrained(r["modelo"]).eval().to(aparelho)
            ave = next(int(i) for i, n in modelo.config.id2label.items() if n.lower() == "bird")
            _CARREGADO = modelo, proc, ave, aparelho, r
    return _CARREGADO


def detectar(img, confianca=None) -> list:
    """Todas as aves da imagem (PIL, RGB) com confiança a partir do limite."""
    modelo, proc, ave, aparelho, r = _carregar()
    limite = r["confianca"] if confianca is None else confianca
    lado = r["lado_da_imagem"]
    if proc is None:
        res = modelo.predict(img, imgsz=lado, conf=limite, classes=[ave], verbose=False, device=aparelho)[0]
        return [[float(b.conf), *map(float, b.xyxyn[0])] for b in res.boxes]
    import torch
    x = proc(images=img, return_tensors="pt", size={"height": lado, "width": lado}).to(aparelho)
    with torch.no_grad():
        saida = modelo(**x)
    p = saida.logits[0].sigmoid().cpu()[:, ave]
    cx, cy, w, h = saida.pred_boxes[0].cpu().clamp(0, 1).unbind(-1)
    return [[float(p[i]), max(0.0, float(cx[i] - w[i] / 2)), max(0.0, float(cy[i] - h[i] / 2)),
             min(1.0, float(cx[i] + w[i] / 2)), min(1.0, float(cy[i] + h[i] / 2))]
            for i in range(len(p)) if p[i] >= limite]


def principal(caixas: list) -> list:
    """A ave principal: pesa muito a confiança e um pouco o tamanho (medido no teste da Fase 0)."""
    return max(caixas, key=lambda c: c[0] ** 4 * max(0.0, (c[3] - c[1]) * (c[4] - c[2])) ** 0.5)
