#!/usr/bin/env python3
"""Marketing Studio (Ads, Email, SEO, SoMe) on the Mac (http://localhost:4830). The Ads area is the original Ads Studio:
our own Google Ads Editor.

Shows everything Editor holds for an account, lets you (and Claude, through the MCP server in mcp_server.py)
build up a draft of changes, and pushes the draft into Editor with one click (gae apply --restart).
Editor is then only where you review and Post. Or push live: the draft goes straight to the Google Ads API
(live.py) after a validateOnly preview and your confirmation. Meta (Facebook + Instagram) works the same way
through meta_ads.py: one key per Meta ad account ("meta" for the .env account, "meta_<id>" for ones added in Settings).

  python3 shared/gae/studio/server.py [--port 4830] [--no-open]

Guard (every request): the Host header must be localhost:<port> or 127.0.0.1:<port> (stops DNS rebinding).
Every POST also needs Content-Type application/json, an Origin (if sent) of this server, and the header
X-Studio-Press with a random secret made at start-up and put into index.html when it is served. So another web page
in the browser can't press Studio's buttons. A program running on the Mac could still read the page and the secret:
the real rule stays that Claude (mcp_server.py) has no tools for live actions.
"""
import argparse, html, json, os, re, secrets, threading, time, traceback, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import core
import datapolicy
import datasources
import fx
import geo_countries  # country list + quick groups for the Meta ad set location picker
import live
import meta_ads as meta
import meta_tests
import audiences  # [audiences] Google Audience lists view (audiences.py)
import meta_audiences  # [audiences] Meta Audiences view
import overview
import alerts  # Ads alerts (areas/alerts.py): rules, hourly / daily checks, history
import health
import gapi
import progress
import jobs  # background live preview / push jobs (jobs.py), polled at GET /api/jobs/<id>
import scheduler  # background jobs (one thread, started in main)
import areas
import setup_routes  # keys (Keychain), Sign in with Google, .env import
import team  # team sync: join a team server, sync drafts (team.py)
import team_reviews  # team approvals, push gating, why note, owners (team_reviews.py)
import demandgen  # Demand Gen / YouTube video ads (Videos tab): reads; its change types go through live.py
import youtube_upload  # upload a video file to YouTube (Google-managed channel), the user's own button only
import team_live  # team presence, claims, comments, mentions, activity (team_live.py)
import team_notify  # team notifications: the bell, rules, Focus and Away (team_notify.py)
import feedback  # bugs and ideas written in Studio (feedback.py); the builder reads them through the MCP
import updater  # [mac-app updater] in-app updates (GitHub Releases), see updater.py

HERE = Path(__file__).resolve().parent
PUSH_LOCK = threading.Lock()
PRESS = secrets.token_urlsafe(24)  # per process; the page gets it in <meta name="studio-press">
FAVICON = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#1f3a5f"/>'
           b'<path d="M8 21l5-6 4 4 7-9" stroke="#e8c07a" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def _int(v):
    return int(v) if v not in (None, "", "null") else None


def state(acct, q=None):
    q = q or {}
    info = next((a for a in gapi.accounts_any() if a["id"] == acct), {})
    try:
        pending = core.editor_pending(acct)
    except Exception:  # noqa: BLE001 - no Editor data on this machine
        pending = {}
    try:
        running = core.gae.editor_running()
    except Exception:  # noqa: BLE001
        running = False
    return {"draft": core.draft(acct), "editor_pending": pending, "last_download": info.get("last_download"),
            "editor_running": running, "pushing": PUSH_LOCK.locked(), "last_live_push": live.last_push(acct),
            "google": gapi.info(acct, q.get("days"), q.get("start"), q.get("end"))}


def _after_live(acct, res):
    """Studio's API cache should show what was just pushed or undone: only this account is read again (and marked
    fetched). Meta does the same inside meta.push / meta.undo (meta.refresh_account)."""
    if isinstance(res, dict) and res.get("ok"):
        threading.Thread(target=lambda: gapi.refresh(acct), daemon=True).start()
    return res


_CUR = {}  # account id -> its currency (an account's currency never changes); also kept in account_currency.json


def _cur_file():
    return core.STUDIO_DIR / "account_currency.json"


def account_currency(a):
    """The account's own currency: Google from Editor's AccountSetting (else the API, asked once and kept), Meta from
    its cached account."""
    if not _CUR:
        try:
            _CUR.update(json.loads(_cur_file().read_text()))
        except (OSError, ValueError):
            pass
    if a["id"] in _CUR:
        return _CUR[a["id"]]
    cur = ""
    try:
        if a.get("channel") == "meta":
            c = core.STUDIO_DIR / f"meta_cache_{a['id']}.json"
            cur = (json.loads(c.read_text()).get("account") or {}).get("currency", "") if c.exists() else ""
        else:
            try:
                db = core._db(a["id"])
                try:
                    row = db.execute("SELECT currencyCode FROM AccountSetting LIMIT 1").fetchone()
                finally:
                    db.close()
                cur = (row[0] if row else "") or ""
            except (Exception, SystemExit):  # noqa: BLE001 - no Editor copy: ask the API (read-only)
                r = live.query(a["id"], "SELECT customer.currency_code FROM customer LIMIT 1")
                cur = (r[0] if r else {}).get("customer", {}).get("currencyCode", "")
    except Exception:  # noqa: BLE001 - unknown: the UI then shows the native figure only
        cur = ""
    if cur:
        _CUR[a["id"]] = cur.upper()
        try:
            _cur_file().write_text(json.dumps(_CUR))
        except OSError:
            pass
    return cur.upper()


def accounts_with_currency():
    return [{**a, "currency": account_currency(a)} for a in gapi.accounts_any() + meta.accounts()]


def display_currency():
    """'own' (each account in its own currency, the default) or a currency code. Display only."""
    cur = str(meta.settings().get("display_currency") or "own").strip()
    return "own" if cur.lower() == "own" else cur.upper()


def set_display_currency(cur):
    cur = (cur or "own").strip()
    cur = "own" if cur.lower() == "own" else cur.upper()
    if cur != "own" and fx.rate("EUR", cur) is None:
        raise ValueError(f"no ECB rate for {cur}")
    s = meta.settings()
    s["display_currency"] = cur
    meta.save_settings(s)
    return {"display_currency": cur}


def settings_view():
    s = meta.settings()
    accts = accounts_with_currency()
    own = sorted({a["currency"] for a in accts if a["currency"]})
    return {"google": [{**a, "source": gapi.source(a["id"])} for a in gapi.accounts_any()], "meta": meta.accounts(), "views": s["views"], "meta_token": bool(meta.TOKEN),
            "display_currency": display_currency(), "currencies": fx.DISPLAY + [c for c in own if c not in fx.DISPLAY], "fx": fx.info()}


def google_test(acct):
    """Read-only check that the Google Ads API can reach this account (needed for Push live)."""
    cid = core.resolve(acct)
    try:
        r = live.query(cid, "SELECT customer.descriptive_name, customer.currency_code FROM customer LIMIT 1")
        c = (r[0] if r else {}).get("customer", {})
        return {"ok": True, "message": f"API access OK: {c.get('descriptiveName', cid)} ({c.get('currencyCode', '')})"}
    except Exception as ex:  # noqa: BLE001
        return {"ok": False, "message": f"No API access: {ex}"}


def _range_label(q):
    """'1 Oct to 31 Oct' (year added when it is not this year), or 'the last 30 days'."""
    import datetime as dt  # noqa: PLC0415
    try:
        a, b = dt.date.fromisoformat(q["start"]), dt.date.fromisoformat(q["end"])
    except (KeyError, TypeError, ValueError):
        return f"the last {q.get('days') or 7} days"
    f = lambda d: f"{d.day} {d:%b}" + ("" if d.year == dt.date.today().year else f" {d.year}")  # noqa: E731
    return f"{f(a)} to {f(b)}"


def data_cached(q):
    """Is the date range on screen already cached for this account (so showing it pulls nothing)? For the UI's
    "Fetching stats for ..." note. No API calls."""
    acct = q.get("acct")
    label = _range_label(q)
    if meta.is_meta(acct):
        meta.use(acct)
        win = _meta_window(q)
        level = {"campaigns": "campaign", "adsets": "adset", "ads": "ad"}.get(q.get("kind") or "campaigns")
        return {"cached": meta._cache_file().exists() and (level is None or meta.insights_cached(level, **win)), "label": label}
    cid = core.resolve(acct)
    key, _ = gapi.window(q.get("days"), q.get("start"), q.get("end"))
    return {"cached": not gapi.use_api(cid) or (gapi.is_fresh(cid, "base") and gapi.is_fresh(cid, key)), "label": label}


def data_refresh(body):
    res = datasources.refresh(body.get("source"), body.get("account") or None,
                              **{k: body.get(k) for k in ("days", "start", "end", "parts") if body.get(k) not in (None, "")})
    _alerts_after(body.get("source"), body.get("account") or None)
    return res


def _alerts_after(source, account=None):
    """The user's own Refresh: check the alert rules for what was just refreshed (background; nothing when no rule applies)."""
    try:
        alerts.after_refresh(source, account)
    except Exception:  # noqa: BLE001 - never break a refresh
        traceback.print_exc()


def _meta_after(res):
    """After a Meta push or undo (meta.push / meta.undo already read the account again)."""
    return res


def _kw(fn, report):
    """The engine's optional progress keyword (progress=fn(done, total, label, item_key, status)) when it has one."""
    return {"progress": report} if jobs.accepts(fn, "progress") else {}


def _jobs_acct(a):
    """The account key jobs are filed under: the Meta UI key as sent, or the resolved Google account id."""
    if meta.is_meta(a):
        return str(a)
    return str(core.resolve(a))


def live_job(source, acct, path, body):
    """A live preview or push as a background job (jobs.py): same engine calls, same gating and guards as the
    synchronous routes. Returns (status code, JSON). A push holds PUSH_LOCK until it ends; a second push on the same
    account answers 409 with the running job's id."""
    kind = "push" if path == "/api/live/push" else "preview"
    if kind == "push":
        busy = jobs.running_push(acct)
        if busy:
            return 409, {"error": "a push is already running for this account", "job": busy}
        if not PUSH_LOCK.acquire(blocking=False):
            others = [j["id"] for j in jobs.latest() if j["kind"] == "push" and j["state"] == "running"]
            return 409, {"error": "a push is already running", "job": others[0] if others else None}
    meta_refresh = source == "meta" and kind == "push" and jobs.accepts(meta.push, "refresh")

    def google(report):
        if kind == "preview":
            return team_reviews.gated_preview("ads", f"ads:{acct}", body, lambda only: live.preview(
                acct, bool(body.get("enable_new")), only=only, **_kw(live.preview, report)))
        kw = _kw(live.push, report)
        if not kw:
            report.use_progress_py(acct)
        return _after_live(acct, team_reviews.gated_push("ads", f"ads:{acct}", body, lambda only: live.push(
            acct, bool(body.get("enable_new")), bool(body.get("accept_spend")), bool(body.get("accept_permanent")), only, **kw),
            "Pushed live to Google Ads"))

    def meta_job(report):
        meta.use(acct)  # Meta's account is per thread
        if kind == "preview":
            return team_reviews.gated_preview("ads", f"ads:{meta.acct()}", body, lambda only: meta.preview(
                bool(body.get("enable_new")), only=only, **_kw(meta.preview, report)))
        kw = _kw(meta.push, report)
        if not kw:
            report.use_progress_py(meta.acct())
        if meta_refresh:
            kw["refresh"] = False
        res = team_reviews.gated_push("ads", f"ads:{meta.acct()}", body, lambda only: meta.push(
            bool(body.get("enable_new")), bool(body.get("accept_spend")), bool(body.get("accept_permanent")), only, **kw),
            "Pushed live to Meta")
        if isinstance(res, dict):
            res["refreshing"] = bool(meta_refresh)
        return res

    def run(report):
        try:
            return (google if source == "google" else meta_job)(report)
        finally:
            if kind == "push":
                PUSH_LOCK.release()

    def after(job):
        if job["state"] == "error":
            return
        if kind == "push" and job["state"] == "done":
            try:
                team_live.after_post("/api/live/push", body, job["result"])  # [team live] as the synchronous route does
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        if meta_refresh:
            def refresh():
                try:
                    meta.use(acct)
                    meta.refresh_account()  # only this ad account
                except Exception:  # noqa: BLE001 - the push is done; a failed read only leaves the cache older
                    traceback.print_exc()
                finally:
                    jobs.set_result(job["id"], refreshing=False)
            threading.Thread(target=refresh, daemon=True).start()

    try:
        return 202, {"job": jobs.start(kind, source, acct, run, after)}
    except jobs.Busy as b:
        if kind == "push":
            PUSH_LOCK.release()
        return 409, {"error": str(b), "job": b.job_id}
    except Exception as ex:  # noqa: BLE001 - e.g. no thread could be started: never keep the push lock
        traceback.print_exc()
        if kind == "push":
            PUSH_LOCK.release()
        return 500, {"error": f"could not start the job: {ex}"}


def prepare_job(acct, body):
    """POST /api/meta/media/prepare {"acct", "path"}: upload a media library file to the Meta ad account now, as a
    background job (kind "upload"), so a later Push live reuses it. -> (status code, JSON)."""
    if not meta.is_meta(acct):
        return 400, {"error": "acct must be a Meta ad account"}
    try:
        meta.use(acct)
        media_id = meta.resolve_media(body.get("path"), body.get("media_id"))
    except (ValueError, KeyError, TypeError) as ex:
        return 400, {"error": str(ex)}
    except Exception as ex:  # noqa: BLE001 - e.g. an unreadable media index: an answer, never an escaped error
        traceback.print_exc()
        return 500, {"error": f"could not prepare the file: {ex}"}

    def run(report):
        meta.use(acct)  # Meta's account is per thread
        return meta.prepare_media(media_id, progress=report)
    try:
        return 202, {"job": jobs.start("upload", "meta", acct, run, ref=media_id), "media_id": media_id}
    except jobs.Busy as b:
        return 409, {"error": str(b), "job": b.job_id}
    except Exception as ex:  # noqa: BLE001
        traceback.print_exc()
        return 500, {"error": f"could not start the job: {ex}"}


def _then(res, fn):
    fn()
    return res


def _meta_window(q):
    """The UI's date range (days, or start/end) -> meta.grid / meta.insights arguments (window, or since/until)."""
    if q.get("start") or q.get("end"):
        return {"window": None, "since": q.get("start"), "until": q.get("end")}
    return {"window": q.get("days") or q.get("window") or 7, "since": None, "until": None}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _port(self):
        return self.server.server_address[1]

    def _host_ok(self):
        """DNS rebinding guard: only answer requests addressed to this server by its loopback name."""
        return (self.headers.get("Host") or "").strip().lower() in (f"localhost:{self._port()}", f"127.0.0.1:{self._port()}")

    def _post_problem(self):
        """None if this POST came from Studio's own page, else why not."""
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return "POST needs Content-Type application/json"
        origin = self.headers.get("Origin")
        if origin is not None and origin.rstrip("/").lower() not in (f"http://localhost:{self._port()}", f"http://127.0.0.1:{self._port()}"):
            return "POST from another site is not allowed"
        if not secrets.compare_digest(self.headers.get("X-Studio-Press") or "", PRESS):
            return "POST needs Studio's own page (missing or wrong X-Studio-Press header): reload the page"
        return None

    def _index(self):
        page = (HERE / "index.html").read_text(encoding="utf-8")
        page = page.replace("<head>", f'<head>\n<meta name="studio-press" content="{html.escape(PRESS)}">', 1)
        return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")

    def _run(self, fn, body=None):
        try:
            res = fn()
            self._send(200, res)
            if self.command == "POST":
                try:
                    team_live.after_post(self.path, body, res)  # [team live] tell the team about pushes / publishes
                except Exception:  # noqa: BLE001 - the answer is already sent; never a second response
                    traceback.print_exc()
        except Exception as ex:  # noqa: BLE001 - surface every error in the UI
            traceback.print_exc()
            self._send(400, {"error": str(ex)})

    def _media(self, media_id):
        """A file stored for a new Meta ad (not on Meta yet), so the UI can show it."""
        try:
            path, ctype = meta.media_file(media_id)
            data = path.read_bytes()
        except Exception as ex:  # noqa: BLE001
            return self._send(404, {"error": str(ex)})
        # Byte ranges: WebKit (Safari, the Mac app's web view) only plays a video when the server answers Range requests
        status, total, start, end = 200, len(data), 0, len(data) - 1
        m = re.match(r"bytes=(\d*)-(\d*)$", (self.headers.get("Range") or "").strip())
        if m and total and (m.group(1) or m.group(2)):
            if m.group(1):
                start, end = int(m.group(1)), min(int(m.group(2)) if m.group(2) else total - 1, total - 1)
            else:  # the last N bytes
                start = max(total - int(m.group(2)), 0)
            if start > end or start >= total:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{total}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = 206
        body = data[start:end + 1]
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.send_header("Cache-Control", "private, max-age=86400")
        self.end_headers()
        self.wfile.write(body)

    def _static(self, rel):
        f = (HERE / "static" / rel).resolve()
        if HERE / "static" not in f.parents or not f.is_file():
            return self._send(404, {"error": "not found"})
        ctype = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}.get(f.suffix, "application/octet-stream")
        return self._send(200, f.read_bytes(), ctype)

    def _area(self, method, path, args):
        """/api/area/<name>/<key> -> areas/<name>.py GET/POST[key](args)."""
        parts = path.split("?")[0].split("/")[3:]
        if len(parts) != 2 or parts[0] not in areas.AREAS:
            return self._send(404, {"error": "no such area"})
        fn = getattr(areas.AREAS[parts[0]], method, {}).get(parts[1])
        if not fn:
            return self._send(404, {"error": "not found"})
        return self._run(lambda: fn(args), args)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not self._host_ok():
            return self._send(403, {"error": "Studio only answers on localhost (wrong Host header)"})
        if u.path in ("/", "/index.html"):
            return self._index()
        if u.path == "/favicon.ico":
            return self._send(200, FAVICON, "image/svg+xml")
        if u.path == "/api/accounts":
            return self._run(accounts_with_currency)
        if u.path == "/api/jobs":  # background live preview / push jobs, newest first
            return self._run(lambda: {"jobs": jobs.latest(_jobs_acct(q["acct"]) if q.get("acct") else None, _int(q.get("limit")) or 20)})
        if u.path.startswith("/api/jobs/"):
            j = jobs.get(u.path[len("/api/jobs/"):])
            return self._send(200, j) if j else self._send(404, {"error": "no such job"})
        if u.path == "/api/fx":
            return self._run(lambda: {**fx.info(), "display_currency": display_currency()})
        if u.path == "/api/overview":
            return self._run(lambda: overview.build(q.get("days", "7"), display_currency()))
        if u.path == "/api/settings":
            return self._run(settings_view)
        if u.path.startswith("/static/"):
            return self._static(u.path[len("/static/"):])
        if u.path == "/api/setup":
            return self._run(setup_routes.status)
        if u.path == "/oauth/google/callback":
            code, page = setup_routes.google_callback(q)
            return self._send(code, page.encode(), "text/html; charset=utf-8")
        # [mac-app updater] begin - version + update check for the native app's "Update available" banner
        if u.path == "/api/app/version":
            return self._run(updater.version_info)
        if u.path == "/api/app/update/check":
            return self._run(lambda: updater.status(force=q.get("force") == "1"))
        # [mac-app updater] end
        if u.path.startswith("/api/team/live/"):  # [team live]
            return self._run(lambda: team_live.get(u.path, q))
        if u.path.startswith("/api/team/notify/"):  # [team notify]
            return self._run(lambda: team_notify.get(u.path, q))
        if u.path == "/api/team/status":
            return self._run(team.status)
        if u.path == "/api/team/conflicts":
            return self._run(team.conflicts)
        if u.path == "/api/team/changeset":
            return self._run(team.changeset_get)
        if u.path.startswith("/api/team/reviews/"):  # [team reviews]
            return self._run(lambda: team_reviews.get_route(u.path, q))
        if u.path == "/api/feedback":
            return self._run(feedback.view)
        if u.path == "/api/feedback/file":
            p = feedback.file_path(q.get("name"))
            if not p:
                return self._send(404, {"error": "no such screenshot"})
            return self._send(200, p.read_bytes(), "image/png" if p.suffix == ".png" else "image/jpeg")
        if u.path == "/api/areas":
            return self._run(lambda: [{"name": n, "label": getattr(m, "LABEL", n)} for n, m in areas.AREAS.items()])
        if u.path == "/api/progress":
            return self._run(lambda: progress.get(q.get("key", "")))
        if u.path.startswith("/api/area/"):
            return self._area("GET", u.path, q)
        if u.path == "/api/data/status":
            return self._run(datasources.status)
        if u.path == "/api/data/cached":
            return self._run(lambda: data_cached(q))
        if u.path == "/api/data/calls" and os.environ.get("STUDIO_CALL_LOG"):
            return self._run(lambda: datapolicy.calls(q.get("reset") == "1"))
        if u.path == "/api/scheduler":
            return self._run(scheduler.status)
        if u.path == "/api/health":
            return self._run(lambda: {"summary": health.summary(), **(health.cached() or {"checked_at": None, "results": []})})
        if u.path == "/api/social/media":  # a stored SoMe file (post media, story frames): no Meta ad account needed to show it
            return self._media(q.get("id"))
        if u.path == "/api/meta/countries":  # the country list + quick groups for the ad set location picker (no network)
            return self._run(geo_countries.for_ui)
        if u.path == "/api/meta/status":  # read-only: live status / review of pushed Meta objects
            if not meta.is_meta(q.get("acct") or meta.KEY):
                return self._send(400, {"error": "acct must be a Meta ad account"})
            try:
                meta.use(q.get("acct") or meta.KEY)
            except ValueError as ex:
                return self._send(400, {"error": str(ex)})
            return self._run(lambda: meta.status(q.get("ids", ""), q.get("level", "ad")))
        if meta.is_meta(q.get("acct")):
            try:
                meta.use(q.get("acct"))
            except ValueError as ex:
                return self._send(400, {"error": str(ex)})
            if u.path == "/api/meta/media":
                return self._media(q.get("id"))
            win = _meta_window(q)
            routes = {
                "/api/meta/preview": lambda: meta.ad_preview(q["id"], q.get("placement", "facebook"), q.get("creative")),
                "/api/meta/insights": lambda: meta.insights(q.get("level", "campaign"), **win),
                "/api/meta/media/list": meta.list_media,
                "/api/tree": lambda: meta.tree(q.get("status", "active")),
                "/api/grid": lambda: meta.grid(q["kind"], q.get("campaign_id"), q.get("ad_group_id"), q.get("status", "active"), q.get("search"), **win),
                "/api/state": lambda: {**meta.state(), "pushing": PUSH_LOCK.locked()},
                "/api/live/history": lambda: meta.history(),
                "/api/live/progress": lambda: progress.get(meta.acct()),
                "/api/meta/tests": lambda: meta_tests.studies(),  # [meta tests] read-only
                "/api/meta/tests/results": lambda: meta_tests.results(q.get("id")),
                "/api/audiences": lambda: meta_audiences.rows(meta.load()),  # [audiences] read-only (cached)
                "/api/audiences/detail": lambda: meta_audiences.detail(q["id"], meta),  # one read: the audience's rule
            }
            return self._run(routes[u.path]) if u.path in routes else self._send(404, {"error": "not found"})
        acct = core.resolve(q.get("acct"))
        routes = {
            "/api/tree": lambda: gapi.tree_any(acct, q.get("status", "active")),
            "/api/grid": lambda: gapi.grid_any(acct, q["kind"], _int(q.get("campaign_id")), _int(q.get("ad_group_id")),
                                               q.get("status", "active"), q.get("search"), None, q.get("days"), q.get("start"), q.get("end")),
            "/api/state": lambda: state(acct, q),
            "/api/geo": lambda: gapi.geo_any(acct, q.get("q", "")),
            "/api/live/history": lambda: live.history(acct),
            "/api/live/progress": lambda: progress.get(acct),
            "/api/videos": lambda: demandgen.library(acct),  # read-only, cached until a refresh
            "/api/videos/info": lambda: demandgen.video_info(acct, q.get("v", "")),
            "/api/videos/uploads": lambda: youtube_upload.history(acct),
            "/api/videos/upload_status": lambda: youtube_upload.status(acct, q.get("resource", "")),
            "/api/audiences": lambda: audiences.rows(acct),  # [audiences] read-only (cached account data)
        }
        if u.path in routes:
            return self._run(routes[u.path])
        self._send(404, {"error": "not found"})

    def _drain_small(self, limit=1 << 20):
        """Read a small refused body before answering, so closing the connection doesn't reset it and lose the answer.
        Big bodies are not read (the connection is closed anyway). At most 2 seconds in all: a client that sends slowly,
        or stops, can't hold the answer longer (each read gets only what is left of the 2 seconds)."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return
        if not 0 < n <= limit:
            return
        was = self.connection.gettimeout()
        end = time.monotonic() + 2
        try:
            while n > 0:
                left = end - time.monotonic()
                if left <= 0:
                    break
                self.connection.settimeout(left)
                got = self.rfile.read1(min(n, 65536)) if hasattr(self.rfile, "read1") else self.rfile.read(min(n, 65536))
                if not got:
                    break
                n -= len(got)
        except OSError:
            pass
        finally:
            try:
                self.connection.settimeout(was)
            except OSError:
                pass

    def _stage_video(self, store=None):
        """POST /api/videos/stage?name=<file name>: the raw bytes of a video picked in the page, streamed to Studio's
        staging folder (never read into memory) for a video_upload draft item. Same guards as every POST, but the body is
        application/octet-stream instead of JSON. Nothing leaves this Mac here.
        store: another receiver (rfile, length, name) -> answer; POST /api/meta/media/raw?name= uses meta.store_media_stream
        (an image or video for a new Meta ad, kept in Studio's media library: no base64)."""
        if not self._host_ok():
            return self._send(403, {"error": "Studio only answers on localhost (wrong Host header)"})
        origin = self.headers.get("Origin")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/octet-stream" \
                or (origin is not None and origin.rstrip("/").lower() not in (f"http://localhost:{self._port()}", f"http://127.0.0.1:{self._port()}")) \
                or not secrets.compare_digest(self.headers.get("X-Studio-Press") or "", PRESS):
            self.close_connection = True
            self._drain_small()
            return self._send(403, {"error": "upload staging needs Studio's own page"})
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        try:
            n = int(self.headers.get("Content-Length") or -1)
            if store:
                return self._send(200, store(self.rfile, n, q.get("name", "")))
            return self._send(200, youtube_upload.stage(self.rfile, n, q.get("name", "")))
        except ValueError as ex:
            self.close_connection = True
            return self._send(400, {"error": str(ex)})
        except OSError as ex:  # e.g. the disk is full: a JSON answer the page can show, never a dropped connection
            self.close_connection = True
            return self._send(507 if getattr(ex, "errno", None) == 28 else 500,
                              {"error": f"Studio couldn't save the file on this Mac ({ex.strerror or ex})"})

    def do_POST(self):
        if urlparse(self.path).path == "/api/videos/stage":
            return self._stage_video()
        if urlparse(self.path).path == "/api/meta/media/raw":  # [S2b M23] a new ad's file as raw bytes, streamed to disk
            return self._stage_video(lambda f, n, name: meta.store_media_stream(name, f, n))
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self._host_ok():
            return self._send(403, {"error": "Studio only answers on localhost (wrong Host header)"})
        why = self._post_problem()
        if why:
            return self._send(403, {"error": why})
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            return self._send(400, {"error": "body is not valid JSON"})
        if not isinstance(body, dict):
            return self._send(400, {"error": "body must be a JSON object"})
        if self.path == "/api/setup/save":
            return self._run(lambda: setup_routes.save(body))
        if self.path == "/api/setup/import_env":
            return self._run(lambda: setup_routes.import_env(body))
        if self.path == "/api/setup/google/start":
            return self._run(lambda: setup_routes.google_start(self.server.server_address[1]))
        if self.path == "/api/setup/google/sign_out":
            return self._run(lambda: setup_routes.google_sign_out(body))
        if self.path == "/api/app/update/apply":  # [mac-app updater] download, verify, swap the .app
            return self._run(updater.apply_update)
        if self.path == "/api/feedback/add":
            return self._run(lambda: feedback.add(body))
        if self.path == "/api/feedback/edit":
            return self._run(lambda: feedback.edit(str(body.get("id") or ""), body))
        if self.path == "/api/feedback/delete":
            return self._run(lambda: feedback.delete(str(body.get("id") or "")))
        if self.path.startswith("/api/team/"):
            return self._team_post(body)
        if self.path == "/api/data/refresh":
            return self._run(lambda: data_refresh(body))
        if self.path.startswith("/api/settings/"):
            return self._settings_post(body)
        if self.path.startswith("/api/area/"):
            return self._area("POST", self.path, body)
        if self.path == "/api/meta/media/prepare":
            return self._send(*prepare_job(str(body.get("acct") or meta.KEY), body))
        if meta.is_meta(body.get("acct")):
            return self._meta_post(body)
        acct = core.resolve(body.get("acct"))
        if body.get("background") is True and self.path in ("/api/live/preview", "/api/live/push"):
            return self._send(*live_job("google", str(acct), self.path, body))

        def push():
            if not PUSH_LOCK.acquire(blocking=False):
                raise ValueError("a push is already running")
            try:  # [team reviews] gated like Push live when the team requires approval for Ads
                return team_reviews.gated_push("ads", f"ads:{acct}", body, lambda only: core.push(
                    acct, body.get("title"), body.get("why"), only), "Sent to Google Ads Editor", kind="send_to_editor")
            finally:
                PUSH_LOCK.release()

        def live_push():
            if not PUSH_LOCK.acquire(blocking=False):
                raise ValueError("a push is already running")
            try:
                # [team reviews] only approved items (when the team requires it) / only mine; why note; feed event
                return _after_live(acct, team_reviews.gated_push("ads", f"ads:{acct}", body, lambda only: live.push(
                    acct, bool(body.get("enable_new")), bool(body.get("accept_spend")), bool(body.get("accept_permanent")), only),
                    "Pushed live to Google Ads"))
            finally:
                PUSH_LOCK.release()

        def video_upload():
            # the user's Upload button only (never Push live, never MCP): one draft item, gated like a push
            if not PUSH_LOCK.acquire(blocking=False):
                raise ValueError("a push or upload is already running")
            try:
                return team_reviews.single_action("ads", f"ads:{acct}", str(body["id"]), body, "Uploaded a video to YouTube",
                                                  lambda: youtube_upload.upload(acct, body["id"], body))
            finally:
                PUSH_LOCK.release()

        routes = {
            "/api/videos/refresh": lambda: demandgen.library(acct, refresh=True),
            "/api/videos/upload": video_upload,
            "/api/live/preview": lambda: team_reviews.gated_preview("ads", f"ads:{acct}", body, lambda only: live.preview(
                acct, bool(body.get("enable_new")), only=only)),
            "/api/live/push": live_push,
            "/api/live/undo": lambda: _after_live(acct, live.undo(acct, body["push_id"], bool(body.get("accept_spend")))),
            "/api/google/refresh": lambda: _then(gapi.refresh(acct, body.get("days"), body.get("start"), body.get("end")),
                                                 lambda: _alerts_after("google", acct)),
            "/api/draft/add": lambda: core.add(acct, body["changes"], body.get("by", "you"), body.get("note")),
            "/api/draft/remove": lambda: {"removed": core.remove(acct, body["ids"])},
            "/api/draft/clear": lambda: {"removed": core.clear(acct)},
            "/api/validate": lambda: core.validate(acct),
            "/api/push": push,
        }
        if self.path in routes:
            return self._run(routes[self.path], body)
        self._send(404, {"error": "not found"})

    def _team_post(self, body):
        if self.path.startswith("/api/team/reviews/"):  # [team reviews]
            return self._run(lambda: team_reviews.post_route(self.path, body))
        if self.path.startswith("/api/team/live/"):  # [team live]
            return self._run(lambda: team_live.post(self.path, body))
        if self.path.startswith("/api/team/notify/"):  # [team notify]
            return self._run(lambda: team_notify.post(self.path, body))
        def changeset():
            act = body.get("action") or "set"
            if act == "rename":
                return team.changeset_rename(body.get("id"), body.get("name"))
            if act == "set":
                return team.changeset_set(body.get("id"), body.get("name"))
            raise ValueError("action must be set or rename")

        routes = {
            "/api/team/join": lambda: team.join(body.get("link"), body.get("server"), body.get("invite")),
            "/api/team/leave": team.leave,
            "/api/team/sync": team.sync,
            "/api/team/resolve": lambda: team.resolve(body["coll"], body["id"], body["field"], body["choice"], body.get("value")),
            "/api/team/changeset": changeset,
            "/api/team/settings": lambda: team.settings(body.get("auto_sync")),
        }
        if self.path in routes:
            return self._run(routes[self.path])
        self._send(404, {"error": "not found"})

    def _settings_post(self, body):
        def save_view():
            s = meta.settings()
            v = {k: body.get(k) for k in ("name", "channel", "kind", "cols", "filter", "sort")}
            if not (v["name"] or "").strip() or not v["kind"] or not v["cols"]:
                raise ValueError("a view needs a name, a type and columns")
            v["name"] = v["name"].strip()
            s["views"] = [x for x in s["views"] if not (x["name"] == v["name"] and x["channel"] == v["channel"] and x["kind"] == v["kind"])] + [v]
            meta.save_settings(s)
            return v

        def del_view():
            s = meta.settings()
            s["views"] = [x for x in s["views"] if not (x["name"] == body.get("name") and x["channel"] == body.get("channel") and x["kind"] == body.get("kind"))]
            meta.save_settings(s)
            return {"ok": True}

        routes = {
            "/api/settings/meta/add": lambda: meta.add_account(body["act"], body.get("name")),
            "/api/settings/meta/remove": lambda: meta.remove_account(body["act"]),
            "/api/settings/meta/rename": lambda: meta.rename_account(body["act"], body.get("name", "")),
            "/api/settings/meta/visible": meta.visible_accounts,
            "/api/settings/google/test": lambda: google_test(body["acct"]),
            "/api/settings/google/source": lambda: gapi.set_source(core.resolve(body["acct"]), body["source"]),
            "/api/settings/view/save": save_view,
            "/api/settings/view/delete": del_view,
            "/api/settings/currency": lambda: set_display_currency(body.get("currency")),
            "/api/settings/fx/refresh": lambda: {**fx.info(force=True), "display_currency": display_currency()},
            "/api/settings/scheduler": lambda: scheduler.set_enabled(body["name"], bool(body.get("enabled"))),
            "/api/settings/data_policy": lambda: datapolicy.set_mode(body.get("mode")),
            "/api/settings/health/check": lambda: {"summary": health.summary(health.check_all(save=True)), **(health.cached() or {})},
        }
        if self.path in routes:
            return self._run(routes[self.path])
        self._send(404, {"error": "not found"})

    def _meta_post(self, body):
        try:
            meta.use(body.get("acct"))
        except ValueError as ex:
            return self._send(400, {"error": str(ex)})
        if body.get("background") is True and self.path in ("/api/live/preview", "/api/live/push"):
            return self._send(*live_job("meta", str(body.get("acct") or meta.KEY), self.path, body))

        def live_push():
            if not PUSH_LOCK.acquire(blocking=False):
                raise ValueError("a push is already running")
            try:
                return _meta_after(team_reviews.gated_push("ads", f"ads:{meta.acct()}", body, lambda only: meta.push(  # [team reviews]
                    bool(body.get("enable_new")), bool(body.get("accept_spend")), bool(body.get("accept_permanent")), only), "Pushed live to Meta"))
            finally:
                PUSH_LOCK.release()

        def no_editor():
            raise ValueError("Meta has no Editor: use Push live")

        routes = {
            "/api/live/preview": lambda: team_reviews.gated_preview("ads", f"ads:{meta.acct()}", body,
                                                                   lambda only: meta.preview(bool(body.get("enable_new")), only=only)),
            "/api/live/push": live_push,
            "/api/live/undo": lambda: _meta_after(meta.undo(body["push_id"], bool(body.get("accept_spend")))),
            "/api/draft/add": lambda: meta.add(body["changes"], body.get("by", "you"), body.get("note")),
            "/api/draft/remove": lambda: {"removed": core.remove(meta.acct(), body["ids"])},
            "/api/draft/clear": lambda: {"removed": core.clear(meta.acct())},
            "/api/validate": lambda: meta.validate(),
            "/api/meta/refresh": lambda: _then({"fetched_at": meta.refresh_account()["fetched_at"]},
                                               lambda: _alerts_after("meta", meta.acct())),
            "/api/meta/draft_preview": lambda: meta.draft_preview(body.get("ad_id"), body.get("placement", "facebook"),
                                                                  body.get("overrides"), body.get("draft_id")),
            "/api/meta/media": lambda: meta.store_media(body.get("filename"), body.get("data") or ""),
            # [meta tests] drafts only; the tests themselves go to Meta with Push live (gated like every Meta change)
            "/api/meta/tests/add": lambda: meta_tests.add(body.get("mode"), body.get("test") or {}, body.get("by", "you"), body.get("note")),
            "/api/meta/tests/refresh": lambda: (meta_tests.results(body["id"], refresh=True) if body.get("id")
                                                else meta_tests.studies(refresh=True)),
            "/api/push": no_editor,
        }
        if self.path in routes:
            return self._run(routes[self.path], body)
        self._send(404, {"error": "not found"})


def main():
    p = argparse.ArgumentParser(description="Marketing Studio")
    p.add_argument("--port", type=int, default=4830)
    p.add_argument("--no-open", action="store_true")
    a = p.parse_args()
    try:  # once per install: an older install keeps its built-in copy rules, a new one starts with none
        import team_settings  # noqa: PLC0415
        team_settings.first_run()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    if datapolicy.install_call_log():
        print("STUDIO_CALL_LOG: counting outgoing calls at /api/data/calls")
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    # SoMe: Studio's own scheduler for Instagram/LinkedIn posts the user scheduled. The thread only publishes when the user
    # has turned "Let Studio on this Mac publish scheduled posts" on in SoMe settings (off by default).
    so = areas.AREAS.get("social")
    if so and hasattr(so, "start_scheduler"):
        try:
            so.start_scheduler()
        except Exception:  # noqa: BLE001 - the studio must start even if SoMe can't
            traceback.print_exc()
    try:  # alerts: hourly and daily checks, held while Refresh data is manual (then: Check now, or after a Refresh)
        alerts.register_jobs()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    try:  # staged video copies older than a week that no draft item points at (youtube_upload.sweep)
        youtube_upload.sweep()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    try:  # Studio's background jobs (scheduler.py): one thread, only here (never on import)
        scheduler.start()
    except Exception:  # noqa: BLE001 - the studio must start even if the scheduler can't
        traceback.print_exc()
    try:
        team.start_listener()  # live updates from the team server (no-op when not in a team)
    except Exception:  # noqa: BLE001 - the studio must start even if the team server can't be reached
        traceback.print_exc()
    updater.start_background_check()  # [mac-app updater] daily check; no-op when not inside the .app
    url = f"http://localhost:{a.port}"
    print(f"Marketing Studio on {url}  (Ctrl+C to stop)")
    if not a.no_open:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
