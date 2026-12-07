"""Feedback inbox (feedback.py, server routes, MCP tools). Run from the engine folder:
    python3 tests/test_feedback.py
Offline, in a temp data folder.
"""
import os as _os, tempfile as _tf
_os.environ.setdefault("MSTUDIO_HOME", _tf.mkdtemp(prefix="mstudio-test-"))
_os.environ["MSTUDIO_KEYCHAIN"] = "0"
import base64
import http.client
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import datapolicy  # noqa: E402
import feedback  # noqa: E402

PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fb-"))
        p = mock.patch.object(datapolicy, "DIR", self.tmp)
        p.start()
        self.addCleanup(p.stop)


class FeedbackUnit(Base):
    def test_add_list_update_cycle(self):
        it = feedback.add({"kind": "bug", "title": "  Push hangs  ", "text": "steps", "area": "ads", "account": "ML",
                           "context": {"recent_errors": ["x"], "nested": {"no": 1}}, "screenshots": [PNG]})
        self.assertEqual(it["title"], "Push hangs")
        self.assertEqual(it["status"], "new")
        self.assertEqual(it["context"], {"recent_errors": ["x"]}, "nested objects are dropped")
        self.assertEqual(len(it["files"]), 1)
        self.assertTrue((self.tmp / feedback.FILES_DIR / it["files"][0]).is_file())
        lst = feedback.listing()
        self.assertEqual([x["id"] for x in lst["items"]], [it["id"]])
        self.assertEqual(lst["items"][0]["screenshots"], 1)
        u = feedback.update(it["id"], "done", "Fixed: push no longer waits", "0.2.6")
        self.assertEqual((u["status"], u["done_in"], u["log"][-1]["by"]), ("done", "0.2.6", "claude"))
        self.assertEqual(feedback.listing(open_only=True)["items"], [])
        self.assertEqual(feedback.counts()["done"], 1)
        g = feedback.get(it["id"])
        self.assertTrue(g["screenshot_paths"][0].endswith(it["files"][0]))

    def test_validation(self):
        with self.assertRaises(ValueError):
            feedback.add({"kind": "rant", "title": "x"})
        with self.assertRaises(ValueError):
            feedback.add({"kind": "idea", "title": "  "})
        with self.assertRaises(ValueError):
            feedback.add({"kind": "idea", "title": "x", "screenshots": ["data:image/gif;base64,AAAA"]})
        with self.assertRaises(ValueError):
            feedback.add({"kind": "idea", "title": "x", "screenshots": [PNG] * 5})
        it = feedback.add({"kind": "idea", "title": "x"})
        with self.assertRaises(ValueError):
            feedback.update(it["id"], "shipped")
        with self.assertRaises(ValueError):
            feedback.update("fb_nope", "done")

    def test_edit_withdraw_reopen_delete(self):
        it = feedback.add({"kind": "idea", "title": "x", "screenshots": [PNG]})
        e = feedback.edit(it["id"], {"status": "wont_do", "title": "y"})
        self.assertEqual((e["status"], e["title"], e["log"][-1]["by"]), ("wont_do", "y", "you"))
        e = feedback.edit(it["id"], {"status": "done"})  # the writer can't mark their own item done
        self.assertEqual(e["status"], "wont_do")
        self.assertEqual(feedback.edit(it["id"], {"status": "new"})["status"], "new")
        f = self.tmp / feedback.FILES_DIR / it["files"][0]
        feedback.delete(it["id"])
        self.assertFalse(f.exists())
        self.assertEqual(feedback.listing(open_only=False)["items"], [])

    def test_file_path_only_own_names(self):
        it = feedback.add({"kind": "bug", "title": "x", "screenshots": [PNG]})
        self.assertIsNotNone(feedback.file_path(it["files"][0]))
        for bad in ("../feedback.json", "x.png", "fb_000000_abcdef-1.png/../../etc", None):
            self.assertIsNone(feedback.file_path(bad))

    def test_concurrent_adds_keep_every_item(self):
        ts = [threading.Thread(target=feedback.add, args=({"kind": "idea", "title": f"t{i}"},)) for i in range(20)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(feedback.listing(open_only=False)["items"]), 20)


class FeedbackMCP(Base):
    def test_tools(self):
        import mcp_server
        names = {t["name"] for t in mcp_server.TOOLS}
        self.assertTrue({"feedback_list", "feedback_get", "feedback_update"} <= names)
        it = feedback.add({"kind": "bug", "title": "x"})
        self.assertEqual(mcp_server.call("feedback_list", {})["items"][0]["id"], it["id"])
        r = mcp_server.call("feedback_update", {"id": it["id"], "status": "in_progress", "reply": "On it"})
        self.assertEqual((r["status"], r["reply"]), ("in_progress", "On it"))
        self.assertEqual(mcp_server.call("feedback_get", {"id": it["id"]})["log"][-1]["by"], "claude")
        self.assertEqual(len(mcp_server.call("feedback_list", {"status": "in_progress"})["items"]), 1)


class FeedbackHTTP(Base):
    def setUp(self):
        super().setUp()
        import server
        self.server = server
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.port = self.srv.server_address[1]
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        p = mock.patch.object(server.team_live, "after_post", lambda *a: None)
        p.start()
        self.addCleanup(p.stop)

    def call(self, method, path, body=None, press=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}"}
        data = None
        if body is not None:
            data = json.dumps(body)
            h.update({"Content-Type": "application/json", "X-Studio-Press": self.server.PRESS if press else "wrong"})
        c.request(method, path, data, h)
        r = c.getresponse()
        raw, ct = r.read(), r.getheader("Content-Type")
        c.close()
        return r.status, (json.loads(raw or b"null") if ct == "application/json" else raw), ct

    def test_routes(self):
        st, it, _ = self.call("POST", "/api/feedback/add", {"kind": "bug", "title": "x", "screenshots": [PNG]})
        self.assertEqual(st, 200, it)
        st, v, _ = self.call("GET", "/api/feedback")
        self.assertEqual((st, v["items"][0]["id"], v["counts"]["new"]), (200, it["id"], 1))
        st, raw, ct = self.call("GET", "/api/feedback/file?name=" + it["files"][0])
        self.assertEqual((st, ct), (200, "image/png"))
        self.assertTrue(raw.startswith(b"\x89PNG"))
        self.assertEqual(self.call("GET", "/api/feedback/file?name=../feedback.json")[0], 404)
        self.assertEqual(self.call("POST", "/api/feedback/add", {"kind": "bug", "title": "x"}, press=False)[0], 403)
        st, e, _ = self.call("POST", "/api/feedback/edit", {"id": it["id"], "status": "wont_do"})
        self.assertEqual(e["status"], "wont_do")
        self.assertEqual(self.call("POST", "/api/feedback/delete", {"id": it["id"]})[0], 200)
        self.assertEqual(self.call("POST", "/api/feedback/add", {"kind": "x", "title": "x"})[0], 400)

    def test_ui_wired(self):
        html = (HERE / "index.html").read_text()
        self.assertIn('<script src="/static/feedback.js"></script>', html)
        js = (HERE / "static" / "feedback.js").read_text()
        for s in ("fbBtn", "/api/feedback/add", "openFeedback", "recent_errors"):
            self.assertIn(s, js)


if __name__ == "__main__":
    unittest.main()
