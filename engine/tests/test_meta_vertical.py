"""A new Meta ad with a main (4:5) and a vertical (9:16) file: meta_new_ad media_id + media_id_vertical -> one ad whose
creative uses placement asset customisation (asset_feed_spec + asset_customization_rules). Run from the engine folder:
    python3 tests/test_meta_vertical.py

Offline: Meta reads and writes are replaced with fakes; nothing is sent anywhere.
"""
import os as _os, tempfile as _tf
_os.environ.setdefault("MSTUDIO_HOME", _tf.mkdtemp(prefix="mstudio-test-"))
_os.environ["MSTUDIO_KEYCHAIN"] = "0"

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="meta-vertical-test-"))
os.environ["STUDIO_DATA_DIR"] = str(TMP)

import core  # noqa: E402

core.STUDIO_DIR = TMP
import meta_ads as meta  # noqa: E402
import meta_leadforms as lf  # noqa: E402

meta.MEDIA_DIR = TMP / "meta_media"
SRC = {"id": "cr1", "object_story_spec": {"page_id": "p1", "instagram_user_id": "ig1",
                                          "link_data": {"link": "https://example.com/", "message": "Hello", "image_hash": "h1"}}}
DATA = {"campaigns": [{"id": "c1", "name": "Camp", "objective": "OUTCOME_SALES"},
                      {"id": "c2", "name": "Leads camp", "objective": "OUTCOME_LEADS"}],
        "adsets": [{"id": "s1", "name": "Set", "campaign_id": "c1"},
                   {"id": "s2", "name": "Form set", "campaign_id": "c2", "optimization_goal": "LEAD_GENERATION"},
                   {"id": "s3", "name": "Feeds only", "campaign_id": "c1",
                    "targeting": {"publisher_platforms": ["facebook"], "facebook_positions": ["feed"]}}],
        "ads": [{"id": "a1", "adset_id": "s1", "campaign_id": "c1", "name": "Old ad", "creative": SRC}], "audiences": []}
FORMS = [{"id": "111", "name": "Old form", "status": "ACTIVE"}]


def png(w, h):
    """A PNG header Studio can read the size from (+ random bytes, so each test gets fresh files)."""
    return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + w.to_bytes(4, "big") + h.to_bytes(4, "big") + os.urandom(16)


def find(d, level, oid):
    for o in d[{"campaign": "campaigns", "adset": "adsets", "ad": "ads"}[level]]:
        if o["id"] == str(oid):
            return o
    raise ValueError(f"{level} {oid} not found")


class Vertical(unittest.TestCase):
    def setUp(self):
        self.p = [mock.patch.object(meta, "load", lambda *a, **k: DATA), mock.patch.object(meta, "_find", find),
                  mock.patch.object(meta, "act", lambda: "act_1"), mock.patch.object(meta, "link_problem", lambda url: ""),
                  mock.patch.object(meta, "_page_text", lambda url: ""), mock.patch.object(meta, "lead_forms", lambda: FORMS),
                  mock.patch.object(meta, "_page_for_account", lambda d=None: "p1"),
                  mock.patch.object(meta, "_live", lambda lvl, oid: {**find(DATA, lvl, oid), "creative": SRC} if lvl == "ad" else find(DATA, lvl, oid)),
                  mock.patch.object(meta, "_any_creative", lambda sid: "cr1")]
        for x in self.p:
            x.start()
        self.main = meta.store_media("main.png", png(1080, 1350))["media_id"]
        self.vert = meta.store_media("vertical.png", png(1080, 1920))["media_id"]
        self.square = meta.store_media("square.png", png(1080, 1080))["media_id"]

    def tearDown(self):
        for x in self.p:
            x.stop()

    def ad(self, **kw):
        c = {"type": "meta_new_ad", "adset_id": "s1", "name": "Pair", "media_id": self.main, "media_id_vertical": self.vert,
             "primary_text": "Dive the Red Sea", "headline": "Book now", "description": "From GBP 1,000",
             "link": "https://example.com/egypt/", "cta": "BOOK_TRAVEL"}
        c.update(kw)
        return meta._normalise({k: v for k, v in c.items() if v is not None})

    # ---- validation ----
    def test_valid_pair_drops_the_stories_reels_warning(self):
        probs, warns = meta.check(self.ad(), DATA, {})
        self.assertEqual(probs, [])
        self.assertFalse(any("full screen is 9:16" in w for w in warns), warns)
        self.assertFalse(any("vertical file" in w for w in warns), warns)
        # the same main file alone still warns about Stories and Reels
        warns = meta.check(self.ad(media_id_vertical=None), DATA, {})[1]
        self.assertTrue(any("full screen is 9:16" in w and "shows smaller" in w for w in warns), warns)

    def test_vertical_not_9_16_warns(self):
        warns = meta.check(self.ad(media_id_vertical=self.square), DATA, {})[1]
        self.assertTrue(any(w.startswith("vertical file:") and "9:16" in w for w in warns), warns)
        tall = meta.store_media("tall.png", png(1000, 1700))["media_id"]  # 0.588: between 9:16 and the "space around" line
        warns = meta.check(self.ad(media_id_vertical=tall), DATA, {})[1]
        self.assertFalse(any("vertical file" in w for w in warns), warns)
        odd = meta.store_media("odd.png", png(1000, 1600))["media_id"]  # 0.625: not 9:16, not wide enough for the old warning
        warns = meta.check(self.ad(media_id_vertical=odd), DATA, {})[1]
        self.assertTrue(any("not 9:16" in w for w in warns), warns)

    def test_vertical_problems(self):
        bad = lambda **kw: meta.check(self.ad(**kw), DATA, {})[0]  # noqa: E731
        self.assertTrue(any("media_id_vertical not found" in p for p in bad(media_id_vertical="0" * 64)))
        self.assertTrue(any("works only with media_id" in p for p in bad(from_ad="a1")))
        cards = [{"media_id": self.main, "name": "A", "link": "https://example.com/a"},
                 {"media_id": self.main, "name": "B", "link": "https://example.com/b"}]
        self.assertTrue(any("works only with media_id" in p for p in bad(media_id=None, cards=cards)))
        self.assertTrue(any("needs media_id too" in p for p in bad(media_id=None)))
        vid = meta.store_media("clip.mp4", b"\x00\x00\x00\x18ftypmp42" + os.urandom(64))["media_id"]
        self.assertTrue(any("same kind" in p for p in bad(media_id_vertical=vid)))
        with self.assertRaises(ValueError):
            meta.ops_for(self.ad(from_ad="a1"), {})

    def test_adset_without_stories_or_reels_warns(self):
        warns = meta.check(self.ad(adset_id="s3"), DATA, {})[1]
        self.assertTrue(any("never shown" in w for w in warns), warns)

    def test_summary_and_row_show_both_files(self):
        s = meta.summarise(self.ad(), DATA, {})
        self.assertIn('uploaded image "main.png"', s)
        self.assertIn('vertical image "vertical.png" for Stories and Reels', s)
        self.assertIn('"media_id_vertical"', meta.CHANGE_REFERENCE)

    def test_draft_row_carries_the_vertical(self):
        core.draft(meta.acct())
        with mock.patch.object(meta, "_checks", lambda ch, d, pool: [([], [])] * len(ch)):
            meta.add([self.ad()])
        try:
            rows = [r for r in self._grid() if r.get("_new")]
            self.assertEqual(rows[0]["media_id"], self.main)
            self.assertEqual(rows[0]["media_id_vertical"], self.vert)
            self.assertEqual(rows[0]["media_vertical_name"], "vertical.png")
        finally:
            with core._locked(meta.acct()) as dr:
                dr["items"] = []

    def _grid(self):
        with mock.patch.object(meta, "rows", lambda d, kind: []):  # only the draft's rows, not the fake account's
            return meta.grid("ads")

    # ---- plan step ----
    def test_link_ad_step_shape(self):
        with mock.patch.object(meta, "_stand_ins", lambda kind, n, exclude=(): [{"hash": f"stand{i}"} for i in range(n)]):
            s = meta.ops_for(self.ad(), {})[0]
        self.assertEqual((s["kind"], s["media_id"], s["media_id_vertical"], s["media_kind"]), ("new_ad", self.main, self.vert, "image"))
        self.assertTrue(s["check_creative"])
        self.assertEqual(s["stand_in"], "image")
        cr = s["creative"]
        self.assertEqual(cr["object_story_spec"], {"page_id": "p1", "instagram_user_id": "ig1"})
        f = cr["asset_feed_spec"]
        self.assertEqual(f["ad_formats"], ["SINGLE_IMAGE"])
        self.assertEqual(f["optimization_type"], "PLACEMENT")
        # two DIFFERENT stand-ins: Meta refuses the same image twice in one asset_feed_spec
        self.assertEqual(f["images"], [{"adlabels": [{"name": meta.MAIN_LABEL}], "hash": "stand0"},
                                       {"adlabels": [{"name": meta.VERT_LABEL}], "hash": "stand1"}])
        self.assertEqual(f["bodies"], [{"text": "Dive the Red Sea"}])
        self.assertEqual(f["titles"], [{"text": "Book now"}])
        self.assertEqual(f["descriptions"], [{"text": "From GBP 1,000"}])
        self.assertEqual(f["link_urls"], [{"website_url": "https://example.com/egypt/"}])
        self.assertEqual(f["call_to_action_types"], ["BOOK_TRAVEL"])
        self.assertNotIn("call_to_actions", f)
        rules = f["asset_customization_rules"]
        self.assertEqual([r["priority"] for r in rules], [1, 2, 3])
        self.assertEqual(rules[0]["image_label"], {"name": meta.VERT_LABEL})
        self.assertEqual(rules[0]["customization_spec"], {"publisher_platforms": ["facebook", "instagram"],
                                                          "facebook_positions": ["story", "facebook_reels"],
                                                          "instagram_positions": ["story", "reels", "profile_reels"]})
        self.assertEqual(rules[1]["image_label"], {"name": meta.MAIN_LABEL})
        self.assertIn("feed", rules[1]["customization_spec"]["facebook_positions"])
        self.assertIn("explore_home", rules[1]["customization_spec"]["instagram_positions"])  # images only
        self.assertEqual(rules[2], {"customization_spec": {}, "image_label": {"name": meta.MAIN_LABEL}, "priority": 3})
        self.assertEqual(cr["degrees_of_freedom_spec"]["creative_features_spec"]["product_extensions"], {"enroll_status": "OPT_OUT"})
        self.assertIn("vertical image", s["line"])

    def test_uploaded_files_are_reused_and_no_stand_in(self):
        meta._remember_upload(self.main, {"hash": "HM"})
        meta._remember_upload(self.vert, {"hash": "HV"})
        s = meta.ops_for(self.ad(), {})[0]
        self.assertIsNone(s["stand_in"])
        self.assertEqual([x["hash"] for x in s["creative"]["asset_feed_spec"]["images"]], ["HM", "HV"])
        self.assertIn("both already in the ad account's media library", s["line"])

    def test_no_stand_in_skips_the_check(self):
        with mock.patch.object(meta, "_stand_ins", lambda kind, n, exclude=(): []):
            s = meta.ops_for(self.ad(), {})[0]
        self.assertFalse(s["check_creative"])

    def test_video_pair_shape(self):
        v1 = meta.store_media("a.mp4", b"\x00\x00\x00\x18ftypmp42" + os.urandom(64))["media_id"]
        v2 = meta.store_media("b.mp4", b"\x00\x00\x00\x18ftypmp42" + os.urandom(64))["media_id"]
        with mock.patch.object(meta, "_stand_ins", lambda kind, n, exclude=(): [{"video_id": f"SV{i}", "image_url": "https://t/s.jpg"} for i in range(n)]):
            s = meta.ops_for(self.ad(media_id=v1, media_id_vertical=v2), {})[0]
        f = s["creative"]["asset_feed_spec"]
        self.assertEqual(f["ad_formats"], ["SINGLE_VIDEO"])
        self.assertEqual(f["videos"][0], {"adlabels": [{"name": meta.MAIN_LABEL}], "video_id": "SV0", "thumbnail_url": "https://t/s.jpg"})
        self.assertEqual(f["asset_customization_rules"][0]["video_label"], {"name": meta.VERT_LABEL})
        self.assertNotIn("explore_home", f["asset_customization_rules"][1]["customization_spec"]["instagram_positions"])
        self.assertIn("waits for Meta to finish processing each one", s["line"])

    def test_lead_ad_step_shape(self):
        c = self.ad(adset_id="s2", link=None, cta=None, lead_form_id="111")
        self.assertEqual(meta.check(c, DATA, {})[0], [])
        with mock.patch.object(meta, "_stand_ins", lambda kind, n, exclude=(): [{"hash": f"stand{i}"} for i in range(n)]):
            s = meta.ops_for(c, {})[0]
        f = s["creative"]["asset_feed_spec"]
        self.assertEqual(f["call_to_action_types"], ["SIGN_UP"])
        self.assertEqual(f["call_to_actions"], [{"type": "SIGN_UP", "value": {"lead_gen_form_id": "111", "link": lf.PLACEHOLDER_LINK}}])
        self.assertEqual(f["link_urls"], [{"website_url": lf.PLACEHOLDER_LINK}])
        self.assertEqual(s["creative"]["object_story_spec"], {"page_id": "p1", "instagram_user_id": "ig1"})
        self.assertIn('opens lead form "Old form"', s["line"])

    # ---- push ----
    def _push(self, s, ctx=None):
        posted = []

        def post(path, params, **kw):
            posted.append((path, json.loads(json.dumps(params))))
            if path.endswith("/adimages"):
                return {"images": {"x": {"hash": "H" + str(len(posted))}}}
            return {"id": f"id{len(posted)}"}
        with mock.patch.object(meta, "post", post):
            rec = meta._do(s, {} if ctx is None else ctx)
        return rec, posted

    def test_executor_uploads_both_and_builds_one_ad(self):
        with mock.patch.object(meta, "_stand_ins", lambda kind, n, exclude=(): [{"hash": f"stand{i}"} for i in range(n)]):
            s = meta.ops_for(self.ad(), {})[0]
        rec, posted = self._push(s)
        self.assertEqual([p for p, _ in posted], ["act_1/adimages", "act_1/adimages", "act_1/adcreatives", "act_1/ads"])
        cr = posted[2][1]
        self.assertEqual([x["hash"] for x in cr["asset_feed_spec"]["images"]], ["H1", "H2"])
        self.assertEqual(posted[3][1]["creative"], {"creative_id": "id3"})
        self.assertEqual(posted[3][1]["status"], "PAUSED")
        self.assertEqual(rec["uploaded"], {"media_id": self.main, "hash": "H1"})
        self.assertEqual(rec["uploaded_vertical"], {"media_id": self.vert, "hash": "H2"})
        self.assertEqual((rec["created"], rec["undo"]), ("ad", {"status": "DELETED"}))
        # a second push reuses both uploads
        s2 = meta.ops_for(self.ad(name="Again"), {})[0]
        _, posted2 = self._push(s2)
        self.assertEqual([p for p, _ in posted2], ["act_1/adcreatives", "act_1/ads"])

    def test_executor_video_pair_waits_for_both(self):
        v1 = meta.store_media("a.mp4", b"\x00\x00\x00\x18ftypmp42" + os.urandom(64))["media_id"]
        v2 = meta.store_media("b.mp4", b"\x00\x00\x00\x18ftypmp42" + os.urandom(64))["media_id"]
        with mock.patch.object(meta, "_stand_ins", lambda kind, n, exclude=(): [{"video_id": f"SV{i}", "image_url": "https://t/s.jpg"} for i in range(n)]):
            s = meta.ops_for(self.ad(media_id=v1, media_id_vertical=v2), {})[0]
        ups = []

        def upload(mid, report=None):
            ups.append(mid)
            return {"video_id": "V" + str(len(ups)), "image_url": f"https://t/{len(ups)}.jpg"}
        with mock.patch.object(meta, "upload_media", upload):
            rec, posted = self._push(s)
        self.assertEqual(ups, [v1, v2])  # upload_media waits for Meta's processing of each
        vids = posted[0][1]["asset_feed_spec"]["videos"]
        self.assertEqual([(x["video_id"], x["thumbnail_url"]) for x in vids], [("V1", "https://t/1.jpg"), ("V2", "https://t/2.jpg")])
        self.assertEqual(rec["uploaded_vertical"]["video_id"], "V2")

    def test_executor_new_lead_form_fills_the_feed(self):
        c = self.ad(adset_id="s2", link=None, cta=None, lead_form_id="d-f1")
        pool = {"f1": {"id": "f1", "change": {"type": lf.TYPE, "name": "New form"}}}
        with mock.patch.object(meta, "_stand_ins", lambda kind, n, exclude=(): [{"hash": f"stand{i}"} for i in range(n)]):
            s = meta.ops_for(c, pool)[0]
        self.assertEqual(s["lead_form_ref"], "f1")
        self.assertEqual(s["creative"]["asset_feed_spec"]["call_to_actions"][0]["value"]["lead_gen_form_id"], "111")  # stand-in
        _, posted = self._push(s, {"f1": "FORM9"})
        f = next(p for path, p in posted if path.endswith("/adcreatives"))["asset_feed_spec"]
        self.assertEqual(f["call_to_actions"], [{"type": "SIGN_UP", "value": {"lead_gen_form_id": "FORM9", "link": lf.PLACEHOLDER_LINK}}])

    def test_distinct_stand_ins_from_the_account(self):
        # the real helper: two different image hashes, never one already used by an uploaded file
        ads = [{"creative": {"object_story_spec": {"link_data": {"image_hash": h}}}} for h in ("A", "A", "B", "C")]
        with mock.patch.object(meta, "load", lambda *a, **k: {**DATA, "ads": ads}):
            self.assertEqual(meta._stand_ins("image", 2), [{"hash": "A"}, {"hash": "B"}])
            self.assertEqual(meta._stand_ins("image", 2, exclude={"A"}), [{"hash": "B"}, {"hash": "C"}])
            self.assertEqual(meta._stand_ins("image", 3, exclude={"A", "B"}), [{"hash": "C"}])

    # ---- ads without the field are unchanged ----
    def test_single_file_ad_unchanged(self):
        with mock.patch.object(meta, "_stand_in_media", lambda kind: {"hash": "stand"}):
            s = meta.ops_for(self.ad(media_id_vertical=None), {})[0]
        self.assertNotIn("media_id_vertical", s)
        self.assertNotIn("asset_feed_spec", s["creative"])
        ld = s["creative"]["object_story_spec"]["link_data"]
        self.assertEqual(ld["image_hash"], "stand")
        self.assertEqual(ld["call_to_action"], {"type": "BOOK_TRAVEL", "value": {"link": "https://example.com/egypt/"}})
        rec, posted = self._push(s)
        self.assertNotIn("uploaded_vertical", rec)
        self.assertEqual([p for p, _ in posted], ["act_1/adimages", "act_1/adcreatives", "act_1/ads"])
        self.assertEqual(posted[1][1]["object_story_spec"]["link_data"]["image_hash"], "H1")
        row_keys = {"media_id_vertical", "media_vertical_name"}
        core.draft(meta.acct())
        with mock.patch.object(meta, "_checks", lambda ch, d, pool: [([], [])] * len(ch)):
            meta.add([self.ad(media_id_vertical=None)])
        try:
            r = [r for r in self._grid() if r.get("_new")][0]
            self.assertFalse(row_keys & set(r))
        finally:
            with core._locked(meta.acct()) as dr:
                dr["items"] = []

    def test_lanes_keep_the_pair_in_the_media_lane(self):
        lanes = meta._lanes([(0, {"kind": "new_ad", "media_id": "m", "media_id_vertical": "v"}), (1, {"kind": "new_ad", "media_id": "x"})])
        self.assertEqual(len(lanes), 1)


if __name__ == "__main__":
    unittest.main()
