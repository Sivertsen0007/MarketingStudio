"""SoMe story sets (format "story", link sticker, Meta Business Suite). Plain unittest, from the engine folder:
python3 tests/test_social_story.py
Nothing goes to Meta: Send to Business Suite and the MCP story tools only change Studio's own files, and every test
here checks that no publisher, no Meta read and no network call was made.
"""
import os as _os, tempfile as _tf
_os.environ.setdefault("MSTUDIO_HOME", _tf.mkdtemp(prefix="mstudio-test-"))
_os.environ["MSTUDIO_KEYCHAIN"] = "0"

import datetime as dt
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
TMP = tempfile.mkdtemp(prefix="social-story-test-")
os.environ["SOCIAL_DIR"] = TMP
os.environ["STUDIO_DATA_DIR"] = tempfile.mkdtemp(prefix="social-story-dp-")
os.environ["SOCIAL_FAKE_PUBLISH"] = "1"
os.environ["SOCIAL_TZ"] = "Europe/London"

from areas import _social_checks as checks  # noqa: E402
from areas import _social_publish as pub  # noqa: E402
from areas import _social_store as store  # noqa: E402
from areas import social  # noqa: E402
import mcp_server  # noqa: E402


def png(w, h):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x02\x00\x00\x00" + b"\x00" * 20


def jpg(w, h):
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, h, w, 3) + b"\x00" * 9
    return b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9 + sof + b"\xff\xd9"


def write(name, data):
    p = Path(TMP) / name
    p.write_bytes(data)
    return p


def fresh():
    for f in ("social_draft.json", "social_queue.json", "social_settings.json"):
        (Path(TMP) / f).unlink(missing_ok=True)
    social._fakes.clear()
    pub.FakePublisher.live.clear()


VERT = {"kind": "image", "ext": "jpg", "size": 1000, "width": 1080, "height": 1920}
LINK = {"frame": None, "url": "https://www.masterliveaboards.com/red-sea/", "text": "Book now", "x": 0.5, "y": 0.7}


def later(**kw):
    return store.iso(store.now() + dt.timedelta(**kw))


def story(**kw):
    return {**store.blank(), "format": "story", "channels": ["instagram", "facebook"], "when": later(hours=3),
            "media": [{"media_id": "f1", "kind": "image"}, {"media_id": "f2", "kind": "image"}], "story_link": dict(LINK), **kw}


def run(p, facts=None, now=None):
    return checks.check_post(p, store.caption_for, [VERT] * len(p["media"]) if facts is None else facts, None, now=now)


class StoreClean(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_story_link_cleaned(self):
        c = store.clean({"format": "story", "story_link": {"frame": "last", "url": " https://x.com/a ", "text": " Hi ", "x": 1.7, "y": "-2"}})
        self.assertEqual(c["format"], "story")
        self.assertEqual(c["story_link"], {"frame": None, "url": "https://x.com/a", "text": "Hi", "x": 1.0, "y": 0.0})
        self.assertEqual(store.clean({"story_link": {"frame": "2", "url": "https://x.com", "x": "bad"}})["story_link"],
                         {"frame": 2, "url": "https://x.com", "text": "", "x": 0.5, "y": 0.5})
        self.assertIsNone(store.clean({"story_link": {"url": "", "text": ""}})["story_link"])
        self.assertIsNone(store.clean({"story_link": "nonsense"})["story_link"])
        kept = store.clean({"story_link": {"x": 0.3, "y": 0.6}})["story_link"]  # a position alone (dragged before typing the URL)
        self.assertEqual((kept["x"], kept["y"], kept["url"]), (0.3, 0.6, ""))
        long = store.clean({"story_link": {"url": "https://x.com", "text": "a" * 40}})["story_link"]
        self.assertEqual(len(long["text"]), 40)  # kept as typed: the check says it is too long

    def test_formats_and_blank(self):
        self.assertIsNone(store.blank()["story_link"])
        self.assertEqual(store.clean({"format": "bogus"})["format"], "text")
        for f in ("text", "image", "carousel", "video", "reel", "story"):
            self.assertEqual(store.clean({"format": f})["format"], f)
        # existing posts: media without format still infer it, no story_link appears
        c = store.clean({"media": [{"media_id": "a"}, {"media_id": "b"}]})
        self.assertEqual(c["format"], "carousel")
        self.assertNotIn("story_link", c)

    def test_save_story_and_link_frame(self):
        p = store.save({"format": "story", "channels": ["instagram"], "media": [{"media_id": "a"}, {"media_id": "b"}, {"media_id": "c"}],
                        "story_link": {"url": "https://x.com"}})
        self.assertEqual(store.link_frame(p), 2)  # default: the last frame
        p = store.save({"id": p["id"], "story_link": {"url": "https://x.com", "frame": 0}})
        self.assertEqual(store.link_frame(p), 0)
        self.assertEqual(store.status(p), "draft")

    def test_status_with_business_suite_states(self):
        p = story()
        for res, want in (({"instagram": {"status": "bs_pending"}, "facebook": {"status": "bs_pending"}}, "bs_pending"),
                          ({"instagram": {"status": "bs_scheduled"}, "facebook": {"status": "bs_scheduled"}}, "bs_scheduled"),
                          ({"instagram": {"status": "bs_scheduled"}, "facebook": {"status": "bs_pending"}}, "bs_pending"),
                          ({"instagram": {"status": "bs_failed"}, "facebook": {"status": "bs_pending"}}, "bs_failed"),
                          ({"instagram": {"status": "cancelled"}}, "draft")):
            self.assertEqual(store.status({**p, "results": res}), want, res)
        self.assertTrue(store.edit_block({**p, "results": {"instagram": {"status": "bs_pending"}}}))
        self.assertFalse(store.edit_block({**p, "results": {"instagram": {"status": "bs_failed"}}}))


class StoryChecks(unittest.TestCase):
    def test_good_story_passes(self):
        r = run(story())
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["warnings"], [])

    def test_frame_count(self):
        r = run(story(media=[]), facts=[])
        self.assertTrue(any("1 to 10 frames (now 0)" in x for x in r["problems"]))
        many = [{"media_id": str(i)} for i in range(11)]
        self.assertTrue(any("now 11" in x for x in run(story(media=many))["problems"]))
        self.assertTrue(any("now 11" in x for x in checks.check_post(story(media=many), store.caption_for, None)["problems"]))

    def test_vertical_frames(self):
        sq = {**VERT, "width": 1080, "height": 1080}
        r = run(story(), facts=[VERT, sq])
        self.assertTrue(any("Story frame 2: 1080x1080 is not vertical" in x for x in r["problems"]))
        r = run(story(), facts=[VERT, {**VERT, "height": 1350}])  # 4:5 is wider than 0.65: not a story
        self.assertFalse(r["ok"])
        r = run(story(), facts=[VERT, {**VERT, "height": 1700}])  # vertical, not quite 9:16: a warning only
        self.assertTrue(r["ok"], r)
        self.assertTrue(any("not 9:16" in x for x in r["warnings"]))
        r = run(story(), facts=[VERT, {**VERT, "ext": "gif"}])
        self.assertTrue(any("JPG or PNG" in x for x in r["problems"]))
        self.assertTrue(run(story(), facts=[VERT, {**VERT, "ext": "png"}])["ok"])

    def test_video_limits(self):
        v = {"kind": "video", "ext": "mp4", "size": 5 * 1048576, "width": 1080, "height": 1920, "seconds": 15}
        self.assertTrue(run(story(), facts=[VERT, v])["ok"])
        for bad, why in (({"seconds": 2}, "3 to 60 s"), ({"seconds": 61}, "3 to 60 s"), ({"size": 101 * 1048576}, "100 MB"),
                         ({"width": 1920, "height": 1080}, "not vertical")):
            r = run(story(), facts=[VERT, {**v, **bad}])
            self.assertTrue(any(why in x for x in r["problems"]), (bad, r["problems"]))

    def test_link_sticker(self):
        for lk, why in (({"url": "http://example.com"}, "https://"), ({"url": "https://"}, "https://"), ({"url": ""}, "add the URL"),
                        ({"text": "x" * 26}, "26 characters"), ({"x": 0.02}, "off the side"), ({"y": 0.96}, "reply bar"),
                        ({"y": 0.05}, "progress bar"), ({"x": 0.97}, "off the side"), ({"frame": 5}, "frame 6 does not exist")):
            r = run(story(story_link={**LINK, **lk}))
            self.assertTrue(any(why in x for x in r["problems"]), (lk, r["problems"]))
        self.assertTrue(run(story(story_link={**LINK, "text": "x" * 25, "x": 0.06, "y": 0.84}))["ok"])
        for lk, why in (({"y": 0.9}, "reply bar"), ({"y": 0.94}, "reply bar"), ({"y": 0.1}, "progress bar"), ({"x": 0.05}, "edge")):
            r = run(story(story_link={**LINK, **lk}))  # between the limits: a warning only, never a problem
            self.assertTrue(r["ok"], (lk, r["problems"]))
            self.assertTrue(any(why in x for x in r["warnings"]), (lk, r["warnings"]))
        self.assertTrue(run(story(story_link={**LINK, "x": 0.04, "y": 0.08}))["ok"])
        r = run(story(story_link=None))
        self.assertTrue(r["ok"])
        self.assertTrue(any("no link sticker" in x for x in r["warnings"]))
        r = checks.check_post(story(), store.caption_for, [VERT, VERT], lambda u: f"link {u} answers 404")
        self.assertTrue(any("404" in x for x in r["problems"]))
        import re
        with mock.patch.object(checks, "_rules", return_value=[("block", re.compile("guarantee", re.I), "no promises")]):
            r = run(story(story_link={**LINK, "text": "Guaranteed mantas"}))  # copy rules apply to the sticker text too
        self.assertIn("Story link sticker text: no promises", r["problems"])

    def test_schedule_window(self):
        now = store.now()
        for when, ok in ((None, False), (now + dt.timedelta(minutes=10), False), (now + dt.timedelta(minutes=25), True),
                         (now + dt.timedelta(days=28), True), (now + dt.timedelta(days=30), False)):
            route, pr = checks.story_schedule_route(when, now)
            self.assertEqual(route == "business_suite", ok, when)
            self.assertEqual(not pr, ok)
        r = run(story(when=store.iso(now + dt.timedelta(minutes=10))), now=now)
        self.assertTrue(any("at least 20 minutes" in x for x in r["problems"]))
        r = run(story(when=store.iso(now + dt.timedelta(days=30))), now=now)
        self.assertTrue(any("29 days" in x for x in r["problems"]))
        r = run(story(when=""), now=now)
        self.assertTrue(any("pick a planned date" in x for x in r["problems"]))
        r = run(story(when=store.iso(now + dt.timedelta(minutes=40))), now=now)
        self.assertTrue(r["ok"])
        self.assertTrue(any("less than an hour" in x for x in r["warnings"]))

    def test_channels(self):
        r = run(story(channels=["instagram", "linkedin"]))
        self.assertTrue(any("LinkedIn has no stories" in x for x in r["problems"]))
        self.assertFalse(run(story(channels=[]))["ok"])
        self.assertTrue(run(story(channels=["facebook"]))["ok"])

    def test_caption_ignored(self):
        self.assertTrue(run(story(caption="Bahamas \u2014 guaranteed"))["ok"])  # no caption goes out on a story

    def test_posts_unchanged(self):
        p = {**store.blank(), "channels": ["facebook"], "caption": "Seven nights in the Red Sea."}
        self.assertTrue(checks.check_post(p, store.caption_for, [], None)["ok"])


class SendToBusinessSuite(unittest.TestCase):
    """The user's button: checks, then bs_pending. No publisher, no Meta call, no network."""

    def setUp(self):
        fresh()
        self.img = write("frame.jpg", jpg(1080, 1920))
        self.patches = [mock.patch.object(social, "media_lookup", lambda mid: (self.img, "jpg", "image")),
                        mock.patch.object(social, "link_check", lambda u: ""),
                        mock.patch.object(social, "_sm", side_effect=AssertionError("Meta must not be called")),
                        mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network"))]
        for x in self.patches:
            x.start()

    def tearDown(self):
        for x in self.patches:
            x.stop()

    def new(self, **kw):
        f = {"format": "story", "channels": ["instagram", "facebook"], "when": later(hours=3), "title": "Red Sea story",
             "media": [{"media_id": "f1", "kind": "image"}, {"media_id": "f2", "kind": "image"}], "story_link": dict(LINK)}
        return store.save({**f, **kw})

    def assert_nothing_sent(self):
        self.assertFalse(social._fakes)  # no publisher was even made
        self.assertEqual(pub.FakePublisher.live, [])
        self.assertEqual(store.queue(), [])  # nothing in Studio's publishing queue either

    def test_needs_press(self):
        p = self.new()
        with self.assertRaises(PermissionError):
            social.send_to_bs({"id": p["id"]})

    def test_send_marks_pending(self):
        p = self.new()
        r = social.send_to_bs({"id": p["id"], "pressed": "user"})
        self.assertTrue(r["ok"], r)
        for ch in ("instagram", "facebook"):
            res = r["post"]["results"][ch]
            self.assertEqual((res["status"], res["via"]), ("bs_pending", "business_suite"))
            self.assertEqual(store.parse_when(res["scheduled_for"]), store.parse_when(p["when"]))
        self.assertEqual(r["post"]["status"], "bs_pending")
        self.assertIn("Nothing was posted", r["message"])
        self.assert_nothing_sent()
        with self.assertRaises(ValueError):  # locked while it waits
            social.save({"id": p["id"], "post": {"title": "changed"}})
        with self.assertRaises(ValueError):
            social.move({"id": p["id"], "when": later(hours=5)})
        r2 = social.send_to_bs({"id": p["id"], "pressed": "user"})  # nothing left to send
        self.assertFalse(r2["ok"])

    def test_problems_block_and_change_nothing(self):
        for kw in ({"when": later(minutes=5)}, {"when": later(days=40)}, {"channels": ["instagram", "linkedin"]},
                   {"story_link": {**LINK, "url": "http://x.com"}}, {"story_link": {**LINK, "y": 0.97}}, {"media": []}):
            fresh()
            p = self.new(**kw)
            r = social.send_to_bs({"id": p["id"], "pressed": "user"})
            self.assertFalse(r["ok"], kw)
            self.assertTrue(r["problems"], kw)
            self.assertEqual(store.get(p["id"])["results"], {}, kw)
        self.assert_nothing_sent()

    def test_only_stories(self):
        p = store.save({"caption": "A post", "channels": ["facebook"]})
        with self.assertRaises(ValueError):
            social.send_to_bs({"id": p["id"], "pressed": "user"})
        s = self.new()
        for fn in (social.post_now, social.schedule):
            with self.assertRaises(ValueError) as e:
                fn({"id": s["id"], "pressed": "user"})
            self.assertIn("Business Suite", str(e.exception))
        with self.assertRaises(ValueError):
            social.schedule_preview({"id": s["id"]})
        self.assert_nothing_sent()

    def test_approval_needed(self):
        p = self.new(approval="needed")
        r = social.send_to_bs({"id": p["id"], "pressed": "user"})
        self.assertTrue(r.get("needs_approval"))
        self.assertEqual(store.get(p["id"])["results"], {})

    def test_approve_and_take_back(self):
        p = self.new()
        with self.assertRaises(PermissionError):
            social.approve({"id": p["id"]})
        v = social.approve({"id": p["id"], "pressed": "user"})
        self.assertEqual((v["approval"], v["approved_by"], v["status"]), ("approved", "you", "draft"))
        self.assertFalse(social.approval_needed(store.get(p["id"])))
        with self.assertRaises(PermissionError):
            social.unapprove({"id": p["id"]})
        v = social.unapprove({"id": p["id"], "pressed": "user"})
        self.assertEqual(v["approval"], "needed")
        self.assertNotIn("approved_by", v)
        self.assertTrue(social.send_to_bs({"id": p["id"], "pressed": "user"}).get("needs_approval"))
        social.approve({"id": p["id"], "pressed": "user"})
        self.assertTrue(social.send_to_bs({"id": p["id"], "pressed": "user"})["ok"])
        with self.assertRaises(ValueError):  # waiting for Business Suite: too late to take it back
            social.unapprove({"id": p["id"], "pressed": "user"})
        self.assertEqual(store.get(p["id"])["approval"], "approved")
        self.assert_nothing_sent()

    def test_story_link_saved_alone(self):  # the Stories view saves only story_link (drag, sticker text, URL)
        p = self.new(title="Keep me")
        v = social.save({"id": p["id"], "post": {"story_link": {**LINK, "x": 0.31, "y": 0.62, "text": "Go"}}, "by": "you"})
        self.assertEqual((v["story_link"]["x"], v["story_link"]["y"], v["story_link"]["text"]), (0.31, 0.62, "Go"))
        self.assertEqual((v["title"], len(v["media"]), v["format"]), ("Keep me", 2, "story"))

    def test_near_reply_bar_still_sends(self):  # a warning never blocks Send to Business Suite
        p = self.new(story_link={**LINK, "y": 0.9})
        r = social.send_to_bs({"id": p["id"], "pressed": "user"})
        self.assertTrue(r["ok"], r)
        self.assertTrue(any("reply bar" in x for x in r["warnings"]))

    def test_one_channel(self):
        p = self.new()
        r = social.send_to_bs({"id": p["id"], "pressed": "user", "channels": ["instagram"]})
        self.assertEqual(set(r["results"]), {"instagram"})
        r = social.send_to_bs({"id": p["id"], "pressed": "user", "channels": ["facebook"]})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["post"]["status"], "bs_pending")

    def test_cancel_back_to_draft_and_send_again(self):
        p = self.new()
        social.send_to_bs({"id": p["id"], "pressed": "user"})
        with self.assertRaises(PermissionError):
            social.cancel({"id": p["id"]})
        r = social.cancel({"id": p["id"], "pressed": "user"})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["post"]["status"], "draft")
        self.assertEqual({c: x["status"] for c, x in r["post"]["results"].items()}, {"instagram": "cancelled", "facebook": "cancelled"})
        social.save({"id": p["id"], "post": {"title": "Editable again"}})
        r = social.send_to_bs({"id": p["id"], "pressed": "user"})
        self.assertTrue(r["ok"], r)
        self.assert_nothing_sent()

    def test_scheduled_in_bs_is_history(self):
        p = self.new()
        social.send_to_bs({"id": p["id"], "pressed": "user"})
        social.story_mark({"id": p["id"], "status": "bs_scheduled"})
        with self.assertRaises(ValueError):
            social.cancel({"id": p["id"], "pressed": "user"})
        with self.assertRaises(ValueError):
            social.save({"id": p["id"], "post": {"title": "x"}})
        with self.assertRaises(ValueError):
            store.remove(p["id"])
        st = store.update(p["id"], lambda x: x.__setitem__("when", store.iso(store.now() - dt.timedelta(hours=1))))
        self.assertEqual(store.status(st), "bs_scheduled")
        self.assertFalse(any("20 minutes" in x for x in social.check(st)["problems"]))  # its time passing is no problem now

    def test_calendar_and_feed(self):
        p = self.new()
        social.send_to_bs({"id": p["id"], "pressed": "user"})
        t = store.parse_when(p["when"])
        ev = social.calendar_events(store.posts(), [], [], t - dt.timedelta(days=1), t + dt.timedelta(days=1))["events"]
        self.assertEqual({(e["channel"], e["status"], e["format"]) for e in ev},
                         {("instagram", "bs_pending", "story"), ("facebook", "bs_pending", "story")})
        nameless = self.new(title="")
        ev = social.calendar_events([nameless], [], [], t - dt.timedelta(days=1), t + dt.timedelta(days=1))["events"]
        self.assertEqual(ev[0]["title"], "Story set (2 frames)")
        with mock.patch.object(social, "_published", return_value={"posts": [], "scheduled": [], "errors": []}):
            self.assertEqual(social.get_feed({})["items"], [])  # stories are not grid posts


class McpStoryTools(unittest.TestCase):
    """social_add_draft with frames, social_story_queue, social_story_mark: through mcp_server.call, as Claude calls them."""

    def setUp(self):
        fresh()
        self.f1 = write("s1.jpg", jpg(1080, 1920))
        self.f2 = write("s2.png", png(1080, 1920))
        self.patches = [mock.patch.object(social, "link_check", lambda u: ""),
                        mock.patch.object(social, "_sm", side_effect=AssertionError("Meta must not be called")),
                        mock.patch.object(social, "publishers", side_effect=AssertionError("no publisher")),
                        mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network"))]
        for x in self.patches:
            x.start()

    def tearDown(self):
        for x in self.patches:
            x.stop()

    def add(self, **kw):
        ch = {"title": "Komodo story", "format": "story", "frames": [str(self.f1), str(self.f2)], "when": later(hours=4),
              "story_link": {"url": "https://www.masterliveaboards.com/komodo/", "text": "See trips", "x": 0.5, "y": 0.75}, **kw}
        return mcp_server.call("social_add_draft", {"change": ch})

    def test_tools_listed(self):
        names = {t["name"] for t in mcp_server.TOOLS}
        self.assertTrue({"social_story_queue", "social_story_mark", "social_add_draft"} <= names)
        readme = (HERE.parent / "README.md").read_text()
        for n in ("social_story_queue", "social_story_mark"):
            self.assertIn(f"`{n}`", readme)
        self.assertTrue((HERE.parent / "docs" / "business-suite-stories.md").is_file())

    def test_add_draft_with_frames(self):
        r = self.add()
        p = store.get(r["id"])
        self.assertEqual(p["format"], "story")
        self.assertEqual(p["channels"], ["facebook", "instagram"])
        self.assertEqual([m["kind"] for m in p["media"]], ["image", "image"])
        self.assertEqual(p["story_link"]["text"], "See trips")
        self.assertTrue(r["check"]["ok"], r["check"])
        self.assertEqual(r["status"], "draft")
        with self.assertRaises(ValueError):
            mcp_server.call("social_add_draft", {"change": {"format": "story", "frames": ["/no/such/file.jpg"]}})
        with self.assertRaises(ValueError):
            mcp_server.call("social_add_draft", {"change": {"format": "story", "frames": ["notes.txt"]}})
        listed = {x["id"]: x for x in mcp_server.call("social_list_drafts", {})}
        self.assertEqual(listed[r["id"]]["frames"], 2)
        self.assertEqual(listed[r["id"]]["format"], "story")

    def test_queue_only_pending(self):
        r = self.add()
        self.assertEqual(mcp_server.call("social_story_queue", {})["stories"], [])  # a draft is not queued
        social.send_to_bs({"id": r["id"], "pressed": "user"})
        q = mcp_server.call("social_story_queue", {})["stories"]
        self.assertEqual(len(q), 1)
        s = q[0]
        self.assertEqual((s["id"], s["title"], sorted(s["channels"])), (r["id"], "Komodo story", ["facebook", "instagram"]))
        self.assertEqual(s["time_zone"], "Europe/London")
        self.assertRegex(s["planned"], r"[+-]\d\d:\d\d$")
        self.assertRegex(s["planned_local"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        self.assertEqual(len(s["frames"]), 2)
        for fr in s["frames"]:
            self.assertTrue(os.path.isabs(fr["path"]) and Path(fr["path"]).is_file(), fr)
        self.assertEqual(Path(s["frames"][0]["path"]).read_bytes(), self.f1.read_bytes())  # in order
        self.assertEqual(s["story_link"]["frame"], 1)
        self.assertEqual(s["story_link"]["frame_number"], 2)
        self.assertEqual(s["story_link"]["pixel"], {"x": 540, "y": 1440, "frame_size": "1080x1920"})
        self.assertEqual(s["story_link"]["url"], "https://www.masterliveaboards.com/komodo/")

    def test_mark(self):
        r = self.add()
        with self.assertRaises(ValueError):  # a draft can't be marked
            mcp_server.call("social_story_mark", {"id": r["id"], "status": "bs_scheduled"})
        social.send_to_bs({"id": r["id"], "pressed": "user"})
        with self.assertRaises(ValueError):
            mcp_server.call("social_story_mark", {"id": r["id"], "status": "published"})
        with self.assertRaises(ValueError):
            mcp_server.call("social_story_mark", {"id": r["id"], "status": "bs_failed"})  # needs the error in note
        with self.assertRaises(ValueError):
            mcp_server.call("social_story_mark", {"id": r["id"], "channel": "linkedin", "status": "bs_scheduled"})
        m = mcp_server.call("social_story_mark", {"id": r["id"], "channel": "instagram", "status": "bs_scheduled",
                                                  "note": "3 frames under Scheduled", "screenshot": "/tmp/shot.png"})
        self.assertEqual(m["channels"], ["instagram"])
        p = store.get(r["id"])
        self.assertEqual(p["results"]["instagram"]["status"], "bs_scheduled")
        self.assertEqual(p["results"]["instagram"]["note"], "3 frames under Scheduled")
        self.assertEqual(p["results"]["instagram"]["screenshot"], "/tmp/shot.png")
        self.assertEqual(p["results"]["facebook"]["status"], "bs_pending")
        with self.assertRaises(ValueError):  # not pending any more
            mcp_server.call("social_story_mark", {"id": r["id"], "channel": "instagram", "status": "bs_failed", "note": "x"})
        m = mcp_server.call("social_story_mark", {"id": r["id"], "status": "bs_failed", "note": "Schedule button stayed grey"})
        self.assertEqual(m["channels"], ["facebook"])
        p = store.get(r["id"])
        self.assertEqual(p["results"]["facebook"]["error"], "Schedule button stayed grey")
        self.assertEqual(store.status(p), "bs_failed")
        self.assertEqual(mcp_server.call("social_story_queue", {})["stories"], [])
        with self.assertRaises(ValueError):  # nothing pending: "all" can't mark anything
            mcp_server.call("social_story_mark", {"id": r["id"], "status": "bs_scheduled"})
        # bs_failed: the user can send it again (only the failed channel is open)
        again = social.send_to_bs({"id": r["id"], "pressed": "user"})
        self.assertTrue(again["ok"], again)
        self.assertEqual(set(again["results"]), {"facebook"})

    def test_mark_never_touches_other_posts(self):
        post = store.save({"caption": "A normal post", "channels": ["facebook"]})
        store.update(post["id"], lambda x: x["results"].__setitem__("facebook", {"status": "scheduled", "via": "meta"}))
        with self.assertRaises(ValueError):
            mcp_server.call("social_story_mark", {"id": post["id"], "status": "bs_scheduled"})
        self.assertEqual(store.get(post["id"])["results"]["facebook"]["status"], "scheduled")
        with self.assertRaises(ValueError):
            mcp_server.call("social_story_mark", {"id": "nope", "status": "bs_scheduled"})

    def test_no_live_tool(self):
        names = {t["name"] for t in mcp_server.TOOLS}
        self.assertNotIn("social_send_to_bs", names)
        self.assertFalse(any("send_to_bs" in n for n in names))


if __name__ == "__main__":
    unittest.main()
