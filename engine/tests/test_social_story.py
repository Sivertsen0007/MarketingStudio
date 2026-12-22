"""SoMe story sets (format "story", link sticker, Meta Business Suite). Plain unittest, from the engine folder:
python3 tests/test_social_story.py
Nothing goes to Meta: Send to Business Suite and the MCP story tools only change Studio's own files, and every test
here checks that no publisher, no Meta read and no network call was made.
"""
import os as _os, tempfile as _tf
_os.environ.setdefault("MSTUDIO_HOME", _tf.mkdtemp(prefix="mstudio-test-"))
_os.environ["MSTUDIO_KEYCHAIN"] = "0"

import datetime as dt
import json
import os
import struct
import sys
import tempfile
import time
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
    if "story_link" in kw:  # one link, as most tests need
        lk = kw.pop("story_link")
        kw["story_links"] = [lk] if lk else []
    return {**store.blank(), "format": "story", "channels": ["instagram", "facebook"], "when": later(hours=3),
            "media": [{"media_id": "f1", "kind": "image"}, {"media_id": "f2", "kind": "image"}], "story_links": [dict(LINK)], **kw}


def run(p, facts=None, now=None):
    return checks.check_post(p, store.caption_for, [VERT] * len(p["media"]) if facts is None else facts, None, now=now)


class StoreClean(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_story_link_cleaned(self):
        one = lambda v: store.clean({"story_link": v})["story_links"]  # noqa: E731 - the old single link still works
        self.assertEqual(one({"frame": "last", "url": " https://x.com/a ", "text": " Hi ", "x": 1.7, "y": "-2"}),
                         [{"frame": None, "media_id": "", "url": "https://x.com/a", "text": "Hi", "x": 1.0, "y": 0.0}])
        self.assertEqual(one({"frame": "2", "url": "https://x.com", "x": "bad"})[0]["x"], 0.5)
        self.assertEqual(one({"url": "", "text": ""}), [])
        self.assertEqual(one("nonsense"), [])
        long = one({"url": "https://x.com", "text": "a" * 40})[0]
        self.assertEqual(len(long["text"]), 40)  # kept as typed: the check says it is too long
        links = store.clean({"story_links": [{"frame": 2, "url": "https://a"}, {"frame": 0, "url": "https://b"},
                                             {"frame": 2, "url": "https://c"}, "junk", {"url": ""}]})["story_links"]
        self.assertEqual([(x["frame"], x["url"]) for x in links], [(0, "https://b"), (2, "https://c")])  # one per frame
        both = store.clean({"story_link": {"url": "https://old"}, "story_links": [{"frame": 0, "url": "https://new"}]})
        self.assertEqual([x["url"] for x in both["story_links"]], ["https://new"])

    def test_formats_and_blank(self):
        self.assertEqual(store.blank()["story_links"], [])
        self.assertEqual(store.clean({"format": "bogus"})["format"], "text")
        for f in ("text", "image", "carousel", "video", "reel", "story"):
            self.assertEqual(store.clean({"format": f})["format"], f)
        c = store.clean({"media": [{"media_id": "a"}, {"media_id": "b"}]})  # existing posts: format still inferred
        self.assertEqual(c["format"], "carousel")
        self.assertNotIn("story_links", c)

    def test_migrate_old_story_link_on_read(self):
        import draftstore
        p = store.save({"format": "story", "channels": ["instagram"], "media": [{"media_id": "a"}, {"media_id": "b"}, {"media_id": "c"}]})
        with draftstore.doc("social", store.data_dir(), default={"posts": []}) as d:  # as an older Studio wrote it
            raw = next(x for x in d["posts"] if x["id"] == p["id"])
            raw.pop("story_links", None)
            raw["story_link"] = {"frame": None, "url": "https://x.com", "text": "Go", "x": 0.5, "y": 0.8}
        got = store.get(p["id"])
        self.assertNotIn("story_link", got)
        self.assertEqual([(x["frame"], x["media_id"], x["url"]) for x in got["story_links"]], [(2, "c", "https://x.com")])
        saved = store.save({"id": p["id"], "title": "touched"})  # written back in the new shape
        self.assertEqual(saved["story_links"][0]["frame"], 2)
        self.assertNotIn("story_link", saved)

    def test_links_follow_their_frames(self):
        p = store.save({"format": "story", "channels": ["instagram"], "media": [{"media_id": m} for m in "abcd"],
                        "story_links": [{"frame": 1, "url": "https://b"}, {"frame": 3, "url": "https://d"}]})
        self.assertEqual([(x["frame"], x["media_id"]) for x in p["story_links"]], [(1, "b"), (3, "d")])
        p = store.save({"id": p["id"], "media": [{"media_id": m} for m in "dacb"]})  # frames moved
        self.assertEqual([(x["frame"], x["url"]) for x in p["story_links"]], [(0, "https://d"), (3, "https://b")])
        p = store.save({"id": p["id"], "media": [{"media_id": m} for m in "dac"]})  # frame b removed: its link goes too
        self.assertEqual([(x["frame"], x["url"]) for x in p["story_links"]], [(0, "https://d")])
        p = store.save({"id": p["id"], "story_links": p["story_links"] + [{"frame": 2, "url": "https://c"}]})  # add one
        self.assertEqual([(x["frame"], x["media_id"]) for x in p["story_links"]], [(0, "d"), (2, "c")])
        self.assertEqual(sorted(store.links_by_frame(p)), [0, 2])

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
                        ({"text": "x" * 26}, "26 characters"), ({"x": 0.02}, "off the side"), ({"y": 0.88}, "bottom bar"),
                        ({"y": 0.05}, "progress bar"), ({"x": 0.97}, "off the side"), ({"frame": 5}, "frame 6 does not exist")):
            r = run(story(story_link={**LINK, **lk}))
            self.assertTrue(any(why in x for x in r["problems"]), (lk, r["problems"]))
        self.assertTrue(run(story(story_link={**LINK, "text": "x" * 25, "x": 0.06, "y": 0.78}))["ok"])
        for lk, why in (({"y": 0.8}, "bottom bar"), ({"y": 0.82}, "bottom bar"), ({"y": 0.1}, "progress bar"), ({"x": 0.05}, "edge")):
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
        self.assertIn("Story link (last frame) sticker text: no promises", r["problems"])

    def test_checks_per_link(self):
        three = [{"media_id": str(i)} for i in range(3)]
        good = {"url": "https://www.masterliveaboards.com/a/", "text": "See this trip", "x": 0.5, "y": 0.75}
        r = run(story(media=three, story_links=[{**good, "frame": 0}, {**good, "frame": 2, "url": "http://bad"}]))
        self.assertEqual([x for x in r["problems"] if "Story link" in x], ["Story link (frame 3): http://bad must be a full https:// address"])
        self.assertFalse(any("no link sticker" in x for x in r["warnings"]))  # a frame has a link: no warning
        r = run(story(media=three, story_links=[{**good, "frame": 1, "url": ""}]))  # added, URL not filled in yet
        self.assertIn("Story link (frame 2): add the URL, or remove the link", r["problems"])
        r = run(story(media=three, story_links=[{**good, "frame": 0, "y": 0.97}, {**good, "frame": 1, "x": 0.02}]))
        self.assertTrue(any(x.startswith("Story link (frame 1)") and "bottom bar" in x for x in r["problems"]))
        self.assertTrue(any(x.startswith("Story link (frame 2)") and "off the side" in x for x in r["problems"]))
        import re
        with mock.patch.object(checks, "_rules", return_value=[("block", re.compile("guarantee", re.I), "no promises")]):
            r = run(story(media=three, story_links=[{**good, "frame": 0}, {**good, "frame": 1, "text": "Guaranteed"}]))
        self.assertEqual([x for x in r["problems"] if "no promises" in x], ["Story link (frame 2) sticker text: no promises"])
        self.assertTrue(any("no link sticker" in x for x in run(story(media=three, story_links=[]))["warnings"]))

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
        lk = v["story_links"][0]
        self.assertEqual((lk["x"], lk["y"], lk["text"], lk["frame"]), (0.31, 0.62, "Go", 1))
        self.assertEqual((v["title"], len(v["media"]), v["format"]), ("Keep me", 2, "story"))

    def test_near_bottom_bar_still_sends(self):  # a warning never blocks Send to Business Suite
        p = self.new(story_link={**LINK, "y": 0.8})
        r = social.send_to_bs({"id": p["id"], "pressed": "user"})
        self.assertTrue(r["ok"], r)
        self.assertTrue(any("bottom bar" in x for x in r["warnings"]))

    def test_same_link_on_every_frame(self):
        a = self.new(title="A", media=[{"media_id": m, "kind": "image"} for m in "abc"],
                     story_links=[{"frame": 0, "url": "https://old/0"}, {"frame": 2, "url": "https://old/2"}])
        b = self.new(title="B", media=[{"media_id": m, "kind": "image"} for m in "de"], story_links=[])
        locked = self.new(title="C")
        social.send_to_bs({"id": locked["id"], "pressed": "user"})
        before = store.get(locked["id"])["story_links"]
        link = {"url": "https://www.masterliveaboards.com/offers/", "text": "See the offers", "x": 0.5, "y": 0.75}
        ids = [a["id"], b["id"], locked["id"], "nope"]
        dry = social.apply_link({"ids": ids, "link": link, "dry_run": True})
        self.assertEqual((dry["frames"], dry["replaced"]), (5, 2))
        self.assertEqual({r["id"] for r in dry["skipped"]}, {locked["id"], "nope"})
        self.assertEqual(len(store.get(a["id"])["story_links"]), 2)  # a dry run changes nothing
        r = social.apply_link({"ids": ids, "link": link})
        self.assertEqual((r["frames"], r["replaced"], r["dry_run"]), (5, 2, False))
        for pid, n in ((a["id"], 3), (b["id"], 2)):
            ls = store.get(pid)["story_links"]
            self.assertEqual([(x["frame"], x["url"], x["text"], x["x"], x["y"]) for x in ls],
                             [(i, link["url"], "See the offers", 0.5, 0.75) for i in range(n)])
        self.assertEqual([x["media_id"] for x in store.get(a["id"])["story_links"]], ["a", "b", "c"])
        self.assertEqual(store.get(locked["id"])["story_links"], before)  # waiting for Business Suite: untouched
        with self.assertRaises(ValueError):
            social.apply_link({"ids": [a["id"]], "link": {"url": ""}})
        self.assert_nothing_sent()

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
        self.assertEqual(p["story_links"][0]["text"], "See trips")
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
        lk = s["story_links"][0]
        self.assertEqual((len(s["story_links"]), lk["frame"], lk["frame_number"]), (1, 1, 2))
        self.assertEqual(lk["pixel"], {"x": 540, "y": 1440, "frame_size": "1080x1920"})
        self.assertEqual(lk["url"], "https://www.masterliveaboards.com/komodo/")
        self.assertEqual(s["frames"][1]["link"], lk)
        self.assertEqual(sorted(lk["final_url"]), ["facebook", "instagram"])
        self.assertTrue(lk["final_url"]["instagram"].startswith("https://www.masterliveaboards.com/komodo/?utm_source=instagram&utm_medium=story"))
        self.assertRegex(lk["final_url"]["facebook"], r"utm_content=\d\d[a-z]{3}-f2")
        self.assertIsNone(s["frames"][0]["link"])

    def test_queue_links_per_frame(self):
        r = self.add(frames=[str(self.f1), str(self.f2), str(self.f1)], story_link=None,
                     story_links=[{"frame": 0, "url": "https://www.masterliveaboards.com/trip-a/", "text": "Trip A", "x": 0.5, "y": 0.75},
                                  {"frame": 2, "url": "https://www.masterliveaboards.com/trip-c/", "x": 0.25, "y": 0.5}])
        social.send_to_bs({"id": r["id"], "pressed": "user"})
        s = mcp_server.call("social_story_queue", {})["stories"][0]
        self.assertEqual([(x["frame"], x["frame_number"], x["url"]) for x in s["story_links"]],
                         [(0, 1, "https://www.masterliveaboards.com/trip-a/"), (2, 3, "https://www.masterliveaboards.com/trip-c/")])
        self.assertEqual(s["story_links"][1]["pixel"], {"x": 270, "y": 960, "frame_size": "1080x1920"})
        self.assertEqual([bool(x["link"]) for x in s["frames"]], [True, False, True])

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


class StoryUtm(unittest.TestCase):
    """UTMs on story link stickers: added to the final URL only, never stored, never duplicated."""

    def setUp(self):
        fresh()

    def test_add_params(self):
        from areas import _social_plan as plan
        u = plan.add_params("https://x.com/a?b=1&UTM_Source=mine#top", [("utm_source", "instagram"), ("utm_medium", "story")])
        self.assertEqual(u, "https://x.com/a?b=1&UTM_Source=mine&utm_medium=story#top")  # the user's own wins, case-insensitive
        self.assertEqual(plan.add_params("mailto:a@b.c", [("utm_source", "x")]), "mailto:a@b.c")
        self.assertEqual(plan.add_params("", [("utm_source", "x")]), "")
        self.assertEqual(plan.slug("Flash Sale stories: Sun 27 Dec, five places to dive"), "flash-sale-stories-sun-27-dec")

    def test_final_url_per_channel_and_frame(self):
        p = store.save({"format": "story", "title": "Flash Sale stories: Sun 27 Dec, five places to dive", "channels": ["instagram", "facebook"],
                        "media": [{"media_id": m} for m in "abc"], "campaign": "flash-sale-2027", "when": "2026-12-27T18:00:00+00:00",
                        "story_links": [{"frame": 1, "url": "https://masterliveaboards.com/offers/?ref=a#dates"}]})
        self.assertEqual(p["story_links"][0]["url"], "https://masterliveaboards.com/offers/?ref=a#dates")  # stored clean
        t = social._view(p)["story_tracking"]
        self.assertTrue(t["on"])
        self.assertEqual(t["campaign"], "flash-sale-2027")
        ig = t["links"]["1"]["instagram"]
        self.assertEqual(ig, "https://masterliveaboards.com/offers/?ref=a&utm_source=instagram&utm_medium=story"
                             "&utm_campaign=flash-sale-2027&utm_content=27dec-f2"
                             "&utm_source_platform=marketing-studio#dates")  # 206 with utm_creative_format: dropped
        self.assertIn("utm_source=facebook", t["links"]["1"]["facebook"])
        self.assertEqual(social.story_final_url(p, "https://x.com/?utm_campaign=own", 0, "instagram").count("utm_campaign"), 1)

    def test_long_links_kept_short(self):  # Instagram's sticker didn't open a 236-character link (22 Dec 2026)
        base = {"format": "story", "title": "Flash Sale stories: Sun 27 Dec, five places to dive", "channels": ["instagram"],
                "media": [{"media_id": "a"}], "when": "2026-12-27T18:00:00+00:00"}
        trip = "https://masterliveaboards.com/schedules-prices/indo-siren-komodo-north-to-south-2027-01-14/"
        p = store.save({**base, "story_links": [{"frame": 0, "url": trip}]})
        u = social.story_final_url(p, trip, 0, "instagram")
        self.assertLessEqual(len(u), social.STORY_URL_MAX)
        for k in ("utm_source=instagram", "utm_medium=story", "utm_campaign=", "utm_content="):
            self.assertIn(k, u)
        self.assertNotIn("utm_creative_format", u)  # the extras go first
        self.assertEqual([x for x in social.check(p, False)["problems"] if "Story link" in x], [])
        huge = "https://masterliveaboards.com/" + "x" * 190
        p = store.save({**base, "id": p["id"], "story_links": [{"frame": 0, "url": huge}]})
        r = social.check(p, False)
        self.assertFalse(r["ok"])
        self.assertTrue(any("doesn't open links over 200" in x for x in r["problems"]), r["problems"])

    def test_campaign_default_and_override(self):
        p = store.save({"format": "story", "title": "Palau push", "media": [{"media_id": "a"}]})
        self.assertEqual(social.story_campaign(p), "palau-push")
        social.save_settings({"utm_campaign": "january sale"})
        self.assertEqual(social.story_campaign(store.get(p["id"])), "january_sale")  # the setting, when it was changed
        p = store.save({"id": p["id"], "campaign": "Flash Sale 2027!"})
        self.assertEqual(p["campaign"], "flash-sale-2027")
        self.assertEqual(social.story_campaign(p), "flash-sale-2027")
        r = social.add_draft({"format": "story", "title": "x", "campaign": "from-claude"})
        self.assertEqual(store.get(r["id"])["campaign"], "from-claude")

    def test_setting_off_and_post_off(self):
        p = store.save({"format": "story", "title": "T", "media": [{"media_id": "a"}], "story_links": [{"frame": 0, "url": "https://x.com/"}]})
        social.save_settings({"utm": {"story": False}})
        t = social._view(store.get(p["id"]))["story_tracking"]
        self.assertFalse(t["on"])
        self.assertEqual(t["links"]["0"]["instagram"], "https://x.com/")
        social.save_settings({"utm": {"story": True}})
        self.assertTrue(social.story_utm_on(store.get(p["id"])))
        p = store.save({"id": p["id"], "utm": False})  # the set's own Trackable link tick
        self.assertFalse(social.story_utm_on(p))

    def test_track_preview_and_apply_link_store_clean(self):
        p = store.save({"format": "story", "title": "Truk", "channels": ["instagram"], "media": [{"media_id": "a"}, {"media_id": "b"}]})
        r = social.story_track({"id": p["id"], "url": "https://masterliveaboards.com/trip/", "frame": 1})
        self.assertEqual(list(r["urls"]), ["instagram"])
        self.assertIn("utm_content=f2", r["urls"]["instagram"])  # no date yet: just the frame
        social.apply_link({"ids": [p["id"]], "link": {"url": "https://masterliveaboards.com/trip/", "x": 0.5, "y": 0.75}})
        self.assertEqual({x["url"] for x in store.get(p["id"])["story_links"]}, {"https://masterliveaboards.com/trip/"})


FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:g="http://base.google.com/ns/1.0"><channel><title>Trips</title>
<item><g:id>pacific-master-truk-lagoon-30-dec-2026</g:id><g:title>Truk Lagoon - 30 Dec 2026 | Pacific Master</g:title>
<g:link>https://masterliveaboards.com/schedules-prices/pacific-master-truk-lagoon-30-dec-2026/</g:link>
<g:image_link>https://masterliveaboards.com/img/truk.jpg</g:image_link><g:availability>in stock</g:availability>
<g:price>4,250.00 USD</g:price><g:sale_price>3400.00 USD</g:sale_price><g:product_type>Liveaboard Diving &gt; Truk Lagoon</g:product_type></item>
<item><g:id>palau-2-jan-2027</g:id><g:title>Palau - 2 Jan 2027 | Palau Master</g:title>
<g:link>https://masterliveaboards.com/schedules-prices/palau-master-palau-2-jan-2027/</g:link>
<g:price>3900.00 USD</g:price><g:product_type>Liveaboard Diving &gt; Palau</g:product_type></item>
<item><g:id>bad</g:id><g:title>No link</g:title><g:link>http://insecure.example/</g:link></item>
</channel></rss>"""


class Trips(unittest.TestCase):
    """The trip picker's feed: parsed with the stdlib, kept in a cache, fetched only without a copy or on Refresh."""

    def setUp(self):
        from areas import _social_trips as tr
        self.tr = tr
        (Path(TMP) / tr.CACHE).unlink(missing_ok=True)
        self.net = mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network in tests"))
        self.net.start()

    def tearDown(self):
        self.net.stop()

    def test_parse(self):
        t = self.tr.parse(FEED)
        self.assertEqual(len(t), 2)  # the http:// item is left out
        a = t[0]
        self.assertEqual((a["title"], a["vessel"], a["destination"], a["date"]),
                         ("Truk Lagoon - 30 Dec 2026 | Pacific Master", "Pacific Master", "Truk Lagoon", "2026-12-30"))
        self.assertEqual((a["price"], a["sale_price"], a["currency"]), (4250.0, 3400.0, "USD"))
        self.assertEqual(a["url"], "https://masterliveaboards.com/schedules-prices/pacific-master-truk-lagoon-30-dec-2026/")
        self.assertEqual(a["image"], "https://masterliveaboards.com/img/truk.jpg")
        self.assertEqual((t[1]["sale_price"], t[1]["date"], t[1]["image"]), (None, "2027-01-02", ""))
        with self.assertRaises(ValueError):  # no DTDs or entities
            self.tr.parse(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss><channel/></rss>')

    def test_cache_then_refresh(self):
        calls = []

        def fake(url):
            calls.append(url)
            c = {"ts": time.time(), "url": url, "trips": self.tr.parse(FEED)}
            (Path(TMP) / self.tr.CACHE).write_text(json.dumps(c))
            return c
        r = self.tr.trips(fetcher=fake)  # no copy yet: fetched once
        self.assertEqual((len(r["trips"]), len(calls), r["error"]), (2, 1, ""))
        self.assertEqual(r["url"], self.tr.DEFAULT_FEED)
        r = self.tr.trips(fetcher=fake)  # the kept copy
        self.assertEqual((len(r["trips"]), len(calls)), (2, 1))
        self.tr.trips(refresh=True, fetcher=fake)  # the picker's Refresh
        self.assertEqual(len(calls), 2)
        r = self.tr.trips(refresh=True, fetcher=lambda u: (_ for _ in ()).throw(OSError("offline")))
        self.assertEqual(len(r["trips"]), 2)  # a failed refresh keeps the old copy and says why
        self.assertIn("offline", r["error"])

    def test_route_uses_the_cache(self):
        c = {"ts": time.time(), "url": self.tr.DEFAULT_FEED, "trips": self.tr.parse(FEED)}
        (Path(TMP) / self.tr.CACHE).write_text(json.dumps(c))
        with mock.patch.object(self.tr, "fetch", side_effect=AssertionError("must not fetch")):
            r = social.GET["trips"]({})
        self.assertEqual([x["vessel"] for x in r["trips"]], ["Pacific Master", "Palau Master"])
        self.assertTrue(r["fetched_at"])
        with mock.patch.object(self.tr, "fetch", return_value=c) as f:
            social.GET["trips"]({"refresh": "1"})
        f.assert_called_once()

    def test_feed_url_setting(self):
        import appconfig
        self.assertIn("SOCIAL_TRIP_FEED_URL", {k[0] for k in appconfig.KEYS})
        self.assertNotIn("SOCIAL_TRIP_FEED_URL", appconfig.SECRET_NAMES)
        with mock.patch.object(appconfig, "get", return_value="https://example.com/feed.xml"):
            self.assertEqual(self.tr.feed_url(), "https://example.com/feed.xml")
            with mock.patch.object(self.tr, "fetch", return_value={"ts": time.time(), "url": "https://example.com/feed.xml", "trips": []}) as f:
                self.tr.trips()  # a copy of another feed is not used
            f.assert_called_once()
        with self.assertRaises(ValueError):
            self.tr.fetch("http://example.com/feed.xml")


if __name__ == "__main__":
    unittest.main()
