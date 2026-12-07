"""Feedback inbox: bugs and ideas the user writes in Studio (header button "Feedback"), kept on this Mac.

The builder (Claude through the MCP tools feedback_list / feedback_get / feedback_update) reads the inbox, builds the
fix or feature, and marks each item planned / in progress / done with a reply and the version it ships in. Studio shows
that status and reply next to the item, so the person who wrote it sees what happened to it.

Nothing here is sent anywhere: the inbox is one JSON file in Studio's data folder, screenshots sit next to it.

  feedback.json   {"items": [item, ...]}  newest first
  feedback_files/ <item id>-<n>.png|jpg   attached screenshots

item = {id, kind: bug|idea, title, text, status, created, updated, by, version, area, account,
        context: {...what Studio was showing, recent errors}, files: [name], reply, done_in, log: [{at, by, status, reply}]}
"""
import base64
import binascii
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import secrets
import threading

import datapolicy

KINDS = ("bug", "idea")
STATUSES = ("new", "planned", "in_progress", "done", "wont_do")
STATUS_LABEL = {"new": "New", "planned": "Planned", "in_progress": "In progress", "done": "Done", "wont_do": "Won't do"}
FILE = "feedback.json"
LOCK = "feedback.lock"
FILES_DIR = "feedback_files"
MAX_TITLE = 160
MAX_TEXT = 8000
MAX_FILES = 4
MAX_FILE_BYTES = 6 * 1024 * 1024
IMG = {"image/png": "png", "image/jpeg": "jpg"}
_tlock = threading.Lock()


def _dir():
    return datapolicy._dir()


def _now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


@contextlib.contextmanager
def _open():
    """Lock (threads and the MCP process), load, yield the doc; the caller's changes are saved on exit."""
    d = _dir()
    d.mkdir(parents=True, exist_ok=True)
    with _tlock, open(d / LOCK, "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            doc = json.loads((d / FILE).read_text())
            if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
                doc = {"items": []}
        except (OSError, ValueError):
            doc = {"items": []}
        before = json.dumps(doc, sort_keys=True)
        yield doc
        if json.dumps(doc, sort_keys=True) != before:
            tmp = d / f"{FILE}.{os.getpid()}.{threading.get_ident()}.tmp"
            tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1))
            tmp.replace(d / FILE)


def _read():
    with _open() as doc:
        return doc["items"]


def _clean(s, n):
    return str(s or "").replace("\r\n", "\n").strip()[:n]


def _version():
    try:
        import updater  # noqa: PLC0415
        return updater.current_version()
    except Exception:  # noqa: BLE001
        return ""


def _save_image(item_id, n, data_url):
    m = re.match(r"^data:(image/(?:png|jpeg));base64,(.+)$", str(data_url or ""), re.S)
    if not m:
        raise ValueError("a screenshot must be a PNG or JPEG image")
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("the screenshot could not be read") from None
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError(f"a screenshot can be at most {MAX_FILE_BYTES // (1024 * 1024)} MB")
    d = _dir() / FILES_DIR
    d.mkdir(parents=True, exist_ok=True)
    name = f"{item_id}-{n}.{IMG[m.group(1)]}"
    (d / name).write_bytes(raw)
    return name


def _ctx(c):
    """Keep only plain, short values from what the UI sends (no secrets are in it, but keep it small)."""
    out = {}
    if not isinstance(c, dict):
        return out
    for k, v in list(c.items())[:30]:
        k = str(k)[:40]
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v if not isinstance(v, str) else v[:500]
        elif isinstance(v, list):
            out[k] = [str(x)[:500] for x in v[:20]]
    return out


def add(body, by="you"):
    kind = body.get("kind")
    if kind not in KINDS:
        raise ValueError("pick Bug or Idea")
    title = _clean(body.get("title"), MAX_TITLE)
    text = _clean(body.get("text"), MAX_TEXT)
    if not title:
        raise ValueError("write a short title")
    shots = body.get("screenshots") or []
    if not isinstance(shots, list) or len(shots) > MAX_FILES:
        raise ValueError(f"at most {MAX_FILES} screenshots")
    iid = "fb_" + dt.datetime.now().strftime("%y%m%d") + "_" + secrets.token_hex(3)
    files = [_save_image(iid, i + 1, s) for i, s in enumerate(shots)]
    now = _now()
    item = {"id": iid, "kind": kind, "title": title, "text": text, "status": "new", "created": now, "updated": now,
            "by": by, "version": _version(), "area": _clean(body.get("area"), 60), "account": _clean(body.get("account"), 80),
            "context": _ctx(body.get("context")), "files": files, "reply": "", "done_in": "",
            "log": [{"at": now, "by": by, "status": "new", "reply": ""}]}
    with _open() as doc:
        doc["items"].insert(0, item)
    return item


def update(iid, status=None, reply=None, done_in=None, by="claude"):
    if status is not None and status not in STATUSES:
        raise ValueError("status must be one of " + ", ".join(STATUSES))
    with _open() as doc:
        it = next((x for x in doc["items"] if x.get("id") == iid), None)
        if not it:
            raise ValueError(f"no feedback item {iid}")
        if status is not None:
            it["status"] = status
        if reply is not None:
            it["reply"] = _clean(reply, MAX_TEXT)
        if done_in is not None:
            it["done_in"] = _clean(done_in, 20)
        it["updated"] = _now()
        it.setdefault("log", []).append({"at": it["updated"], "by": by, "status": it["status"], "reply": it["reply"]})
        return dict(it)


def edit(iid, body):
    """The writer's own edit in Studio: title, text, kind, or withdraw (status wont_do with their note)."""
    with _open() as doc:
        it = next((x for x in doc["items"] if x.get("id") == iid), None)
        if not it:
            raise ValueError(f"no feedback item {iid}")
        if body.get("kind") in KINDS:
            it["kind"] = body["kind"]
        if body.get("title") is not None:
            t = _clean(body["title"], MAX_TITLE)
            if not t:
                raise ValueError("write a short title")
            it["title"] = t
        if body.get("text") is not None:
            it["text"] = _clean(body["text"], MAX_TEXT)
        if body.get("status") in ("new", "wont_do"):  # reopen, or withdraw
            it["status"] = body["status"]
        it["updated"] = _now()
        it.setdefault("log", []).append({"at": it["updated"], "by": "you", "status": it["status"], "reply": it.get("reply", "")})
        return dict(it)


def delete(iid):
    with _open() as doc:
        it = next((x for x in doc["items"] if x.get("id") == iid), None)
        if not it:
            raise ValueError(f"no feedback item {iid}")
        doc["items"].remove(it)
    for f in it.get("files") or []:
        with contextlib.suppress(OSError):
            (_dir() / FILES_DIR / f).unlink()
    return {"ok": True}


def file_path(name):
    """A screenshot's path, or None (only names this module wrote)."""
    if not re.fullmatch(r"fb_\d{6}_[0-9a-f]{6}-\d\.(png|jpg)", str(name or "")):
        return None
    p = _dir() / FILES_DIR / name
    return p if p.is_file() else None


def counts(items=None):
    items = _read() if items is None else items
    c = {s: 0 for s in STATUSES}
    for x in items:
        c[x.get("status", "new")] = c.get(x.get("status", "new"), 0) + 1
    return c


def view():
    items = _read()
    return {"items": items, "counts": counts(items), "statuses": STATUS_LABEL, "version": _version()}


def listing(status=None, kind=None, open_only=False, limit=100):
    items = _read()
    if open_only:
        items = [x for x in items if x.get("status") in ("new", "planned", "in_progress")]
    if status:
        items = [x for x in items if x.get("status") == status]
    if kind:
        items = [x for x in items if x.get("kind") == kind]
    out = []
    for x in items[:max(1, min(int(limit or 100), 500))]:
        y = {k: x.get(k) for k in ("id", "kind", "title", "status", "created", "updated", "by", "version", "area", "done_in", "reply")}
        y["text"] = (x.get("text") or "")[:400]
        y["screenshots"] = len(x.get("files") or [])
        out.append(y)
    return {"items": out, "counts": counts(), "version": _version()}


def get(iid):
    it = next((x for x in _read() if x.get("id") == iid), None)
    if not it:
        raise ValueError(f"no feedback item {iid}")
    it = dict(it)
    it["screenshot_paths"] = [str(_dir() / FILES_DIR / f) for f in it.get("files") or []]
    return it
