"""Programs Studio uses but does not ship: downloaded on first launch into <data folder>/tools/.

For now only LightCraft, the RAW developer (rules/editing.yaml › lightcraft_export › download).
"""
import shutil
import sys
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

import yaml

from .paths import DATA, RULES

TOOLS = DATA / "tools"
_LOCK = threading.Lock()
STATUS = {"lightcraft": ""}      # "", "downloading", "ready", "failed"


def _entry() -> dict:
    ed = yaml.safe_load((RULES / "editing.yaml").read_text(encoding="utf-8"))
    key = "darwin" if sys.platform == "darwin" else "windows" if sys.platform.startswith("win") else sys.platform
    return (ed["lightcraft_export"].get("download") or {}).get(key) or {}


def lightcraft_path() -> Path:
    e = _entry()
    return TOOLS / "lightcraft" / e["program"] if e.get("program") else TOOLS / "lightcraft" / "-"


def ensure_lightcraft() -> None:
    """Downloads and unpacks LightCraft once, when no other copy is set or found."""
    from .develop import engine
    with _LOCK:
        if engine()[0]:
            STATUS["lightcraft"] = "ready"
            return
        e = _entry()
        if not e.get("url"):
            return
        STATUS["lightcraft"] = "downloading"
        dest = TOOLS / "lightcraft"
        try:
            TOOLS.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=TOOLS) as tmp:
                z = Path(tmp) / "lc.zip"
                with urllib.request.urlopen(e["url"], timeout=60) as r, open(z, "wb") as f:
                    shutil.copyfileobj(r, f, 1 << 20)
                with zipfile.ZipFile(z) as zf:
                    zf.extractall(Path(tmp) / "x")
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.move(str(Path(tmp) / "x"), dest)
            p = lightcraft_path()
            p.chmod(0o755)
            STATUS["lightcraft"] = "ready" if p.is_file() else "failed"
        except Exception:
            STATUS["lightcraft"] = "failed"
