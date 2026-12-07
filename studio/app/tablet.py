"""Review from a tablet or phone on the same Wi-Fi (phase 3b).

Off by default. When the user turns it on in the computer's interface, a second, small server starts
on the computer's Wi-Fi address (port 8766). It offers only the review: days, thumbnails, stars,
reject, species of the scenes and "approve the day". Nothing else: no folders, no moving files, no
.xmp, no export.

Safety:
- Entry needs the 6-digit code shown on the computer screen (also inside the QR code). After
  MAX_FAILURES wrong codes no code is accepted until the user asks the computer for a new one.
- A correct code gives the device a random token in a cookie (HttpOnly, SameSite=Strict).
- Host must be the computer's IP address and port (blocks DNS rebinding); every change needs the
  X-Studio header (other sites cannot send it).
- Plain HTTP: fine on the home Wi-Fi, not on a public one (the interface says so).
Turning it off stops the server and forgets every device.
"""
from __future__ import annotations
import json
import re
import secrets
import socket
import threading
import time
from datetime import datetime
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from .. import i18n
from ..i18n import _
from ..paths import WORK
from . import server as S

MAX_FAILURES = 8
COOKIE = "studio_tablet"
STATE = dict(on=False, ip="", port=0, code="", tokens={}, failures=0, changes=0, server=None, thread=None,
             firewall={}, fixing=False)
_lock = threading.Lock()


def lan_ip() -> str:
    """The computer's address on the local network (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        ip = ""
    finally:
        s.close()
    return "" if ip.startswith("127.") else ip


def new_code() -> str:
    return f"{secrets.randbelow(10 ** 6):06d}"


def url() -> str:
    return f"http://{STATE['ip']}:{STATE['port']}/"


def status() -> dict:
    out = dict(on=STATE["on"], url="", code="", qr="", changes=STATE["changes"],
               devices=[device_name(t["device"]) for t in STATE["tokens"].values()],
               locked=STATE["failures"] >= MAX_FAILURES, firewall=STATE["firewall"], fixing=STATE["fixing"])
    if STATE["on"]:
        out.update(url=url(), code=STATE["code"])
        try:
            import segno
            out["qr"] = segno.make(f"{url()}#c={STATE['code']}", error="m").svg_inline(
                scale=5, border=2, dark="#0F0E0B", light="#F2ECE2", omitsize=True)
        except ImportError:
            pass
    return out


def start() -> dict:
    import uvicorn
    with _lock:
        if STATE["on"]:
            return status()
        ip = lan_ip()
        if not ip:
            raise HTTPException(400, _("This computer is not on a network. Connect it to the Wi-Fi first."))
        for port in range(S.PORT + 1, S.PORT + 11):
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # as uvicorn does
                try:
                    probe.bind((ip, port))
                except OSError:
                    continue
            break
        else:
            raise HTTPException(400, _("No free port for the tablet."))
        server = uvicorn.Server(uvicorn.Config(lan, host=ip, port=port, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        for _i in range(50):
            if server.started or not thread.is_alive():
                break
            time.sleep(0.1)
        if not server.started:
            server.should_exit = True
            raise HTTPException(500, _("The tablet server did not start."))
        STATE.update(on=True, ip=ip, port=port, code=new_code(), tokens={}, failures=0, server=server, thread=thread)
    look_at_firewall()
    return status()


def look_at_firewall() -> None:
    """Windows: is the tablet blocked by the firewall? Read in the background (a few seconds)."""
    from . import firewall

    def run():
        STATE["firewall"] = firewall.check()
    threading.Thread(target=run, daemon=True).start()


def fix_firewall() -> dict:
    """Asks Windows (its administrator prompt) to let the tablet in; then looks again."""
    from . import firewall
    with _lock:                       # a double click must not open two administrator prompts
        if STATE["fixing"]:
            return status()
        STATE["fixing"] = True

    def run():
        try:
            firewall.allow(S.PORT + 1, S.PORT + 10)
            STATE["firewall"] = firewall.check()
        finally:
            STATE["fixing"] = False
    threading.Thread(target=run, daemon=True).start()
    return status()


def stop() -> dict:
    with _lock:
        if STATE["server"]:
            STATE["server"].should_exit = True
            STATE["thread"].join(timeout=5)
        STATE.update(on=False, code="", tokens={}, failures=0, server=None, thread=None)
    return status()


def renew_code() -> dict:
    with _lock:
        STATE.update(code=new_code(), failures=0)
    return status()


# ---------- the small server the tablet talks to ----------

lan = FastAPI(title="Natviu Studio review", docs_url=None, redoc_url=None, openapi_url=None)
OPEN = {"/", "/api/hello", "/api/login", "/static/app.css", "/static/review.css", "/static/review.js", "/static/search.js", "/static/theme.js"}


@lan.middleware("http")
async def guard(request: Request, call_next):
    if not STATE["on"] or request.headers.get("host", "") != f"{STATE['ip']}:{STATE['port']}":
        return JSONResponse({"error": "host"}, status_code=403)
    if request.method != "GET" and request.headers.get("x-studio") != "1":
        return JSONResponse({"error": "origin"}, status_code=403)
    if request.url.path not in OPEN and request.cookies.get(COOKIE) not in STATE["tokens"]:
        return JSONResponse({"error": "login"}, status_code=401)
    return await call_next(request)


@lan.get("/")
def page():
    return FileResponse(S.STATIC / "review.html", headers={"Cache-Control": "no-store"})


@lan.get("/static/{name}")
def static(name: str):
    if name not in ("app.css", "review.css", "review.js", "search.js", "theme.js"):
        raise HTTPException(404)
    return FileResponse(S.STATIC / name, headers={"Cache-Control": "no-store"})


@lan.get("/api/hello")
def hello():
    """Language and texts for the code screen. No photo data."""
    return {"language": i18n.language(), "strings": i18n.catalog() if i18n.language() != "en" else {}}


@lan.post("/api/login")
def login(request: Request, body: dict = Body(...)):
    with _lock:
        if STATE["failures"] >= MAX_FAILURES:
            raise HTTPException(429, _("Too many wrong codes. Ask the computer for a new code."))
        if not secrets.compare_digest(str(body.get("code", "")).strip(), STATE["code"]):
            STATE["failures"] += 1
            raise HTTPException(403, _("Wrong code. Look at the computer screen."))
        token = secrets.token_urlsafe(24)
        STATE["tokens"][token] = dict(since=time.time(), device=request.headers.get("user-agent", "")[:120])
    r = JSONResponse({"ok": True})
    r.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=12 * 3600)
    return r


def changed():
    STATE["changes"] += 1


def approval(day: str) -> dict:
    work = Path(S.need_sheet()["destination"]) / WORK / S._day(day)
    return S.read_json(work / "review.json", {}).get("approved") or {}


@lan.get("/api/days")
def days():
    sheet = S.need_sheet()
    out = []
    for d in S.library()["days"]:
        work = Path(sheet["destination"]) / WORK / d["day"]
        out.append(dict(d, identified=(work / "ids.json").exists(), approved=approval(d["day"])))
    return {"expedition": sheet.get("expedition", ""), "days": out}


@lan.get("/api/day/{day}")
def day_photos(day: str):
    keep = ("key", "name", "time", "place", "stars", "origin", "rejected", "species", "suggested",
            "develop", "develop_yours", "record")
    return {"photos": [{k: p[k] for k in keep} for p in S.library_day(day)["photos"]]}


@lan.get("/api/thumb/{day}/{key}")
def thumb(day: str, key: str, size: str = "s"):
    return S.thumb(day, key, size)


@lan.post("/api/mark/{day}/{key}")
def mark(day: str, key: str, body: dict = Body(...)):
    r = S.mark(day, key, {k: v for k, v in body.items() if k in ("stars", "rejected", "develop")})
    changed()
    return r


@lan.get("/api/scenes/{day}")
def scenes(day: str):
    v = S.identify_view(day)
    v["approved"] = approval(day)
    return v


@lan.post("/api/confirm/{day}")
def confirm(day: str, body: dict = Body(...)):
    r = S.confirm_species(day, body)
    changed()
    return r


@lan.get("/api/species")
def species():
    return S.species_names()


@lan.post("/api/approve/{day}")
def approve(day: str):
    """Accepts the remaining suggestions and marks the day as reviewed."""
    sheet = S.need_sheet()
    work = Path(sheet["destination"]) / WORK / S._day(day)
    accepted = S.confirm_species(day, {"accept_suggestions": True})["changed"]
    with S.WRITE:
        rv = S.read_json(work / "review.json", {"photos": {}})
        rv["approved"] = dict(at=datetime.now().isoformat(timespec="minutes"), by="tablet")
        (work / "review.json").write_text(json.dumps(rv, ensure_ascii=False, indent=1), encoding="utf-8")
    changed()
    return {"accepted": accepted, "approved": rv["approved"]}


def device_name(agent: str) -> str:
    for word in ("iPad", "iPhone", "Android", "Windows", "Mac"):
        if re.search(word, agent, re.I):
            return word
    return ""
