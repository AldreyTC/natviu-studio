"""The installed program: Studio in a window of its own, without the Terminal or a browser tab.

The installers (Mac .app, Windows later) start here. It runs the same local server as
`python -m studio serve`, on this computer only, and shows it in a native window (pywebview).
Closing the window closes Studio.

First launch: the photo developer (LightCraft) is downloaded in the background, and on the Mac
Studio offers a shortcut on the desktop.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

from .i18n import _
from .paths import DATA

PORT = int(os.environ.get("STUDIO_PORT", "8765"))
MARK = DATA / "desktop_first_run_done"


def _listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _already_studio(port: int) -> bool:
    """True when the port answers as Studio (another window of it is open)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def _headless(port: int) -> bool:
    """True when the Studio on the port is one an AI app runs with no window (it ends with the app)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=2) as r:
            return bool(json.loads(r.read()).get("headless"))
    except Exception:
        return False


def _take_over(port: int) -> bool:
    """Asks that Studio to step aside (refused while it runs a task) and waits for the port."""
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/handover", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json", "x-studio": "1"})
        urllib.request.urlopen(req, timeout=5).close()
    except Exception:
        return False
    for _i in range(50):
        if not _listening(port):
            return True
        time.sleep(0.1)
    return False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _bundle() -> Path | None:
    """The .app the program runs from (Mac), or None when it runs from the source code."""
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    p = Path(sys.executable).resolve()
    for parent in p.parents:
        if parent.suffix == ".app":
            return parent
    return None


def _offer_shortcut(window) -> None:
    """First launch on the Mac: offers a shortcut on the desktop (asked once)."""
    app = _bundle()
    if MARK.exists() or app is None:
        return
    MARK.parent.mkdir(parents=True, exist_ok=True)
    MARK.write_text(time.strftime("%Y-%m-%d %H:%M"), encoding="utf-8")
    link = Path.home() / "Desktop" / app.stem
    if link.exists() or link.is_symlink() or not str(app).startswith("/Applications/"):
        return
    if window.create_confirmation_dialog(_("Natviu Studio"), _("Put a Natviu Studio shortcut on the desktop?")):
        try:
            link.symlink_to(app)
        except OSError:
            pass


def selftest(raw: str) -> int:
    """`Natviu Studio --selftest <photo.ARW>`: runs every heavy part once on one RAW, inside the
    installed program, and prints what worked. Used to check a new build before it goes out."""
    import tempfile
    from . import tools
    from .develop import _run, crop_xmp, engine
    from .detector import detect
    from .export import preview
    from .identify import model
    ok = True
    report = []

    def say(line):
        report.append(line)
        print(line, flush=True)       # a windowed Windows program has no console: see selftest.txt

    def step(name, fn):
        nonlocal ok
        t = time.time()
        try:
            out = fn()
            say(f"OK   {name} ({time.time() - t:.1f}s) {out if out is not None else ''}")
            return out
        except Exception as e:  # noqa: BLE001 - the report is the point
            ok = False
            say(f"FAIL {name}: {e!r}")

    img = step("read RAW (rawpy)", lambda: preview(Path(raw)))
    if img is not None:
        step("bird detector", lambda: len(detect(img)))

        def people_stars():
            # the measures of travel and event photos; the eye model is run on a made-up face, since
            # the sample photo may show nobody
            import numpy as np
            from . import faces, people
            r = people.rules()
            m = people.measure(img, r["subject"], r["light"])
            shut = faces.eyes_closed(np.asarray(img.convert("L")), {"eyes": [[0.4, 0.5], [0.6, 0.5]]})
            return f"{m['kind']}; eye model answered {max(shut):.2f}"
        step("faces and eyes (stars of travel and event photos)", people_stars)
    step("species model (BioCLIP)", lambda: type(model()[0]).__name__)
    tools.ensure_lightcraft()
    cli, env = engine()
    say(f"     LightCraft: {cli or 'not found'}")
    if cli:
        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp)
            target = w / "out.jpg"
            step("develop with LightCraft", lambda: _run(cli, env, w, Path(raw), crop_xmp(None), {}, target, 800, 85, 0)
                 or (f"{target.stat().st_size // 1024} KB" if target.exists() else None))
    else:
        ok = False
    say("ALL OK" if ok else "SOMETHING FAILED")
    (DATA / "selftest.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    return 0 if ok else 1


def main() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    os.chdir(DATA)      # models that download into the current folder land in the user's data folder
    if len(sys.argv) > 2 and sys.argv[1] == "--selftest":
        return selftest(sys.argv[2])
    if len(sys.argv) > 1 and sys.argv[1] == "--mcp":      # Claude's extension runs the program this way
        from .mcp_server import main as mcp_main
        return mcp_main()
    import webview  # pywebview: only the installed program needs it

    from .app import server
    from . import tools

    port = PORT
    if _listening(port) and _headless(port) and _take_over(port):
        pass                             # an AI app's windowless Studio stepped aside: run our own
    if _listening(port):
        if not _already_studio(port):
            port = _free_port()          # something else uses 8765: Studio takes another port
        else:
            port = None                  # Studio is already running: just show another window of it
    if port is not None:
        server.PORT = port
        import uvicorn
        srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning"))
        threading.Thread(target=srv.run, daemon=True).start()
        for _i in range(100):
            if _listening(port):
                break
            time.sleep(0.1)
    else:
        port = PORT
    threading.Thread(target=tools.ensure_lightcraft, daemon=True).start()

    window = webview.create_window(_("Natviu Studio"), f"http://127.0.0.1:{port}/",
                                   width=1440, height=920, min_size=(900, 600))

    def pick(kind: str):
        """Folder or file chooser of the system, from the window itself."""
        what = webview.FOLDER_DIALOG if kind == "folder" else webview.OPEN_DIALOG
        r = window.create_file_dialog(what)
        return r[0] if r else None

    server.PICKER = pick
    webview.start(_offer_shortcut, window)
    return 0


if __name__ == "__main__":
    sys.exit(main())
