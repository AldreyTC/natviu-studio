"""Teste de risco (b): detectores de licença Apache contra o YOLOv8m.

Compara cada detector com as caixas conferidas de um acervo já processado. SÓ LÊ o acervo.

    python testes/detector.py rodar  <pasta _estudio do acervo> <saida.json> [--aparelho mps] [--pesos-yolo yolov8m.pt]
    python testes/detector.py medir  <saida.json>

Em cada <pasta>/<dia>/ espera: assunto.json (caixas conferidas, em fração do quadro; a primeira é a ave
principal), triagem.csv (caixa que o YOLOv8 tinha dado) e prev/<foto>.jpg (prévia de 1600 px).
Precisa de torch, transformers 4.57, ultralytics (só para a comparação) e pillow.
"""
import argparse
import csv
import json
from pathlib import Path

CONF_MIN = 0.05
MODELOS = {  # nome: (tipo, repositório, lado da imagem na entrada)
    "yolov8m-1280": ("yolo", None, 1280),
    "dfine-m-640": ("hf", "ustc-community/dfine-medium-coco", 640),
    "dfine-l-640": ("hf", "ustc-community/dfine-large-coco", 640),
    "rtdetr-r50-640": ("hf", "PekingU/rtdetr_r50vd", 640),
    "dfine-m-1280": ("hf", "ustc-community/dfine-medium-coco", 1280),
    "dfine-l-1280": ("hf", "ustc-community/dfine-large-coco", 1280),
    "rtdetr-r50-1280": ("hf", "PekingU/rtdetr_r50vd", 1280),
}


def fotos(base: Path):
    for arq in sorted(base.glob("20*/assunto.json")):
        dia = arq.parent
        tri = {r["arquivo"].rsplit(".", 1)[0]: r for r in csv.DictReader(open(dia / "triagem.csv", encoding="utf-8"))}
        for nome, info in sorted(json.loads(arq.read_text()).items()):
            if info.get("tipo") != "a" or not info.get("caixas"):
                continue
            auto = [float(v) for v in tri[nome]["caixa"].split(",")] if tri[nome]["caixa"] else None
            principal = info["caixas"][0]
            # "do detector": a caixa conferida é a própria caixa do YOLOv8 aceita; "à mão": marcada em décimos
            do_yolo = bool(auto) and all(abs(a - b) < 0.0015 for a, b in zip(auto, principal))
            yield dict(id=f"{dia.name}/{nome}", previa=str(dia / "prev" / f"{nome}.jpg"),
                       caixas=info["caixas"], origem="detector" if do_yolo else "mao")


class Detector:
    def __init__(self, nome, aparelho, pesos_yolo):
        self.tipo, repo, self.lado = MODELOS[nome]
        self.aparelho = aparelho
        if self.tipo == "yolo":
            from ultralytics import YOLO
            self.modelo = YOLO(pesos_yolo)
        else:
            from transformers import AutoImageProcessor, AutoModelForObjectDetection
            self.proc = AutoImageProcessor.from_pretrained(repo)
            self.modelo = AutoModelForObjectDetection.from_pretrained(repo).eval().to(aparelho)
            self.ave = next(int(i) for i, n in self.modelo.config.id2label.items() if n.lower() == "bird")

    def __call__(self, img):
        """Lista de [confiança, x1, y1, x2, y2] em fração do quadro, só da classe ave."""
        if self.tipo == "yolo":
            r = self.modelo.predict(img, imgsz=self.lado, conf=CONF_MIN, classes=[14], verbose=False,
                                    device=self.aparelho)[0]
            return [[float(b.conf), *map(float, b.xyxyn[0])] for b in r.boxes]
        import torch
        x = self.proc(images=img, return_tensors="pt", size={"height": self.lado, "width": self.lado}).to(self.aparelho)
        with torch.no_grad():
            saida = self.modelo(**x)
        prob = saida.logits[0].sigmoid().cpu()
        cx, cy, w, h = saida.pred_boxes[0].cpu().unbind(-1)
        p = prob[:, self.ave]
        return [[float(p[i]), float(cx[i] - w[i] / 2), float(cy[i] - h[i] / 2), float(cx[i] + w[i] / 2),
                 float(cy[i] + h[i] / 2)] for i in range(len(p)) if p[i] >= CONF_MIN]


def rodar(a):
    from PIL import Image
    itens = list(fotos(Path(a.base)))
    if a.limite:
        itens = itens[:: max(1, len(itens) // a.limite)][:a.limite]
    saida = Path(a.saida)
    res = json.loads(saida.read_text()) if saida.exists() else {"fotos": {}, "deteccoes": {}}
    res["fotos"].update({f["id"]: dict(caixas=f["caixas"], origem=f["origem"]) for f in itens})
    for nome in a.modelos or MODELOS:
        feitos = res["deteccoes"].setdefault(nome, {})
        falta = [f for f in itens if f["id"] not in feitos]
        if not falta:
            continue
        det = Detector(nome, a.aparelho, a.pesos_yolo)
        for k, f in enumerate(falta, 1):
            feitos[f["id"]] = det(Image.open(f["previa"]).convert("RGB"))
            if k % 100 == 0 or k == len(falta):
                saida.write_text(json.dumps(res))
                print(nome, k, len(falta), flush=True)


def iou(a, b):
    x = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    y = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    i = x * y
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def medir(a):
    res = json.loads(Path(a.saida).read_text())
    for origem in ("todas", "detector", "mao"):
        ids = [i for i, f in res["fotos"].items() if origem in ("todas", f["origem"])]
        print(f"\n== caixas: {origem} ({len(ids)} fotos)")
        print(f"{'detector':<17}{'conf':>5}{'escolhida certa':>17}{'achou':>8}{'achou 0,3':>11}{'sem nada':>10}{'caixas/foto':>13}")
        for nome, det in res["deteccoes"].items():
            ids_n = [i for i in ids if i in det]
            for conf in (0.08, 0.2, 0.35):
                certa = achou = frouxo = nada = total = 0
                for i in ids_n:
                    alvo = res["fotos"][i]["caixas"][0]
                    c = [d for d in det[i] if d[0] >= conf]
                    total += len(c)
                    if not c:
                        nada += 1
                        continue
                    # a mesma escolha do programa: maior confiança x área
                    m = max(c, key=lambda d: d[0] * (d[3] - d[1]) * (d[4] - d[2]))
                    certa += iou(m[1:], alvo) >= 0.5
                    achou += any(iou(d[1:], alvo) >= 0.5 for d in c)
                    frouxo += any(iou(d[1:], alvo) >= 0.3 for d in c)
                n = len(ids_n) or 1
                print(f"{nome:<17}{conf:>5}{100 * certa / n:>16.1f}%{100 * achou / n:>7.1f}%{100 * frouxo / n:>10.1f}%"
                      f"{100 * nada / n:>9.1f}%{total / n:>13.2f}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="acao", required=True)
    r = s.add_parser("rodar")
    r.add_argument("base")
    r.add_argument("saida")
    r.add_argument("--aparelho", default="cpu")
    r.add_argument("--pesos-yolo", default="yolov8m.pt")
    r.add_argument("--modelos", nargs="*", choices=list(MODELOS))
    r.add_argument("--limite", type=int, default=0, help="amostra espalhada de N fotos (0 = todas)")
    m = s.add_parser("medir")
    m.add_argument("saida")
    a = p.parse_args()
    rodar(a) if a.acao == "rodar" else medir(a)
