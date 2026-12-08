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


def _multipart(meta: dict, images: list) -> tuple[bytes, str]:
    k = uuid.uuid4().hex
    out = (f'--{k}\r\nContent-Disposition: form-data; name="meta"\r\n'
           f'Content-Type: application/json\r\n\r\n').encode() + json.dumps(meta, ensure_ascii=False).encode() + b"\r\n"
    for i, data in enumerate(images, 1):
        out += (f'--{k}\r\nContent-Disposition: form-data; name="image{i}"; filename="{i:02d}.jpg"\r\n'
                f'Content-Type: image/jpeg\r\n\r\n').encode() + data + b"\r\n"
    return out + f"--{k}--\r\n".encode(), f"multipart/form-data; boundary={k}"


def _title(sheet: dict, post: dict) -> str:
    from .posts import _photo_map
    pm = _photo_map(sheet)
    names = []
    for s in post["slides"]:
        n = (pm.get((s["day"], s["key"])) or {}).get("name") or ""
        if n and n not in names:
            names.append(n)
    return " · ".join(names)[:120]


def send(sheet: dict, pid: str, mode: str = "remind") -> dict:
    """Renders the post's images and sends them, with the caption and time, to the user's cloud.
    Sending again replaces the images and text (unless it was already posted there)."""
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
        images = []
        for i in range(len(post["slides"])):
            b = io.BytesIO()
            P.render(sheet, post, i).save(b, "JPEG", quality=q, optimize=True, progressive=True)
            images.append(b.getvalue())
        when = None
        if post.get("when"):
            when = datetime.fromisoformat(post["when"][:16]).astimezone().isoformat()   # the computer's time zone
        meta = dict(id=(post.get("cloud") or {}).get("id", ""), studio_id=post["id"], title=_title(sheet, post),
                    caption=post.get("caption") or "", when=when, mode=mode)
    body, ctype = _multipart(meta, images)
    r = _call("POST", "/api/posts", body, ctype)   # outside the lock: the Posts tab keeps working meanwhile
    with P._LOCK:
        data = P.load(sheet)
        post = P._find(data, pid)
        post["cloud"] = dict(id=r["id"], sent_at=datetime.now().isoformat(timespec="seconds"), mode=mode)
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
