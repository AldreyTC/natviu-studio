"""The user's own cloud for posts (phase 8, stage 2; the cloud itself is in cloud/, on Cloudflare).

Studio stays on the computer. "Send to the cloud" uploads one finished post (its images, rendered
here, and its caption, date and time) to the user's cloud, which reminds them on Telegram at the
time, or posts on Instagram and Facebook by itself once they approve it on the phone.

The cloud's address and key are kept in <data>/cloud.json, readable only by the user (they are
typed in Studio's screen, never in a chat). pull() brings back what was posted, so the Posts tab
shows it as posted.
"""
from __future__ import annotations
import http.client
import io
import json
import os
import urllib.error
import urllib.request
import uuid
from datetime import datetime

from .i18n import _
from .paths import DATA

FILE = lambda: DATA / "cloud.json"
AGENT = "NatviuStudio (+https://natviu.org/studio)"


def settings() -> dict:
    try:
        return json.loads(FILE().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _call(method: str, path: str, body: bytes | None = None, ctype: str = "application/json", s: dict | None = None,
          timeout: int = 120):
    s = s or settings()
    if not s.get("url") or not s.get("key"):
        raise ValueError(_("Connect Studio to your cloud first."))
    req = urllib.request.Request(s["url"].rstrip("/") + path, data=body, method=method,
                                 headers={"Authorization": f"Bearer {s['key']}", "User-Agent": AGENT})
    if body is not None:
        req.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ValueError(_("The cloud did not accept this key.")) from e
        try:
            msg = json.loads(e.read()).get("error", "")
        except ValueError:
            msg = ""
        raise ValueError(_("The cloud answered: {error}", error=msg or e.code)) from e
    except urllib.error.URLError as e:
        raise ValueError(_("Could not reach the cloud: {error}", error=e.reason)) from e
    except (OSError, http.client.HTTPException, ValueError) as e:   # timeout, a bad address, a reply that is not JSON
        raise ValueError(_("Could not reach the cloud: {error}", error=str(e) or type(e).__name__)) from e


def connect(url: str, key: str) -> dict:
    url, key = url.strip().rstrip("/"), key.strip()
    if not url.startswith("https://") and not url.startswith("http://127.0.0.1") and not url.startswith("http://localhost"):
        raise ValueError(_("The cloud address starts with https://"))
    st = _call("GET", "/api/status", s=dict(url=url, key=key), timeout=20)
    FILE().parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(FILE(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # only the user can read the key
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(json.dumps(dict(url=url, key=key)))
    try:
        os.chmod(FILE(), 0o600)
    except OSError:
        pass
    return status(st)


def disconnect() -> None:
    """Forgets the address and key (the file goes to _to_delete inside the data folder)."""
    f = FILE()
    if f.exists():
        trash = DATA / "_to_delete"
        trash.mkdir(parents=True, exist_ok=True)
        f.replace(trash / f"cloud_{datetime.now():%Y%m%d-%H%M%S}.json")


def status(st: dict | None = None) -> dict:
    s = settings()
    if not s.get("url"):
        return dict(connected=False)
    if st is None:
        try:
            st = _call("GET", "/api/status", timeout=8)
        except ValueError as e:
            return dict(connected=True, url=s["url"], error=str(e))
    return dict(connected=True, url=s["url"], **{k: st.get(k) for k in ("telegram", "meta", "instagram", "facebook", "connector")})


def _multipart(meta: dict, images: list, video: bytes | None = None) -> tuple[bytes, str]:
    k = uuid.uuid4().hex
    out = (f'--{k}\r\nContent-Disposition: form-data; name="meta"\r\n'
           f'Content-Type: application/json\r\n\r\n').encode() + json.dumps(meta, ensure_ascii=False).encode() + b"\r\n"
    for i, data in enumerate(images, 1):
        out += (f'--{k}\r\nContent-Disposition: form-data; name="image{i}"; filename="{i:02d}.jpg"\r\n'
                f'Content-Type: image/jpeg\r\n\r\n').encode() + data + b"\r\n"
    if video is not None:
        out += (f'--{k}\r\nContent-Disposition: form-data; name="video"; filename="video.mp4"\r\n'
                f'Content-Type: video/mp4\r\n\r\n').encode() + video + b"\r\n"
    return out + f"--{k}--\r\n".encode(), f"multipart/form-data; boundary={k}"


def content_hash(sheet: dict, post: dict, pm: dict | None = None) -> str:
    """What the cloud has of a post (caption, time, images and their files): when it changes in
    Studio, the post is sent again."""
    import hashlib
    from . import posts as P
    files = []
    for sl in post["slides"]:
        if P.kind_of(sl) == "photo":
            pm = pm if pm is not None else P._photo_map(sheet)
            f = (pm.get((sl.get("day"), sl.get("key"))) or {}).get("file")
        else:
            f = P.media_path(sheet, sl)
        try:
            st = os.stat(f) if f else None
            files.append([str(f), st.st_size, int(st.st_mtime)] if st else None)
        except OSError:
            files.append(None)
    key = [post.get("caption") or "", (post.get("when") or "")[:16], post.get("format"), post["slides"], files]
    return hashlib.sha256(json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _title(sheet: dict, post: dict) -> str:
    from .posts import _photo_map
    pm = _photo_map(sheet)
    names = []
    for s in post["slides"]:
        n = (pm.get((s.get("day"), s.get("key"))) or {}).get("name") or ""
        if n and n not in names:
            names.append(n)
    return (" · ".join(names) or post.get("note") or "")[:120]


def send(sheet: dict, pid: str, mode: str = "remind") -> dict:
    """Renders the post's images (or takes its video) and sends them, with the caption and time, to
    the user's cloud. Sending again replaces the images and text (unless it was already posted
    there). A post approved in Studio and sent with mode "auto" posts by itself at its time."""
    from . import posts as P
    if mode not in ("remind", "auto"):
        raise ValueError(mode)
    with P._LOCK:
        data = P.load(sheet)
        post = P._find(data, pid)
        bad = P.problems(sheet, post)
        if bad:
            raise ValueError(" ".join(bad))
        q = int(P.rules().get("jpeg_quality", 92))
        images, video = [], None
        if P.kind_of(post["slides"][0]) == "video":
            video = P.media_path(sheet, post["slides"][0]).read_bytes()
        else:
            for i in range(len(post["slides"])):
                b = io.BytesIO()
                P.render(sheet, post, i).save(b, "JPEG", quality=q, optimize=True, progressive=True)
                images.append(b.getvalue())
        approved = post["status"] == "approved"
        digest = content_hash(sheet, post)
        when = None
        if post.get("when"):
            when = datetime.fromisoformat(post["when"][:16]).astimezone().isoformat()   # the computer's time zone
        meta = dict(id=(post.get("cloud") or {}).get("id", ""), studio_id=post["id"], title=_title(sheet, post),
                    caption=post.get("caption") or "", when=when, mode=mode, approved=approved)
    body, ctype = _multipart(meta, images, video)
    r = _call("POST", "/api/posts", body, ctype, timeout=600)   # outside the lock: the Posts tab keeps working meanwhile
    with P._LOCK:
        data = P.load(sheet)
        post = P._find(data, pid)
        post["cloud"] = dict(id=r["id"], sent_at=datetime.now().isoformat(timespec="seconds"), mode=mode,
                             status=r.get("status"), hash=digest, approved=approved)
        if post["status"] == "draft":
            post["status"] = "ready"
        P._save(sheet, data)
        return post


def pull(sheet: dict) -> dict:
    """Brings back from the cloud what was posted (or changed on the phone): status posted, and
    the date and time when changed there."""
    from . import posts as P
    remote = {p["id"]: p for p in _call("GET", "/api/posts?all=1").get("posts", [])}
    changed = 0
    with P._LOCK:
        data = P.load(sheet)
        for post in data["posts"]:
            c = remote.get((post.get("cloud") or {}).get("id", ""))
            if not c:
                continue
            post["cloud"]["status"] = c["status"]
            post["cloud"]["links"] = {k: v.get("link") for k, v in (c.get("result") or {}).items() if v.get("link")}
            if c["status"] == "posted" and post["status"] != "posted":
                post["status"] = "posted"
                changed += 1
            # date and caption come back only when changed in the cloud after Studio last sent the post
            sent_at = datetime.fromisoformat(post["cloud"].get("sent_at") or "1970-01-01T00:00:00").astimezone()
            newer = c.get("updated") and datetime.fromisoformat(c["updated"].replace("Z", "+00:00")) > sent_at
            if newer and c["status"] not in ("posted", "posting"):
                local = (datetime.fromisoformat(c["when"].replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%dT%H:%M")
                         if c.get("when") else None)
                if local != ((post.get("when") or "")[:16] or None):
                    post["when"] = local
                    changed += 1
                if c.get("caption") is not None and c["caption"] != (post.get("caption") or ""):
                    post["caption"] = c["caption"]
                    changed += 1
        P._save(sheet, data)
    return dict(changed=changed)


def _patch(cid: str, change: dict) -> dict:
    return _call("PATCH", f"/api/posts/{cid}", json.dumps(change).encode())


def sync(sheet: dict, campaign: str = "") -> dict:
    """Brings the cloud in line with Studio, for one campaign (or every post): approved posts go
    (or go again, when changed since) to post by themselves; a post no longer approved is held there
    (status ready, it does not post); a post removed in Studio is removed there. Nothing already
    posted is touched. Returns what was done and what failed."""
    from . import posts as P
    st = status()
    if not st.get("connected"):
        raise ValueError(_("Connect Studio to your cloud first."))
    if st.get("error"):
        raise ValueError(st["error"])
    data = P.load(sheet)
    mine = [p for p in data["posts"] if not campaign or p.get("campaign") == campaign]
    sent, held, removed, same, failed = 0, 0, 0, 0, []
    for p in mine:
        c = p.get("cloud") or {}
        if p["status"] == "posted" or c.get("status") in ("posted", "posting"):
            continue
        try:
            if not stale(sheet, p):
                same += 1
                continue
            if p["status"] == "approved":
                send(sheet, p["id"], "auto")
                sent += 1
            elif c.get("id") and c.get("approved"):
                _patch(c["id"], {"status": "ready"})
                with P._LOCK:
                    d = P.load(sheet)
                    q = P._find(d, p["id"])
                    q["cloud"]["approved"] = False
                    q["cloud"]["status"] = "ready"
                    P._save(sheet, d)
                held += 1
        except ValueError as e:
            failed.append(dict(id=p["id"], note=p.get("note") or (p.get("caption") or "")[:60], error=str(e)))
    for p in data.get("removed", []):
        c = p.get("cloud") or {}
        if (not campaign or p.get("campaign") == campaign) and c.get("id") and not c.get("removed") \
                and c.get("status") not in ("posted", "posting"):
            try:
                _patch(c["id"], {"status": "removed"})
                with P._LOCK:
                    d = P.load(sheet)
                    for q in d["removed"]:
                        if (q.get("cloud") or {}).get("id") == c["id"]:
                            q["cloud"]["removed"] = True
                    P._save(sheet, d)
                removed += 1
            except ValueError as e:
                failed.append(dict(id=p["id"], note=p.get("note") or "", error=str(e)))
    return dict(sent=sent, held=held, removed=removed, unchanged=same, failed=failed)


def stale(sheet: dict, p: dict, pm: dict | None = None) -> bool:
    """True when the cloud does not have the post as it is now: approved here but not (or changed
    since) there, or no longer approved here but still approved there."""
    c = p.get("cloud") or {}
    if p["status"] == "posted" or c.get("status") in ("posted", "posting"):
        return False
    if p["status"] == "approved":
        return not (c.get("id") and c.get("approved") and c.get("mode") == "auto" and c.get("hash") == content_hash(sheet, p, pm))
    return bool(c.get("id") and c.get("approved"))
