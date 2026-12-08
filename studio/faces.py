"""Finds the faces in a photo and tells whether their eyes are closed, for the automatic stars of
travel and event photos (people.py).

Faces: YuNet, from the OpenCV Zoo (MIT licence), run by OpenCV itself (cv2.FaceDetectorYN): a file
of about 230 KB. Eyes open or closed: open-closed-eye-0001, from Intel's Open Model Zoo (Apache-2.0),
a file of 46 KB, also run by OpenCV. Both are kept in <data folder>/models/, downloaded once.
Settings in rules/detector.yaml, under `faces` and `eyes`.
Everything runs on this computer; no face is recognised, named or stored: only where a face is and
where its eyes are, to measure the sharpness there and whether they are open.
"""
import numpy as np

from .detector import _weights, rules

_LOADED = None
_EYES = None


def _load():
    global _LOADED
    if _LOADED is None:
        import cv2
        r = rules()["faces"]
        _LOADED = cv2.FaceDetectorYN.create(_weights(r), "", (320, 320), float(r["confidence"]), 0.3, 5000), r
    return _LOADED


def _eyes():
    global _EYES
    if _EYES is None:
        import cv2
        r = rules()["eyes"]
        _EYES = cv2.dnn.readNetFromONNX(_weights(r)), r
    return _EYES


def ready() -> None:
    """Loads both models (downloading them the first time). Raises a message for the user if it cannot."""
    _load()
    _eyes()


def _overlap(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - w * h)


def detect(img) -> list:
    """All faces in the image (PIL, RGB, upright): [{"conf", "box": [x1, y1, x2, y2], "eyes": [[x, y],
    [x, y]]}], as fractions of the frame, the surest first."""
    import cv2
    det, r = _load()
    W, H = img.size
    found = []
    for side in r["image_sides"]:
        k = min(1.0, side / max(W, H))
        w, h = max(16, round(W * k)), max(16, round(H * k))
        bgr = cv2.cvtColor(np.asarray(img if (w, h) == img.size else img.resize((w, h))), cv2.COLOR_RGB2BGR)
        det.setInputSize((w, h))
        faces = det.detect(bgr)[1]
        for f in faces if faces is not None else []:
            x, y, fw, fh = (float(v) for v in f[:4])
            box = [max(0.0, x / w), max(0.0, y / h), min(1.0, (x + fw) / w), min(1.0, (y + fh) / h)]
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            found.append(dict(conf=float(f[14]), box=box,
                              eyes=[[float(f[4]) / w, float(f[5]) / h], [float(f[6]) / w, float(f[7]) / h]]))
    found.sort(key=lambda f: -f["conf"])
    kept = []
    for f in found:                        # the same face seen at both sizes: the surest stays
        if all(_overlap(f["box"], g["box"]) < 0.4 for g in kept):
            kept.append(f)
    return kept


def eyes_closed(g: np.ndarray, face: dict) -> list:
    """How sure the model is that each eye of this face is closed: two values from 0 to 1, or an empty
    list when the eyes cannot be read (g: the photo in grey, at its own size; face: one item of
    detect()). The model reads a 32×32 patch of one eye and, alone, changes its mind with small
    changes of the patch. So each eye is read many times (patch sizes, small shifts, mirrored), level
    with the line of the two eyes, and the answers are averaged."""
    import cv2
    net, r = _eyes()
    H, W = g.shape
    (ax, ay), (bx, by) = ((x * W, y * H) for x, y in face["eyes"])
    apart = float(np.hypot(ax - bx, ay - by))
    if apart < 4:
        return []
    # the part of the photo around the eyes, brought down to a size where an eye patch is about 32 px
    x0, x1 = int(max(0, min(ax, bx) - apart)), int(min(W, max(ax, bx) + apart))
    y0, y1 = int(max(0, min(ay, by) - apart)), int(min(H, max(ay, by) + apart))
    part, k = g[y0:y1, x0:x1], min(1.0, float(r["eye_distance_px"]) / apart)
    if not part.size:
        return []                          # both eyes outside the frame
    if k < 1:
        part = cv2.resize(part, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    angle = float(np.degrees(np.arctan2(by - ay, bx - ax)))
    apart *= k
    shut = []
    for x, y in (((ax - x0) * k, (ay - y0) * k), ((bx - x0) * k, (by - y0) * k)):
        patches = []
        for size in r["patch_sizes"]:
            for dx in r["patch_shifts"]:
                for dy in r["patch_shifts"]:
                    cx, cy = x + dx * apart, y + dy * apart
                    M = cv2.getRotationMatrix2D((cx, cy), angle, 32 / (size * apart))
                    M[0, 2] += 16 - cx
                    M[1, 2] += 16 - cy
                    p = cv2.warpAffine(part, M, (32, 32), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                    patches += [p, p[:, ::-1]]
        blob = cv2.dnn.blobFromImages([cv2.cvtColor(np.ascontiguousarray(p), cv2.COLOR_GRAY2BGR) for p in patches],
                                      1 / 255.0, (32, 32), (127, 127, 127), swapRB=False)
        net.setInput(blob)
        # two outputs per patch; measured on 2026-12-08, the first is the one that rises on closed eyes
        shut.append(float(net.forward().reshape(len(patches), 2)[:, 0].mean()))
    return shut
