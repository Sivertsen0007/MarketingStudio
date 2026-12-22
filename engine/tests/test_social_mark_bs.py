"""Mark a draft as scheduled by hand in Meta Business Suite (outside Studio). Plain unittest, from the engine folder:
python3 -m unittest tests.test_social_mark_bs"""
import datetime as dt
import os
import sys
import tempfile
import unittest

os.environ["SOCIAL_DIR"] = tempfile.mkdtemp(prefix="social-markbs-test-")
os.environ["STUDIO_DATA_DIR"] = tempfile.mkdtemp(prefix="social-markbs-dp-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from areas import _social_store as store  # noqa: E402
from areas import social  # noqa: E402

WHEN = "2026-12-27T14:00:00+07:00"


class MarkBs(unittest.TestCase):
    def post(self, **kw):
        return store.save({"caption": "Hello", "channels": ["facebook", "instagram"], "when": WHEN, **kw})

    def test_mark_and_undo_post(self):
        p = self.post()
        r = social.mark_bs({"id": p["id"], "note": "BS 22 Dec"})
        self.assertEqual(r["status"], "bs_scheduled")
        self.assertEqual(set(r["channels"]), {"facebook", "instagram"})
        p2 = store.get(p["id"])
        self.assertEqual(p2["results"]["facebook"]["via"], social.BS_MANUAL)
        self.assertEqual(social._open_channels(p2), [])  # Studio won't schedule it again
        with self.assertRaises(ValueError):  # and the post can't be changed as a draft
            social.add_draft({"id": p["id"], "caption": "x"})
        with self.assertRaises(ValueError):  # marking twice is refused
            social.mark_bs({"id": p["id"]})
        r = social.mark_bs({"id": p["id"], "undo": True})
        self.assertEqual(r["status"], "draft")
        self.assertEqual(store.get(p["id"]).get("results"), {})

    def test_story_and_one_channel(self):
        p = self.post(format="story", caption="")
        r = social.mark_bs({"id": p["id"], "channels": ["instagram"]})
        self.assertEqual(r["channels"], ["instagram"])
        self.assertEqual(store.status(store.get(p["id"])), "draft")  # facebook still a draft: not all channels marked
        social.mark_bs({"id": p["id"], "channels": ["facebook"]})
        self.assertEqual(store.status(store.get(p["id"])), "bs_scheduled")

    def test_undo_only_own_marks(self):
        p = self.post()
        with self.assertRaises(ValueError):
            social.mark_bs({"id": p["id"], "undo": True})

    def test_calendar_hides_meta_duplicate(self):
        p = self.post()
        social.mark_bs({"id": p["id"]})
        t = store.parse_when(WHEN)
        live_sched = [{"id": "m1", "channel": "facebook", "when": t.astimezone(dt.timezone.utc).isoformat(), "text": "Hello"},
                      {"id": "m2", "channel": "facebook", "when": (t + dt.timedelta(hours=3)).isoformat(), "text": "Other"}]
        c = social.calendar_events([store.get(p["id"])], [], live_sched, t - dt.timedelta(days=1), t + dt.timedelta(days=1))
        sts = sorted((e["source"], e["channel"], e["status"]) for e in c["events"])
        self.assertEqual(sts, [("meta", "facebook", "scheduled"), ("studio", "facebook", "bs_scheduled"), ("studio", "instagram", "bs_scheduled")])


if __name__ == "__main__":
    unittest.main()
