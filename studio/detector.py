"""Finds the birds in a photo (and, for travel and event photos, the people). Settings in rules/detector.yaml.

Default: YOLOv8m (ultralytics, AGPL-3.0), the most accurate in the phase 0 test.
Alternative: RT-DETR (transformers, Apache-2.0), with `kind: transformers`.
Boxes are [confidence, x1, y1, x2, y2], as fractions of the frame. The model downloads on first use.
"""
import os

import yaml

from .i18n import _
from .paths import DATA, RULES

_LOADED = None
COCO_BIRD = 14  # YOLOv8's "bird" class
COCO_PERSON = 0


def rules() -> dict:
    return yaml.safe_load(open(RULES / "detector.yaml", encoding="utf-8"))


def _device():
    import torch
    return os.environ.get("STUDIO_DEVICE") or (
        "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")


def _weights(r: dict) -> str:
    """The YOLO model file: a path given in the rules, or the file kept in <data folder>/models/
    (downloaded once from model_url)."""
    name = r["model"]
    if os.path.isabs(name) or not r.get("model_url"):
        return name
    f = DATA / "models" / name
    if not f.exists():
        import shutil
        import urllib.request
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".part")
        try:
            with urllib.request.urlopen(r["model_url"], timeout=60) as resp, open(tmp, "wb") as out:
                shutil.copyfileobj(resp, out, 1 << 20)
        except OSError as e:               # no internet, a firewall, the address gone
            tmp.unlink(missing_ok=True)
            raise ValueError(_("Studio needs the internet once to download a model ({name}). Connect and try again.",
                               name=name)) from e
        if r.get("sha256"):                # the file must be the one the rules name, byte for byte
            import hashlib
            if hashlib.sha256(tmp.read_bytes()).hexdigest() != r["sha256"]:
                tmp.unlink()
                raise ValueError(_("The model downloaded ({name}) is not the expected file. Try again later.", name=name))
        tmp.replace(f)
    return str(f)


def _load():
    global _LOADED
    if _LOADED is None:
        r = rules()
        if r.get("kind", "yolo") == "yolo":
            # Ultralytics replaces PIL's Image.open for the whole program and, on a file it cannot
            # read, tries to install a package from the internet. Studio installs nothing by itself:
            # that is switched off, and PIL's own opener is put back.
            import os
            from PIL import Image
            os.environ.setdefault("YOLO_AUTOINSTALL", "false")
            pil_open = Image.open
            from ultralytics import YOLO
            from ultralytics.utils import patches
            Image.open = getattr(patches, "_image_open", pil_open)
            _LOADED = YOLO(_weights(r)), None, COCO_BIRD, _device(), r
        else:
            from transformers import AutoImageProcessor, AutoModelForObjectDetection
            device = _device()
            proc = AutoImageProcessor.from_pretrained(r["model"])
            model = AutoModelForObjectDetection.from_pretrained(r["model"]).eval().to(device)
            bird = next(int(i) for i, n in model.config.id2label.items() if n.lower() == "bird")
            _LOADED = model, proc, bird, device, r
    return _LOADED


def detect(img, confidence=None, what: str = "bird") -> list:
    """All birds (or, with what="person", all people) in the image (PIL, RGB) at or above the
    confidence threshold."""
    model, proc, bird, device, r = _load()
    if what == "person":
        bird = COCO_PERSON if proc is None else next(
            int(i) for i, n in model.config.id2label.items() if n.lower() == "person")
    threshold = r["confidence"] if confidence is None else confidence
    side = r["image_side"]
    if proc is None:
        res = model.predict(img, imgsz=side, conf=threshold, classes=[bird], verbose=False, device=device)[0]
        return [[float(b.conf), *map(float, b.xyxyn[0])] for b in res.boxes]
    import torch
    x = proc(images=img, return_tensors="pt", size={"height": side, "width": side}).to(device)
    with torch.no_grad():
        out = model(**x)
    p = out.logits[0].sigmoid().cpu()[:, bird]
    cx, cy, w, h = out.pred_boxes[0].cpu().clamp(0, 1).unbind(-1)
    return [[float(p[i]), max(0.0, float(cx[i] - w[i] / 2)), max(0.0, float(cy[i] - h[i] / 2)),
             min(1.0, float(cx[i] + w[i] / 2)), min(1.0, float(cy[i] + h[i] / 2))]
            for i in range(len(p)) if p[i] >= threshold]


def main_bird(boxes: list) -> list:
    """The main bird: confidence weighs a lot, size a little (measured in the phase 0 test)."""
    return max(boxes, key=lambda c: c[0] ** 4 * max(0.0, (c[3] - c[1]) * (c[4] - c[2])) ** 0.5)
