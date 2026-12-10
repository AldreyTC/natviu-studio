"""Natviu Studio for AI assistants: an MCP server over stdio (`python -m studio mcp`).

Claude (or any tool that speaks MCP, the Model Context Protocol) asks in plain words; this server
turns each question into the calls the screens already make, through Studio's local API:
- when Studio is open (the program or `python -m studio serve`), it talks to it on 127.0.0.1:8765
  (`STUDIO_PORT`), so the screens and the AI see the same expedition;
- when it is not, it serves the same API from this process on that port (127.0.0.1 only), so there
  is never a second Studio on the same files. When the user then opens the program, it asks this
  process to step aside (/api/handover, refused while a task runs) and runs its own, so the window
  does not depend on the AI app; from then on this process talks to the window's Studio.
  If the port cannot be used, the API runs inside this process without listening.

The photos never leave the computer: tools return text, and `photo_preview` a small JPEG with no
metadata. Tools that change files work in two calls: the first returns the plan and a plan code,
the AI shows the plan to the user and asks, the second call with the code does it. Nothing here
deletes a file; moves keep their undo log; a .xmp made by the user is never changed (same rules as
the screens, which this only calls).

Needs the official MCP Python SDK (`pip install "mcp>=2.3,<3"`, Python 3.10 or newer).
"""
from __future__ import annotations

import difflib
import hashlib
import io
import json
import logging
import os
import sys
from typing import Any

PORT = int(os.environ.get("STUDIO_PORT", "8765"))

try:
    import httpx
    from mcp.server.mcpserver import Image, MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp_types import ToolAnnotations
except ImportError:  # pragma: no cover - explained to the user instead
    print("Natviu Studio MCP needs the MCP SDK: pip install \"mcp>=2.3,<3\" (Python 3.10 or newer).",
          file=sys.stderr)
    raise

INSTRUCTIONS = """\
Natviu Studio organises, identifies, rates, develops and exports a birder's photos from an
expedition (a trip). Everything runs on the user's computer; photos are not uploaded.

How to work:
- Start with list_expeditions. Days are YYYY-MM-DD. A photo is named by its key (file name without
  extension); a scene is a burst of photos of the same bird.
- Tools marked "changes files" work in two calls. Call once without plan_code: you get the plan
  and a plan_code. Show the plan to the user in plain words and ask. Only after the user says yes,
  call again with the same arguments and that plan_code. Never invent a plan_code.
- Long tasks (reading the card, identify, export, the book) run in the background: check
  job_status until running is false, and report the result or the error.
- Nothing is ever deleted: "discard" only marks a photo; older files go to a _to_delete folder.
- Passing expedition=... opens that expedition in Studio, also in the user's open window: tell the
  user when you switch to another expedition.
- Answer in the user's language. Species names come in the language set in Studio.
- Publishing on eBird or WikiAves is done by the user, with Studio's browser extension.
- Publishing on iNaturalist is done in Studio's Publish screen, with the user's own key.
- Posts for Instagram and Facebook: Studio makes the images and the caption and keeps the agenda
  (list_posts, make_post, save_post_images). Studio itself never posts. If the user has their own
  cloud (send_post_to_cloud), it reminds them on Telegram at the time, or posts by itself once they
  approve it on the phone. Otherwise the user posts, or a scheduler does, from the saved folder.
"""

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
# Reads that take expedition=... may switch the expedition open in Studio, so they are not read-only.
LOOK = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)

mcp = MCPServer("Natviu Studio", instructions=INSTRUCTIONS)
logging.getLogger("httpx").setLevel(logging.WARNING)    # one line per request would fill the log


# ---------- talking to Studio: the open program, or the same API inside this process ----------

class StudioError(ToolError):
    """A message for the AI to read (and pass on to the user)."""


_inside = None      # httpx transport to the API in this process, when the port could not be served
_serving = False    # True while this process serves Studio's API on the port itself
_handed = 0.0       # when this process last stepped aside for the program's window


def _base() -> str:
    return f"http://127.0.0.1:{PORT}"


def _serve_here() -> bool:
    """Serves Studio's API from this process on 127.0.0.1:PORT (a thread), so the program, if the
    user opens it now, finds this Studio and shows it instead of starting a second one."""
    import socket
    import threading
    import time

    import uvicorn

    from .app import server
    server.PORT = PORT                  # the API checks the Host header against its port
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", PORT)) == 0:
            return False                # something else took the port
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=PORT, log_level="warning",
                                        access_log=False, log_config=None))

    def step_aside():
        global _serving, _handed
        _serving, _handed = False, time.time()
        server.HANDOVER = None
        srv.should_exit = True

    server.HANDOVER = step_aside
    threading.Thread(target=srv.run, daemon=True, name="studio-api").start()
    for _ in range(100):
        if srv.started:
            return True
        if not any(t.name == "studio-api" for t in threading.enumerate()):
            return False                # could not bind
        time.sleep(0.05)
    return srv.started


async def _client() -> httpx.AsyncClient:
    """The Studio that answers on the port (the open program, or this process once it serves it);
    otherwise Studio's API inside this process. Only a refused connection (nothing listening) means
    "not open": a busy Studio is waited for, so the AI never ends up talking to two Studios."""
    global _inside, _serving
    headers = {"x-studio": "1"}
    if _inside is not None:             # stay with the Studio already chosen in this process
        return httpx.AsyncClient(transport=_inside, base_url=_base(), headers=headers, timeout=600)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60, connect=0.8)) as c:
            r = await c.get(_base() + "/api/state")
            if r.status_code == 200 and "expeditions" in r.json():
                return httpx.AsyncClient(base_url=_base(), headers=headers, timeout=600)
    except (httpx.ConnectError, httpx.ConnectTimeout):
        import time
        if _serving:
            raise StudioError("Studio stopped answering. Try again in a moment.")
        if time.time() - _handed < 30:      # the program's window is starting its own Studio
            raise StudioError("Studio is opening in its window. Try again in a moment.")
        if _serve_here():
            _serving = True
            return httpx.AsyncClient(base_url=_base(), headers=headers, timeout=600)
    except httpx.TimeoutException:
        raise StudioError("Studio is open but not answering (busy?). Try again in a minute.")
    except (httpx.HTTPError, ValueError):
        pass                                   # something else on that port: not Studio
    from .app import server
    server.PORT = PORT
    _inside = httpx.ASGITransport(app=server.app)
    return httpx.AsyncClient(transport=_inside, base_url=_base(), headers=headers, timeout=600)


async def api(method: str, path: str, body: dict | None = None, params: dict | None = None, raw: bool = False):
    async with await _client() as c:
        r = await c.request(method, path, json=body if method != "GET" else None, params=params)
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail") or r.json().get("error") or r.text
        except ValueError:
            detail = r.text
        raise StudioError(str(detail) or f"Studio answered {r.status_code}")
    return r.content if raw else r.json()


async def use(expedition: str | None) -> dict:
    """Opens the expedition asked for (if another one is open) and returns Studio's state."""
    st = await api("GET", "/api/state")
    if expedition and expedition != st.get("current"):
        if expedition not in st["expeditions"]:
            raise StudioError(f"No expedition named {expedition!r}. Known: {', '.join(st['expeditions']) or 'none'}.")
        st = await api("POST", "/api/expedition/open", {"name": expedition})
    if not st.get("current"):
        raise StudioError("No expedition is open. Create one in Studio (Organise), or pass expedition=…; "
                          f"known: {', '.join(st['expeditions']) or 'none'}.")
    return st


async def busy() -> None:
    job = await api("GET", "/api/job")
    if job.get("running"):
        raise StudioError(f"Studio is still busy with '{job['kind']}'. Check job_status and try again when it ends.")


# ---------- plan codes: a change happens only on the second call, after the user's OK ----------
# The code is a fingerprint of the plan itself, so the AI can only have it by asking for the plan, and
# it stops matching as soon as anything in the plan changes (also after the change is done). No
# memory is kept here, so a code still works when the AI app restarts this server between two turns.

def _code(tool: str, args: dict, plan: Any) -> str:
    text = json.dumps([tool, args, plan], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def plan_or_go(tool: str, args: dict, plan: Any, plan_code: str | None) -> dict | None:
    """Without a code: returns the plan to show, with its code. With the plan's code: None (go)."""
    code = _code(tool, args, plan)
    if plan_code:
        if plan_code == code:
            return None
        raise StudioError("This plan_code does not match the current plan (something changed, or it "
                          "was already done). Call again without plan_code to get the new plan.")
    return {"plan": plan, "plan_code": code, "nothing_changed_yet": True,
            "next": "Show this plan to the user and ask. If they agree, call again with the same arguments "
                    "and this plan_code."}


def started(job: dict, what: str) -> dict:
    return {"started": job.get("kind"), "what": what, "next": "Call job_status until running is false."}


# ---------- read-only tools ----------

@mcp.tool(title="List expeditions", annotations=READ)
async def list_expeditions() -> dict:
    """The expeditions Studio knows, which one is open, and the open one's days and places."""
    st = await api("GET", "/api/state")
    out = {"expeditions": st["expeditions"], "open": st.get("current"), "language": st.get("language")}
    if st.get("current"):
        s = st["sheet"]
        lib = await api("GET", "/api/library")
        out.update(title=s.get("title"), country=s.get("country"), state=s.get("state"),
                   start=s.get("start"), end=s.get("end"),
                   days=[dict(day=d["day"], place=d["place"], folders=len(d["folders"])) for d in lib["days"]])
    return out


@mcp.tool(title="Day summary", annotations=LOOK)
async def day_summary(day: str, expedition: str | None = None) -> dict:
    """One day in numbers: photos, stars, species (confirmed or suggested), scenes still to check."""
    await use(expedition)
    v = await api("GET", f"/api/identify/{day}")
    out = dict(day=day, photos=v["photos"], ebird_checklists=v["checklists"],
               species_on_checklists=v["checklist_species"], identified=v["ran"])
    if not v["ran"]:
        lib = await api("GET", f"/api/library/{day}")
        stars: dict[str, int] = {}
        for p in lib["photos"]:
            k = "none" if p["stars"] is None else str(p["stars"])
            stars[k] = stars.get(k, 0) + 1
        out.update(stars=stars, next="Not identified yet: identify_day finds the birds and suggests species.")
        return out
    out.update(photos_with_bird=v["with_bird"], stars=v["stars"], scenes=v["counts"],
               species=[dict(name=s["name"], photos_with_bird=s["photos"], scenes=s["scenes"], confirmed=s["confirmed"],
                             on_checklist=s["on_list"], best_photo=s["best"]) for s in v["species"]])
    return out


@mcp.tool(title="List a day's photos", annotations=LOOK)
async def list_photos(day: str, min_stars: int | None = None, species: str | None = None,
                      include_discarded: bool = True, expedition: str | None = None, limit: int = 300) -> dict:
    """A day's photos: key, time, place, stars (and who gave them), species confirmed or suggested.
    Filters: min_stars, species (part of the name, any case). Discarded photos carry discarded: true."""
    await use(expedition)
    lib = await api("GET", f"/api/library/{day}")
    rows = []
    for p in lib["photos"]:
        if min_stars is not None and (p["stars"] or 0) < min_stars:
            continue
        if species and species.lower() not in f"{p['species']} {p['suggested']}".lower():
            continue
        if p["rejected"] and not include_discarded:
            continue
        rows.append({k: p[k] for k in ("key", "time", "place", "stars", "origin", "species", "suggested")
                     if p[k] not in ("", None)} | ({"discarded": True} if p["rejected"] else {}))
    return {"day": day, "count": len(rows), "photos": rows[:limit], "truncated": len(rows) > limit}


@mcp.tool(title="List a day's scenes", annotations=LOOK)
async def day_scenes(day: str, status: str | None = None, expedition: str | None = None) -> dict:
    """A day's scenes (bursts of the same bird) with the model's top suggestions.
    status filter: pending, suggested, confirmed, no_bird, discarded."""
    await use(expedition)
    v = await api("GET", f"/api/identify/{day}")
    if not v["ran"]:
        return {"day": day, "identified": False, "next": "Call identify_day first."}
    scenes = []
    for s in v["scenes"]:
        if status and s["status"] != status:
            continue
        scenes.append(dict(scene=s["scene"], time=s["time"], place=s["place"], status=s["status"],
                           species=s["current"], group=s["group_label"] or None, photos=s["keys"],
                           with_bird=len(s["birds"]), best=s["best"], stars=s["stars"],
                           top=[dict(name=t["name"], sci=t["sci"], p=round(t["p"], 2), on_checklist=t["on_list"])
                                for t in s["top"][:3]],
                           named_apart=s["names"] or None, discarded=s["rejected"] or None))
    return {"day": day, "counts": v["counts"], "scenes": scenes}


@mcp.tool(title="Photo preview", annotations=LOOK)
async def photo_preview(day: str, key: str, size: str = "small", expedition: str | None = None) -> Image:
    """A small JPEG of one photo (from the preview inside the RAW), to look at it.
    size: small (400 px) or large (1024 px). No metadata is sent."""
    await use(expedition)
    data = await api("GET", f"/api/thumb/{day}/{key}", params={"size": "l" if size == "large" else "s"}, raw=True)
    from PIL import Image as PILImage
    img = PILImage.open(io.BytesIO(data)).convert("RGB")
    side = 1024 if size == "large" else 400
    img.thumbnail((side, side))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)           # re-saved: no EXIF, no GPS
    return Image(data=buf.getvalue(), format="jpeg")


@mcp.tool(title="eBird checklists vs photos", annotations=LOOK)
async def checklists_view(day: str, expedition: str | None = None) -> dict:
    """The day's eBird checklists compared with the photos: species photographed but missing from a
    checklist, and outings with photos but no checklist (for build_checklist_file)."""
    await use(expedition)
    v = await api("GET", f"/api/checklists/{day}")
    if not v.get("ran"):
        return {"day": day, "identified": False, "next": "Call identify_day first."}
    sp = lambda ss: [dict(name=s["name"], count=s["count"], photos=s["photos"], confirmed=s["confirmed"]) for s in ss]
    return dict(day=day, region=v.get("region"),
                checklists=[dict(time=c["time"], place=c["place"], species=c["species_count"], photos=c["photos"],
                                 pending=c["pending"], missing_from_checklist=sp(c["missing"])) for c in v["checklists"]],
                outings_without_checklist=[dict(id=o["id"], start=o["start"], end=o["end"], place=o["location"],
                                                photos=o["photos"], pending=o["pending"], species=sp(o["species"]),
                                                file_made=o["built"] or None) for o in v["outings"]])


@mcp.tool(title="Long task progress", annotations=READ)
async def job_status() -> dict:
    """Progress of the long task running in Studio (reading the card, moving, identify, export, book)."""
    j = await api("GET", "/api/job")
    return {k: j[k] for k in ("kind", "stage", "running", "done", "total", "error", "result") if j.get(k) not in ("", None)} \
        | {"running": j["running"]}


# ---------- tools that change files (plan first, then the user's OK) ----------

@mcp.tool(title="Organise the card into folders", annotations=WRITE)
async def organise_card(plan_code: str | None = None, refresh: bool = False, expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: moves the card's photos into the expedition's day and place folders.
    First call: reads the card and makes the folder plan (moves nothing). Then show the plan and ask;
    with the plan_code the files are moved, and an undo log is kept (undo_organise puts them back)."""
    await use(expedition)
    plan = await api("GET", "/api/plan")
    if refresh or not plan.get("exists"):
        await busy()
        return started(await api("POST", "/api/simulate"),
                       "Reading the card and making the folder plan. Nothing is moved. "
                       "When job_status ends, call organise_card again to see the plan.")
    shown = dict(destination=plan["destination"], files_to_move=plan["moves"], already_moved=plan["moves"] - plan["waiting"],
                 to_review_by_hand=plan["to_review"], xmp_without_photo=plan["xmp_apart"],
                 folders=[dict(day=f["day"], folder=f["folder"], photos=f["photos"], videos=f["videos"],
                               xmp=f["sidecars"], places=f["places"]) for f in plan["folders"]],
                 not_moved=[dict(reason=r["text"], files=r["n"]) for r in plan["review"]])
    ask = plan_or_go("organise_card", {}, shown, plan_code)
    if ask:
        return ask
    await busy()
    return started(await api("POST", "/api/run"), f"Moving {plan['waiting']} files; the undo log is written as it goes.")


@mcp.tool(title="Undo an organise", annotations=WRITE)
async def undo_organise(log: str | None = None, plan_code: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: puts back the files one organise moved (default: the latest one that still has
    files moved). Plan first, then the user's OK."""
    logs = await api("GET", "/api/logs")
    pick = next((l for l in logs if l["name"] == log), None) if log else next((l for l in logs if l["still_moved"]), None)
    if not pick:
        raise StudioError("No organise log to undo." if not log else f"Log {log!r} not found.")
    shown = dict(log=pick["name"], when=pick["when"], files_in_log=pick["files"], files_to_put_back=pick["still_moved"])
    ask = plan_or_go("undo_organise", {"log": pick["name"]}, shown, plan_code)
    if ask:
        return ask
    await busy()
    return started(await api("POST", "/api/undo", {"log": pick["name"]}), f"Putting back {pick['still_moved']} files.")


@mcp.tool(title="Identify a day's birds", annotations=WRITE)
async def identify_day(day: str, plan_code: str | None = None, expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes Studio's work files only (_studio/<day>/): finds the birds, groups scenes, suggests the
    species and gives the automatic stars. The photos and .xmp files are not touched; the species and
    stars the user chose stay. Takes a few minutes; the first time it downloads the models."""
    await use(expedition)
    v = await api("GET", f"/api/identify/{day}")
    shown = dict(day=day, photos=v["photos"], ebird_checklists=v["checklists"], already_identified=v["ran"],
                 note="Redoes the automatic suggestions and stars; the user's own choices are kept." if v["ran"] else "")
    ask = plan_or_go("identify_day", {"day": day}, shown, plan_code)
    if ask:
        return ask
    await busy()
    return started(await api("POST", f"/api/identify/{day}"), f"Identifying {v['photos']} photos of {day}.")


async def _photos(day: str, keys: list[str]) -> dict:
    lib = await api("GET", f"/api/library/{day}")
    by = {p["key"]: p for p in lib["photos"]}
    missing = [k for k in keys if k not in by]
    if missing:
        raise StudioError(f"Photo(s) not found on {day}: {', '.join(missing[:10])}")
    return by


@mcp.tool(title="Set stars", annotations=WRITE)
async def set_rating(day: str, keys: list[str], stars: int | None, plan_code: str | None = None,
                     expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes Studio's work files only (_studio/<day>/review.json): gives 0 to 5 stars to some photos
    (stars=null gives back the automatic ones). write_xmp copies stars to the .xmp later."""
    await use(expedition)
    if stars is not None and not 0 <= stars <= 5:
        raise StudioError("stars must be 0 to 5, or null.")
    by = await _photos(day, keys)
    shown = dict(day=day, new_stars=stars if stars is not None else "automatic",
                 photos=[dict(key=k, now=by[k]["stars"], by=by[k]["origin"] or None) for k in keys])
    ask = plan_or_go("set_rating", {"day": day, "keys": keys, "stars": stars}, shown, plan_code)
    if ask:
        return ask
    for k in keys:
        await api("POST", f"/api/library/{day}/{k}", {"stars": stars})
    return {"done": True, "stars": stars, "photos": keys}


@mcp.tool(title="Discard or bring back photos", annotations=WRITE)
async def discard_photos(day: str, keys: list[str], discard: bool = True, plan_code: str | None = None,
                         expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes Studio's work files only: marks photos as discarded (discard=false brings them back).
    Nothing is deleted; a discarded photo gives its 4★/5★ to the next best one of the scene."""
    await use(expedition)
    by = await _photos(day, keys)
    shown = dict(day=day, discard=discard, photos=[dict(key=k, stars=by[k]["stars"], species=by[k]["species"] or None,
                                                        discarded_now=by[k]["rejected"]) for k in keys])
    ask = plan_or_go("discard_photos", {"day": day, "keys": keys, "discard": discard}, shown, plan_code)
    if ask:
        return ask
    for k in keys:
        await api("POST", f"/api/library/{day}/{k}", {"rejected": discard})
    return {"done": True, "discarded": discard, "photos": keys}


async def _known_name(name: str) -> tuple[str, list[str]]:
    """The name as Studio lists it (any language or the scientific name), or '' and close names."""
    from .species import fold          # the same matching as Studio's species field
    names = (await api("GET", "/api/species")).get("names", [])
    low = fold(name)
    for n in names:
        if low in (fold(n["name"]), fold(n["sci"]), fold(n.get("en") or "")):
            return n["name"], []
    by_sci = {n["sci"]: n["name"] for n in names}
    for lang in ("pt", "en"):          # a name typed in the other language, when its list is on this computer
        for n in (await api("GET", "/api/species", params={"lang": lang})).get("names", []):
            if low == fold(n["name"]) and n["sci"] in by_sci:
                return by_sci[n["sci"]], []
    return "", difflib.get_close_matches(name, [n["name"] for n in names], n=5, cutoff=0.6)


@mcp.tool(title="Set species", annotations=WRITE)
async def set_species(day: str, scene: str | None = None, species: str | None = None, keys: list[str] | None = None,
                      group: str | None = None, accept_suggestions: bool = False, plan_code: str | None = None,
                      expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes Studio's work files only (_studio/<day>/species.json): confirms or changes the species
    of one scene (see day_scenes), or of some of its photos (keys), or accepts every suggestion of the
    day (accept_suggestions=true). species: common name in any language or scientific name; empty
    clears it. group: for things that are not birds (reptile, butterfly, mammal, landscape, …).
    The 5★ are recounted for the best photo of each species."""
    st = await use(expedition)
    v = await api("GET", f"/api/identify/{day}")
    if not v["ran"]:
        raise StudioError("Identify the day first (identify_day).")
    if accept_suggestions:
        todo = [s for s in v["scenes"] if s["status"] == "suggested"]
        shown = dict(day=day, accept_suggestions=[dict(scene=s["scene"], time=s["time"], species=s["current"],
                                                        photos=len(s["birds"] or s["keys"])) for s in todo])
        args: dict = {"day": day, "accept_suggestions": True}
        body: dict = {"accept_suggestions": True}
    else:
        s = next((x for x in v["scenes"] if x["scene"] == str(scene)), None)
        if not s:
            raise StudioError(f"Scene {scene!r} not found on {day} (see day_scenes).")
        if keys and any(k not in s["keys"] for k in keys):
            raise StudioError("Some keys are not photos of that scene.")
        name, close = (await _known_name(species)) if species and not group else (species or "", [])
        shown = dict(day=day, scene=s["scene"], time=s["time"], now=s["current"] or None, status_now=s["status"],
                     new_species=name or species or None, group=group,
                     photos=keys or s["birds"] or s["keys"])
        if species and not group and not name:
            shown["warning"] = ("Studio does not know this name as a bird of the country; it will be saved as "
                                "typed, in the group 'other'.") + (f" Close names: {', '.join(close)}." if close else "")
        args = {"day": day, "scene": s["scene"], "species": name or species, "keys": keys, "group": group}
        body = {"scene": s["scene"], "species": name or species or ""}
        if keys:
            body["keys"] = keys
        if group:
            body["group"] = group
    ask = plan_or_go("set_species", args, shown, plan_code)
    if ask:
        return ask
    r = await api("POST", f"/api/identify/{day}/confirm", body)
    return {"done": True, "scenes_changed": r.get("changed"), "language": st.get("language")}


@mcp.tool(title="Write stars and species to .xmp", annotations=WRITE)
async def write_xmp(day: str, plan_code: str | None = None, expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: writes stars and species of the day's RAW photos into their .xmp files, for
    Lightroom and other programs. A .xmp the user made is never changed."""
    await use(expedition)
    lib = await api("GET", f"/api/library/{day}")
    rated = [p for p in lib["photos"] if p["stars"] is not None or p["rejected"]]
    shown = dict(day=day, photos_with_stars=len(rated), photos_without_stars=len(lib["photos"]) - len(rated),
                 rule="Only .xmp files Studio made are written; the user's own .xmp files are left as they are.")
    ask = plan_or_go("write_xmp", {"day": day}, shown, plan_code)
    if ask:
        return ask
    await busy()
    return started(await api("POST", f"/api/identify/{day}/xmp"), f"Writing the .xmp of {day}.")


@mcp.tool(title="Develop and export JPEGs", annotations=WRITE)
async def develop_and_export(day: str, keys: list[str] | None = None, wikiaves: bool = True, ebird: bool = False,
                             custom: bool = False, min_stars: int = 5, plan_code: str | None = None,
                             expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: develops the day's 5★ photos (or the keys given) and exports JPEGs into the
    expedition's Edited folder, sized for WikiAves, eBird or the user's own size. RAW files are not
    changed; a JPEG exported before is moved to _to_delete, not deleted."""
    await use(expedition)
    v = await api("GET", f"/api/develop/{day}", params={"min_stars": min_stars})
    if not v["engine"]:
        raise StudioError("LightCraft (the RAW developer) was not found. The user gives its location in Develop.")
    photos = {p["key"]: p for p in v["photos"]}
    chosen = keys or list(photos)
    if not chosen:
        raise StudioError(f"No photo with {min_stars}★ or more on {day}.")
    targets = {k: True for k, on in (("wikiaves", wikiaves), ("ebird", ebird), ("custom", custom)) if on}
    if not targets:
        raise StudioError("Choose at least one target: wikiaves, ebird or custom.")
    shown = dict(day=day, targets=list(targets), photos=[dict(key=k, file=photos.get(k, {}).get("file_name", k),
                                                                exported_before=photos.get(k, {}).get("exported", {}).get("when"))
                                                         for k in chosen])
    ask = plan_or_go("develop_and_export", {"day": day, "keys": chosen, "targets": targets}, shown, plan_code)
    if ask:
        return ask
    await busy()
    return started(await api("POST", f"/api/develop/{day}/export", {"keys": chosen, "targets": targets}),
                   f"Exporting {len(chosen)} photos of {day}.")


@mcp.tool(title="Build eBird import file", annotations=WRITE)
async def build_checklist_file(day: str, outings: list[str] | None = None, plan_code: str | None = None,
                               expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: writes the eBird import file (CSV) for outings with photos but no checklist
    (ids from checklists_view; default: every such outing with a named species not made before).
    The user then uploads it at eBird themselves."""
    await use(expedition)
    v = await api("GET", f"/api/checklists/{day}")
    if not v.get("ran"):
        raise StudioError("Identify the day first (identify_day).")
    ids = outings or [o["id"] for o in v["outings"] if o["species"] and not o["built"]]
    chosen = [o for o in v["outings"] if o["id"] in ids]
    if not chosen:
        raise StudioError("No outing to put in the file.")
    shown = dict(day=day, region=v.get("region"),
                 outings=[dict(id=o["id"], start=o["start"], end=o["end"], place=o["location"],
                               species=[s["name"] for s in o["species"]], unconfirmed=sum(1 for s in o["species"] if not s["confirmed"]))
                          for o in chosen])
    ask = plan_or_go("build_checklist_file", {"day": day, "outings": ids}, shown, plan_code)
    if ask:
        return ask
    r = await api("POST", f"/api/checklists/{day}/build", {"outings": ids})
    return {"done": True, "file": r.get("name"), "checklists": r.get("checklists"), "rows": r.get("rows"),
            "next": "The user imports this file at eBird (Submit > Import data)."}


@mcp.tool(title="Make the expedition book", annotations=WRITE)
async def make_book(per_page: int = 2, size: str = "a4", order: str = "day", cover: str | None = None,
                    cover_text: str = "", plan_code: str | None = None, expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: draws the
    expedition book, a printable PDF of the photos marked to develop (or the 5★ ones) that were
    already exported, into the expedition's Book folder (an older PDF goes to _to_delete).
    per_page: 1, 2 or 4 photos a page. size: "a4" or "square" (21 x 21 cm). order: "day" (a chapter
    a day) or "species" (A to Z). cover: a photo key. cover_text: a short line under the title."""
    st = await use(expedition)
    b = await api("GET", "/api/book")
    per_page = per_page if per_page in (1, 2, 4) else 2
    size = "square" if size == "square" else "a4"
    order = "species" if order == "species" else "day"
    cover = cover or b.get("best") or ""
    cover_text = (cover_text or "")[:200]
    by = b.get("pages_by", {}).get(size, {}).get(order, {})
    shown = dict(expedition=st["current"], photos=b["photos"], species=b["species"], other_animals=b["others"],
                 pages=by.get(str(per_page), by.get(per_page)), per_page=per_page, size=size, order=order,
                 cover=cover, cover_text=cover_text, days_left_out=b["missing"], replaces_old_pdf=bool(b["file"]))
    if not b["photos"]:
        raise StudioError("No exported photo for the book yet: export some first (develop_and_export).")
    args = {"per_page": per_page, "size": size, "order": order, "cover": cover, "cover_text": cover_text}
    ask = plan_or_go("make_book", args, shown, plan_code)
    if ask:
        return ask
    await busy()
    return started(await api("POST", "/api/book", args), "Drawing the book.")


# ---------- posts for Instagram and Facebook (the user posts them) ----------

def _post_brief(p: dict) -> dict:
    return dict(id=p["id"], when=p.get("when") or None, status=p["status"], format=p["format"],
                campaign=p.get("campaign") or None, note=p.get("note") or None,
                photos=[f"{s['day']}/{s['key']}" if s.get("key") else (s.get("video") or s.get("file")) for s in p["slides"]],
                caption=p.get("caption", ""), saved_folder=p.get("saved") or None, problems=p.get("problems", []))


@mcp.tool(title="List social posts", annotations=LOOK)
async def list_posts(expedition: str | None = None) -> dict:
    """The expedition's posts for Instagram and Facebook (the agenda: dated first, by date) and the
    developed photos that can go in a new post (photos are "day/key"). Studio never posts: the user
    posts the saved images, by hand or with a scheduler."""
    await use(expedition)
    v = await api("GET", "/api/posts")
    return dict(posts=[_post_brief(p) for p in v["posts"]], campaigns=v.get("campaigns", []),
                photos_available=[dict(photo=f"{p['day']}/{p['key']}", name=p["name"], time=p["time"], place=p["place"])
                                  for p in v["photos"] if p["ok"]],
                left_out=[dict(photo=f"{p['day']}/{p['key']}", why=p["why"]) for p in v["photos"] if not p["ok"]],
                max_photos=v["max_slides"], caption_max=v["caption_max"], folder=v["folder"])


@mcp.tool(title="Post preview", annotations=LOOK)
async def post_preview(post_id: str, photo: int = 1, expedition: str | None = None) -> Image:
    """One image of a post as it will be saved (photo: 1 for the first), small, to look at it."""
    await use(expedition)
    data = await api("GET", f"/api/posts/{post_id}/slide/{max(0, photo - 1)}", params={"w": 540}, raw=True)
    return Image(data=data, format="jpeg")


def _photo_pairs(photos: list) -> list:
    out = []
    for x in photos or []:
        day, _, key = str(x).partition("/")
        if not key:
            raise StudioError(f"{x}: give each photo as day/key, as list_posts shows them.")
        out.append([day, key])
    return out


@mcp.tool(title="Make a social post", annotations=WRITE)
async def make_post(photos: list[str], caption: str | None = None, when: str | None = None,
                    plan_code: str | None = None, expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: adds a post
    (one photo, or a carousel of up to 10) to the expedition's posts, in Studio's Posts tab.
    photos: "day/key" from list_posts, in order. caption: the post's text (left out: Studio writes
    species, place, month and hashtags). when: date and time to post, "2026-12-10T19:00". Texts and
    icons on the photos are added by the user in the Posts tab."""
    st = await use(expedition)
    pairs = _photo_pairs(photos)
    v = await api("GET", "/api/posts")
    ok = {(p["day"], p["key"]): p for p in v["photos"]}
    for d, k in pairs:
        p = ok.get((d, k))
        if not p:
            raise StudioError(f"{d}/{k} is not among the developed photos (see list_posts).")
        if not p["ok"]:
            raise StudioError(f"{d}/{k}: {p['why']}")
    if not pairs or len(pairs) > v["max_slides"]:
        raise StudioError(f"A post takes 1 to {v['max_slides']} photos.")
    args = {"photos": [f"{d}/{k}" for d, k in pairs], "caption": caption, "when": when}
    shown = dict(expedition=st["current"], photos=[f"{d}/{k} ({ok[(d, k)]['name']})" for d, k in pairs],
                 caption=caption or "(written by Studio: species, place, month and hashtags)", when=when or "no date")
    ask = plan_or_go("make_post", args, shown, plan_code)
    if ask:
        return ask
    post = await api("POST", "/api/posts", {"photos": pairs})
    change = {k: v for k, v in (("caption", caption), ("when", when)) if v}
    if change:
        post = await api("POST", f"/api/posts/{post['id']}", change)
    return dict(done=True, post=_post_brief(post),
                next="The user can add texts and icons in the Posts tab; save_post_images writes the images.")


@mcp.tool(title="Save a post's images", annotations=WRITE)
async def save_post_images(post_id: str, plan_code: str | None = None, expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: writes the
    post's images (JPEG, Instagram size) and its caption to a folder of its own in the expedition's
    Posts folder (a folder saved before goes to _to_delete). Studio never posts them: the user does,
    from the phone or with a scheduler that can read that folder."""
    st = await use(expedition)
    v = await api("GET", "/api/posts")
    post = next((p for p in v["posts"] if p["id"] == post_id), None)
    if not post:
        raise StudioError("No post with this id (see list_posts).")
    if post["problems"]:
        raise StudioError("This post cannot be saved yet: " + " ".join(post["problems"]))
    shown = dict(expedition=st["current"], post=post_id, images=len(post["slides"]), size=post["size"],
                 folder=v["folder"], replaces_folder=post.get("saved") or None)
    ask = plan_or_go("save_post_images", {"post_id": post_id}, shown, plan_code)
    if ask:
        return ask
    r = await api("POST", f"/api/posts/{post_id}/save", {})
    return dict(done=True, folder=r["folder"], files=r["files"], caption=r["post"].get("caption", ""))


@mcp.tool(title="Send a post to your cloud", annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
async def send_post_to_cloud(post_id: str, mode: str = "remind", plan_code: str | None = None,
                             expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Sends one post (its images and
    caption, date and time) to the user's own cloud (set up in the Posts tab). mode "remind": the cloud
    reminds the user on Telegram at the time. mode "auto": it posts on Instagram and Facebook by itself
    at the time, but only after the user approves it on the phone page of their cloud."""
    if mode not in ("remind", "auto"):
        raise StudioError('mode is "remind" or "auto".')
    st = await use(expedition)
    c = await api("GET", "/api/cloud")
    if not c.get("connected"):
        raise StudioError("Studio is not connected to a cloud. The user connects it in the Posts tab (Cloud).")
    v = await api("GET", "/api/posts")
    post = next((p for p in v["posts"] if p["id"] == post_id), None)
    if not post:
        raise StudioError("No post with this id (see list_posts).")
    if post["problems"]:
        raise StudioError("This post cannot be sent yet: " + " ".join(post["problems"]))
    if mode == "auto" and not c.get("meta"):
        raise StudioError("The cloud has no Instagram/Facebook access yet: use mode remind.")
    shown = dict(expedition=st["current"], post=post_id, when=post.get("when") or "no date", images=len(post["slides"]),
                 cloud=c.get("url"), mode=mode, already_sent=bool(post.get("cloud")),
                 caption=(post.get("caption") or "")[:300])
    ask = plan_or_go("send_post_to_cloud", {"post_id": post_id, "mode": mode}, shown, plan_code)
    if ask:
        return ask
    r = await api("POST", f"/api/posts/{post_id}/cloud", {"mode": mode})
    return dict(done=True, cloud=r.get("cloud"),
                next="Approve it on the phone page of the cloud so it posts by itself." if mode == "auto" else
                     "The cloud reminds the user on Telegram at the time.")


@mcp.tool(title="Make a post campaign", annotations=WRITE)
async def make_campaign(name: str, posts: list[dict], approve: bool = False, plan_code: str | None = None,
                        expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: makes a
    campaign (a group of posts the user reviews together in the Posts tab, with an agenda) and its
    posts, from ready images or videos on the computer. posts: [{"files": ["/abs/path.jpg", ...] (up
    to 10 images for a carousel, or one .mp4/.mov video), "caption": "...", "when": "2026-12-10T18:30"
    (computer's time, or with a zone such as Z), "note": "short label shown in the agenda"}], in order.
    The files are copied into the expedition. approve: true marks each dated post as approved (it may
    go out at its time); leave it false to let the user approve them in the Posts tab."""
    st = await use(expedition)
    if not str(name or "").strip():
        raise StudioError("Give the campaign a name.")
    if not isinstance(posts, list) or not posts:
        raise StudioError("posts is a list of {files, caption, when, note}.")
    for k, p in enumerate(posts, 1):
        files = p.get("files") if isinstance(p, dict) else None
        if not isinstance(files, list) or not files:
            raise StudioError(f"Post {k}: files is a list of paths on this computer.")
        for f in files:
            if not os.path.isfile(os.path.expanduser(str(f))):
                raise StudioError(f"Post {k}: {f} was not found.")
    shown = dict(expedition=st["current"], campaign=name, posts=len(posts), approve=approve,
                 first=[dict(when=p.get("when") or "no date", note=p.get("note") or "", files=len(p["files"]))
                        for p in posts[:5]],
                 last_date=max((str(p.get("when") or "") for p in posts), default="") or "no date")
    ask = plan_or_go("make_campaign", {"name": name, "posts": posts, "approve": approve}, shown, plan_code)
    if ask:
        return ask
    c = await api("POST", "/api/posts/campaigns", {"name": name})
    made, failed = [], []
    for k, p in enumerate(posts, 1):
        try:
            r = await api("POST", "/api/posts/files", {"files": p["files"], "caption": p.get("caption") or "",
                                                         "when": p.get("when") or "", "note": p.get("note") or "",
                                                         "campaign": c["id"], "status": "ready"})
            made.append(r["id"])
        except StudioError as e:
            failed.append(dict(post=k, note=p.get("note") or "", error=str(e)))
    out = dict(done=True, campaign=c, posts_made=len(made), failed=failed)
    if approve:
        out["approval"] = await api("POST", f"/api/posts/campaigns/{c['id']}/approve", {})
    out["next"] = "The user reviews the campaign in the Posts tab: preview, change photos, text, date and time, approve."
    return out


@mcp.tool(title="Change a post", annotations=WRITE)
async def change_post(post_id: str, caption: str | None = None, when: str | None = None, note: str | None = None,
                      status: str | None = None, plan_code: str | None = None, expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: one post's
    caption, date and time ("2026-12-10T18:30", "" for no date), agenda note, or status ("draft",
    "ready", "approved": may go out at its time; approving needs a date and nothing to fix)."""
    st = await use(expedition)
    v = await api("GET", "/api/posts")
    post = next((p for p in v["posts"] if p["id"] == post_id), None)
    if not post:
        raise StudioError("No post with this id (see list_posts).")
    change = {k: x for k, x in (("caption", caption), ("when", when), ("note", note), ("status", status)) if x is not None}
    if not change:
        raise StudioError("Nothing to change.")
    shown = dict(expedition=st["current"], post=post_id, note=post.get("note") or "",
                 before={k: post.get(k) for k in change}, after=change)
    ask = plan_or_go("change_post", {"post_id": post_id, **change}, shown, plan_code)
    if ask:
        return ask
    return dict(done=True, post=_post_brief(await api("POST", f"/api/posts/{post_id}", change)))


@mcp.tool(title="Approve a campaign", annotations=WRITE)
async def approve_campaign(campaign_id: str, plan_code: str | None = None, expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Changes files: approves every
    post of a campaign that has a date and nothing to fix (they may go out at their time) and lists
    the ones left out, with the reason."""
    st = await use(expedition)
    v = await api("GET", "/api/posts")
    c = next((x for x in v.get("campaigns", []) if x["id"] == campaign_id), None)
    if not c:
        raise StudioError("No campaign with this id (see list_posts).")
    todo = [p for p in v["posts"] if p.get("campaign") == campaign_id and p["status"] not in ("approved", "posted")]
    shown = dict(expedition=st["current"], campaign=c["name"], to_approve=len(todo))
    ask = plan_or_go("approve_campaign", {"campaign_id": campaign_id}, shown, plan_code)
    if ask:
        return ask
    return dict(done=True, **await api("POST", f"/api/posts/campaigns/{campaign_id}/approve", {}))


@mcp.tool(title="Send a campaign to your cloud", annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
async def send_campaign_to_cloud(campaign_id: str = "", plan_code: str | None = None, expedition: str | None = None) -> dict:
    """Two calls: the plan first, then the change after the user's OK. Brings the user's own cloud in
    line with Studio for one campaign ("" for every post): approved posts go to the cloud and post
    by themselves on Instagram and Facebook at their time (changed ones go again); posts no longer
    approved are held there; removed ones are removed there. Videos go as Reels."""
    st = await use(expedition)
    c = await api("GET", "/api/cloud")
    if not c.get("connected"):
        raise StudioError("Studio is not connected to a cloud. The user connects it in the Posts tab (Cloud).")
    v = await api("GET", "/api/posts")
    mine = [p for p in v["posts"] if not campaign_id or p.get("campaign") == campaign_id]
    todo = [p for p in mine if p.get("cloud_stale")]
    shown = dict(expedition=st["current"], cloud=c.get("url"), instagram_facebook_ready=bool(c.get("meta")),
                 campaign=next((x["name"] for x in v.get("campaigns", []) if x["id"] == campaign_id), "all posts"),
                 to_send_or_hold=[dict(when=p.get("when"), note=p.get("note") or "", status=p["status"]) for p in todo])
    ask = plan_or_go("send_campaign_to_cloud", {"campaign_id": campaign_id}, shown, plan_code)
    if ask:
        return ask
    return dict(done=True, **await api("POST", "/api/cloud/sync", {"campaign": campaign_id}))


def main(port: int | None = None) -> int:
    global PORT
    if port:
        PORT = port
    mcp.run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
