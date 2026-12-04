"""Phase 0 risk test (b): Apache-licensed detectors against YOLOv8m.

Compares each detector with the checked boxes of an already processed archive. READ-ONLY on the archive.

    python tests/detector.py run      <archive work folder> <out.json> [--device mps] [--yolo-weights yolov8m.pt]
    python tests/detector.py measure  <out.json>

The archive was produced by the Portuguese pilot, so each <folder>/<day>/ is expected to hold the pilot's
files: assunto.json (checked boxes as fractions of the frame; the first is the main bird), triagem.csv
(the box YOLOv8 had given, column "caixa") and prev/<photo>.jpg (1600 px preview).
Needs torch, transformers 4.57, ultralytics (for the comparison only) and pillow.
"""
import argparse
import csv
import json
from pathlib import Path

MIN_CONF = 0.05
MODELS = {  # name: (kind, repository, input image side)
    "yolov8m-1280": ("yolo", None, 1280),
    "dfine-m-640": ("hf", "ustc-community/dfine-medium-coco", 640),
    "dfine-l-640": ("hf", "ustc-community/dfine-large-coco", 640),
    "rtdetr-r50-640": ("hf", "PekingU/rtdetr_r50vd", 640),
    "dfine-m-1280": ("hf", "ustc-community/dfine-medium-coco", 1280),
    "dfine-l-1280": ("hf", "ustc-community/dfine-large-coco", 1280),
    "rtdetr-r50-1280": ("hf", "PekingU/rtdetr_r50vd", 1280),
}
RULES = {  # how the main bird is chosen among the boxes [conf, x1, y1, x2, y2]
    "old (conf x area)": lambda d: d[0] * (d[3] - d[1]) * (d[4] - d[2]),
    "new (conf^4 x sqrt(area))": lambda d: d[0] ** 4 * max(0.0, (d[3] - d[1]) * (d[4] - d[2])) ** 0.5,
}


def photos(base: Path):
    for f in sorted(base.glob("20*/assunto.json")):
        day = f.parent
        tri = {r["arquivo"].rsplit(".", 1)[0]: r for r in csv.DictReader(open(day / "triagem.csv", encoding="utf-8"))}
        for name, info in sorted(json.loads(f.read_text()).items()):
            if info.get("tipo") != "a" or not info.get("caixas"):
                continue
            auto = [float(v) for v in tri[name]["caixa"].split(",")] if tri[name]["caixa"] else None
            main = info["caixas"][0]
            # "detector": the checked box is YOLOv8's own accepted box; "hand": drawn on a 10% grid
            from_yolo = bool(auto) and all(abs(a - b) < 0.0015 for a, b in zip(auto, main))
            yield dict(id=f"{day.name}/{name}", preview=str(day / "prev" / f"{name}.jpg"),
                       boxes=info["caixas"], origin="detector" if from_yolo else "hand")


class Detector:
    def __init__(self, name, device, yolo_weights):
        self.kind, repo, self.side = MODELS[name]
        self.device = device
        if self.kind == "yolo":
            from ultralytics import YOLO
            self.model = YOLO(yolo_weights)
        else:
            from transformers import AutoImageProcessor, AutoModelForObjectDetection
            self.proc = AutoImageProcessor.from_pretrained(repo)
            self.model = AutoModelForObjectDetection.from_pretrained(repo).eval().to(device)
            self.bird = next(int(i) for i, n in self.model.config.id2label.items() if n.lower() == "bird")

    def __call__(self, img):
        """List of [confidence, x1, y1, x2, y2] as fractions of the frame, bird class only."""
        if self.kind == "yolo":
            r = self.model.predict(img, imgsz=self.side, conf=MIN_CONF, classes=[14], verbose=False,
                                   device=self.device)[0]
            return [[float(b.conf), *map(float, b.xyxyn[0])] for b in r.boxes]
        import torch
        x = self.proc(images=img, return_tensors="pt", size={"height": self.side, "width": self.side}).to(self.device)
        with torch.no_grad():
            out = self.model(**x)
        prob = out.logits[0].sigmoid().cpu()
        cx, cy, w, h = out.pred_boxes[0].cpu().unbind(-1)
        p = prob[:, self.bird]
        return [[float(p[i]), float(cx[i] - w[i] / 2), float(cy[i] - h[i] / 2), float(cx[i] + w[i] / 2),
                 float(cy[i] + h[i] / 2)] for i in range(len(p)) if p[i] >= MIN_CONF]


def run(a):
    from PIL import Image
    items = list(photos(Path(a.base)))
    if a.limit:
        items = items[:: max(1, len(items) // a.limit)][:a.limit]
    out = Path(a.out)
    res = json.loads(out.read_text()) if out.exists() else {"photos": {}, "detections": {}}
    res["photos"].update({f["id"]: dict(boxes=f["boxes"], origin=f["origin"]) for f in items})
    for name in a.models or MODELS:
        done = res["detections"].setdefault(name, {})
        todo = [f for f in items if f["id"] not in done]
        if not todo:
            continue
        det = Detector(name, a.device, a.yolo_weights)
        for k, f in enumerate(todo, 1):
            done[f["id"]] = det(Image.open(f["preview"]).convert("RGB"))
            if k % 100 == 0 or k == len(todo):
                out.write_text(json.dumps(res))
                print(name, k, len(todo), flush=True)


def iou(a, b):
    x = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    y = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    i = x * y
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def measure(a):
    res = json.loads(Path(a.out).read_text())
    for rule_name, rule in RULES.items():
        for origin in ("all", "detector", "hand"):
            ids = [i for i, f in res["photos"].items() if origin in ("all", f["origin"])]
            print(f"\n== main-bird rule: {rule_name} · boxes: {origin} ({len(ids)} photos)")
            print(f"{'detector':<17}{'conf':>5}{'chosen right':>14}{'found':>8}{'found 0.3':>11}{'none':>8}{'boxes/photo':>13}")
            for name, det in res["detections"].items():
                ids_n = [i for i in ids if i in det]
                for conf in (0.08, 0.2, 0.35):
                    right = found = loose = none = total = 0
                    for i in ids_n:
                        target = res["photos"][i]["boxes"][0]
                        c = [d for d in det[i] if d[0] >= conf]
                        total += len(c)
                        if not c:
                            none += 1
                            continue
                        m = max(c, key=rule)
                        right += iou(m[1:], target) >= 0.5
                        found += any(iou(d[1:], target) >= 0.5 for d in c)
                        loose += any(iou(d[1:], target) >= 0.3 for d in c)
                    n = len(ids_n) or 1
                    print(f"{name:<17}{conf:>5}{100 * right / n:>13.1f}%{100 * found / n:>7.1f}%{100 * loose / n:>10.1f}%"
                          f"{100 * none / n:>7.1f}%{total / n:>13.2f}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="action", required=True)
    r = s.add_parser("run")
    r.add_argument("base")
    r.add_argument("out")
    r.add_argument("--device", default="cpu")
    r.add_argument("--yolo-weights", default="yolov8m.pt")
    r.add_argument("--models", nargs="*", choices=list(MODELS))
    r.add_argument("--limit", type=int, default=0, help="spread sample of N photos (0 = all)")
    m = s.add_parser("measure")
    m.add_argument("out")
    a = p.parse_args()
    run(a) if a.action == "run" else measure(a)
