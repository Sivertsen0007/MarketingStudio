"""Stand-in media for Meta's validate-only check. Run from the engine folder:
    python3 tests/test_meta_stand_in.py

Offline: Meta reads are replaced with fakes; nothing is sent anywhere. The point of the stand-in verification:
an old ad's video can be gone from Meta (source post deleted, permission lost), and a dead stand-in used to fail
the check for an ad whose own upload was fine ("Invalid video in ad creative ... might not be the ID of a video").
"""
import os as _os, tempfile as _tf
_os.environ.setdefault("MSTUDIO_HOME", _tf.mkdtemp(prefix="mstudio-test-"))
_os.environ["MSTUDIO_KEYCHAIN"] = "0"

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="meta-stand-in-test-"))
os.environ["STUDIO_DATA_DIR"] = str(TMP)

import core  # noqa: E402

core.STUDIO_DIR = TMP
import meta_ads as meta  # noqa: E402


def _video_ad(vid):
    return {"id": f"ad-{vid}", "creative": {"object_story_spec": {"video_data": {"video_id": vid, "image_url": "https://t/x.jpg"}}}}


def _image_ad(h):
    return {"id": f"ad-{h}", "creative": {"object_story_spec": {"link_data": {"image_hash": h}}}}


DATA = {"ads": [_video_ad("dead1"), _video_ad("live1"), _video_ad("live2"), _image_ad("h1")]}


class StandIn(unittest.TestCase):
    def setUp(self):
        meta._stand_in_mem.clear()
        meta._alive_mem.clear()
        self.gets = []
        self.p = [mock.patch.object(meta, "load", lambda *a, **k: DATA), mock.patch.object(meta, "act", lambda: "act_1"),
                  mock.patch.object(meta, "get", self._get)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_stand_ins_one_get_per_video(self):
        """Two stand-ins for many ads: each video is looked up once per process, not once per ad."""
        for _ in range(10):
            got = meta._stand_ins("video", 2)
            self.assertEqual([r["video_id"] for r in got], ["live1", "live2"])
        self.assertEqual(sorted(self.gets), ["dead1", "live1", "live2"])

    def test_stand_ins_capped(self):
        many = {"ads": [_video_ad(f"dead{i}") for i in range(30)]}
        with mock.patch.object(meta, "load", lambda *a, **k: many):
            self.assertEqual(meta._stand_ins("video", 2), [])
        self.assertLessEqual(len(self.gets), meta.STAND_IN_TRIES + 30)  # the first stand-in walk is its own (memoised)
        n = len(self.gets)
        with mock.patch.object(meta, "load", lambda *a, **k: many):
            meta._stand_ins("video", 2)
        self.assertEqual(len(self.gets), n)  # nothing looked up again

    def _get(self, path, **params):
        self.gets.append(path)
        if path.startswith("dead"):
            raise meta.MetaError({"message": "Unsupported get request. Object with ID 'dead1' does not exist", "code": 100}, status=400)
        if path.startswith("broken"):
            return {"status": {"video_status": "error"}}
        return {"status": {"video_status": "ready"}}

    def test_dead_video_is_skipped(self):
        self.assertEqual(meta._stand_in_media("video"), {"video_id": "live1", "image_hash": None, "image_url": "https://t/x.jpg"})
        self.assertEqual(self.gets, ["dead1", "live1"])  # verified one by one, stops at the first live video

    def test_processing_error_video_is_skipped(self):
        with mock.patch.object(meta, "load", lambda *a, **k: {"ads": [_video_ad("broken1"), _video_ad("live1")]}):
            self.assertEqual(meta._stand_in_media("video")["video_id"], "live1")

    def test_no_live_video_means_no_stand_in(self):
        with mock.patch.object(meta, "load", lambda *a, **k: {"ads": [_video_ad("dead1"), _video_ad("dead2")]}):
            self.assertIsNone(meta._stand_in_media("video"))

    def test_verified_pick_is_remembered_per_account(self):
        meta._stand_in_media("video")
        meta._stand_in_media("video")
        self.assertEqual(self.gets, ["dead1", "live1"])  # the second call answers from memory, no new GETs

    def test_transient_error_is_raised_not_swallowed(self):
        def boom(path, **params):
            raise meta.MetaError({"message": "server hiccup", "is_transient": True}, status=500)
        with mock.patch.object(meta, "get", boom), self.assertRaises(meta.MetaError):
            meta._stand_in_media("video")

    def test_image_stand_in_needs_no_get(self):
        self.assertEqual(meta._stand_in_media("image"), {"hash": "h1"})
        self.assertEqual(self.gets, [])

    def test_check_failure_names_the_stand_in(self):
        err = meta.MetaError({"message": "Invalid video in ad creative", "code": 100}, status=400)
        with mock.patch.object(meta, "_validate", mock.Mock(side_effect=err)):
            msg = meta._check_step({"kind": "new_ad", "creative": {}, "stand_in": "video"})
            self.assertIn("Invalid video in ad creative", msg)
            self.assertIn("stand-in video", msg)
            self.assertIn("may be about the stand-in, not the ad", msg)
            plain = meta._check_step({"kind": "new_ad", "creative": {}})
            self.assertEqual(plain, "Meta: Invalid video in ad creative")


if __name__ == "__main__":
    unittest.main(verbosity=2)
