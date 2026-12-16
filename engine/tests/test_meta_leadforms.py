"""Lead forms + lead form ads (meta_leadform, meta_new_ad lead_form_id, LEAD_GENERATION ad sets). Run from the engine folder:
    python3 tests/test_meta_leadforms.py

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
TMP = Path(tempfile.mkdtemp(prefix="meta-leadform-test-"))
os.environ["STUDIO_DATA_DIR"] = str(TMP)

import core  # noqa: E402

core.STUDIO_DIR = TMP
import meta_ads as meta  # noqa: E402
import meta_leadforms as lf  # noqa: E402

meta.MEDIA_DIR = TMP / "meta_media"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
SRC = {"id": "cr1", "object_story_spec": {"page_id": "p1", "link_data": {"link": "https://example.com/", "message": "Hi",
                                                                         "image_hash": "h1", "call_to_action": {"type": "LEARN_MORE", "value": {"link": "https://example.com/"}}}}}
DATA = {"campaigns": [{"id": "c1", "name": "Leads camp", "objective": "OUTCOME_LEADS"},
                      {"id": "c2", "name": "Sales camp", "objective": "OUTCOME_SALES"}],
        "adsets": [{"id": "s1", "name": "Form set", "campaign_id": "c1", "optimization_goal": "LEAD_GENERATION"},
                   {"id": "s2", "name": "Sales set", "campaign_id": "c2", "optimization_goal": "OFFSITE_CONVERSIONS"}],
        "ads": [{"id": "a1", "adset_id": "s2", "creative": SRC}], "audiences": []}
FORMS = [{"id": "111", "name": "Old form", "status": "ACTIVE"}, {"id": "222", "name": "Archived form", "status": "ARCHIVED"}]


def find(d, level, oid):
    for o in d[{"campaign": "campaigns", "adset": "adsets", "ad": "ads"}[level]]:
        if o["id"] == str(oid):
            return o
    raise ValueError(f"{level} {oid} not found")


FORM = {"type": "meta_leadform", "name": "Red Sea guide", "intro": {"headline": "Free guide", "text": "All about it", "button": "Get it"},
        "questions": ["FULL_NAME", {"type": "email"}, {"type": "CUSTOM", "label": "Which destination?", "options": ["Egypt", "Maldives"]},
                      {"type": "CUSTOM", "label": "Anything else?"}],
        "privacy_url": "https://example.com/privacy/", "thank_you": {"title": "Check your inbox", "body": "On its way",
                                                                     "button": "Explore", "url": "https://example.com/"}}


class LeadForms(unittest.TestCase):
    def setUp(self):
        self.p = [mock.patch.object(meta, "load", lambda *a, **k: DATA), mock.patch.object(meta, "_find", find),
                  mock.patch.object(meta, "act", lambda: "act_1"), mock.patch.object(meta, "link_problem", lambda url: ""),
                  mock.patch.object(meta, "_page_text", lambda url: ""), mock.patch.object(meta, "lead_forms", lambda: FORMS),
                  mock.patch.object(meta, "_page_for_account", lambda d=None: "p1"),
                  mock.patch.object(meta, "_live", lambda lvl, oid: {**find(DATA, lvl, oid), "creative": SRC} if lvl == "ad" else find(DATA, lvl, oid)),
                  mock.patch.object(meta, "_any_creative", lambda sid: "cr1")]
        for x in self.p:
            x.start()
        self.media = meta.store_media("pic.png", PNG + os.urandom(8))["media_id"]

    def tearDown(self):
        for x in self.p:
            x.stop()

    def form(self, **kw):
        return meta._normalise({**json.loads(json.dumps(FORM)), **kw})

    # ---- the form itself ----
    def test_valid_form(self):
        probs, warns = meta.check(self.form(), DATA, {})
        self.assertEqual(probs, [])
        self.assertEqual(warns, [])
        s = meta.summarise(self.form(), DATA, {})
        self.assertIn('new lead form "Red Sea guide" (4 questions: Full name, Email, Which destination?, Anything else?; higher intent)', s)

    def test_form_rules(self):
        bad = lambda **kw: meta.check(self.form(**kw), DATA, {})[0]  # noqa: E731
        self.assertIn("a lead form needs at least one question", bad(questions=[]))
        self.assertTrue(any("privacy_url" in p for p in bad(privacy_url="")))
        self.assertTrue(any("privacy_url must start with https" in p for p in bad(privacy_url="example.com")))
        self.assertTrue(any("thank_you" in p for p in bad(thank_you={})))
        self.assertTrue(any("thank_you needs url" in p for p in bad(thank_you={"title": "x"})))
        self.assertTrue(any("at least 2 options" in p for p in bad(questions=[{"type": "CUSTOM", "label": "Q", "options": ["one"]}])))
        self.assertTrue(any("needs a label" in p for p in bad(questions=[{"type": "CUSTOM"}])))
        self.assertTrue(any("asked twice" in p for p in bad(questions=["EMAIL", "EMAIL"])))
        self.assertTrue(any("type must be CUSTOM" in p for p in bad(questions=["SHOE_SIZE"])))
        self.assertTrue(any("locale" in p for p in bad(locale="xx")))
        self.assertTrue(any("unknown field" in p for p in bad(leads=[1])))
        warns = meta.check(self.form(questions=["FULL_NAME"]), DATA, {})[1]
        self.assertTrue(any("no email or phone" in w for w in warns))

    def test_form_params(self):
        s = meta.ops_for(self.form())[0]
        self.assertEqual((s["kind"], s["phase"], s["page"]), ("leadform_create", "leadform", "p1"))
        self.assertTrue(s["permanent"])
        p = s["params"]
        qs = json.loads(p["questions"])
        self.assertEqual(qs[0], {"type": "FULL_NAME"})
        self.assertEqual(qs[1], {"type": "EMAIL"})
        self.assertEqual(qs[2]["key"], "which_destination")
        self.assertEqual(qs[2]["options"], [{"value": "Egypt", "key": "egypt"}, {"value": "Maldives", "key": "maldives"}])
        self.assertNotIn("options", qs[3])
        self.assertEqual(json.loads(p["privacy_policy"]), {"url": "https://example.com/privacy/", "link_text": "Privacy policy"})
        self.assertEqual(json.loads(p["thank_you_page"])["website_url"], "https://example.com/")
        self.assertEqual(json.loads(p["context_card"])["title"], "Free guide")
        self.assertEqual(p["is_optimized_for_quality"], "true")
        self.assertEqual(p["locale"], "en_GB")
        self.assertEqual(meta._validate(s), "")  # never a Meta call: a POST would make a real form

    def test_push_creates_with_page_token_and_undo_archives(self):
        calls = []

        def call(method, path, params=None, token=None, **kw):
            calls.append((method, path, params, token))
            return {"id": "999"}
        s = meta.ops_for(self.form())[0]
        s["item"] = "it1"
        ctx = {}
        with mock.patch.object(meta, "get", lambda path, **kw: {"access_token": "PAGE"}), \
                mock.patch.object(meta.meta_api, "call", call):
            rec = meta._do(s, ctx)
            self.assertEqual(ctx["it1"], "999")
            self.assertEqual(rec["undo"], lf.UNDO)
            self.assertEqual(calls[0][:2], ("POST", "p1/leadgen_forms"))
            self.assertEqual(calls[0][3], "PAGE")
            errors = meta._reverse([rec])
            self.assertEqual(errors, [])
            self.assertEqual(calls[1][:3], ("POST", "999", {"status": "ARCHIVED"}))

    def test_draft_grid_shows_new_form(self):
        core.draft(meta.acct())  # make sure the file exists
        with mock.patch.object(meta, "_checks", lambda ch, d, pool: [([], [])] * len(ch)):
            items = meta.add([dict(FORM)])
        try:
            rows = meta.grid("leadforms")
            self.assertEqual(rows[0]["id"], f"d-{items[0]['id']}")
            self.assertEqual(rows[0]["status"], "Draft")
        finally:
            with core._locked(meta.acct()) as dr:
                dr["items"] = []

    # ---- ads with a form ----
    def ad(self, **kw):
        c = {"type": "meta_new_ad", "adset_id": "s1", "name": "Lead ad", "media_id": self.media, "primary_text": "Get the guide",
             "headline": "Free Red Sea guide", "lead_form_id": "111"}
        c.update(kw)
        return meta._normalise(c)

    def test_lead_ad_needs_no_link_and_points_at_form(self):
        self.assertEqual(meta.check(self.ad(), DATA, {})[0], [])
        with mock.patch.object(meta, "_stand_in_media", lambda kind: {"hash": "stand"}):
            s = meta.ops_for(self.ad(), {})[0]
        ld = s["creative"]["object_story_spec"]["link_data"]
        self.assertEqual(ld["call_to_action"], {"type": "SIGN_UP", "value": {"lead_gen_form_id": "111", "link": lf.PLACEHOLDER_LINK}})
        self.assertEqual(ld["link"], lf.PLACEHOLDER_LINK)
        self.assertIn('opens lead form "Old form"', s["line"])
        self.assertIn('lead form "Old form"', meta.summarise(self.ad(), DATA, {}))

    def test_lead_form_set_needs_a_form(self):
        probs = meta.check(self.ad(lead_form_id=None, link="https://example.com/"), DATA, {})[0]
        self.assertTrue(any("give lead_form_id" in p for p in probs), probs)

    def test_form_only_in_lead_form_set(self):
        probs = meta.check(self.ad(adset_id="s2"), DATA, {})[0]
        self.assertTrue(any("only works in an ad set that collects leads" in p for p in probs), probs)

    def test_form_must_exist_and_be_active(self):
        self.assertTrue(any("not on this ad account's Page" in p for p in meta.check(self.ad(lead_form_id="333"), DATA, {})[0]))
        self.assertTrue(any("archived, not active" in p for p in meta.check(self.ad(lead_form_id="222"), DATA, {})[0]))
        self.assertTrue(any("not a new lead form" in p for p in meta.check(self.ad(lead_form_id="d-nope"), DATA, {})[0]))
        self.assertTrue(any("cta for a lead form ad" in p for p in meta.check(self.ad(cta="SHOP_NOW"), DATA, {})[0]))

    def test_copy_of_ad_gets_the_form(self):
        DATA["adsets"][0]["optimization_goal"] = "LEAD_GENERATION"
        s = meta.ops_for(self.ad(media_id=None, from_ad="a1"), {})[0]
        cta = s["creative"]["object_story_spec"]["link_data"]["call_to_action"]
        self.assertEqual(cta["value"]["lead_gen_form_id"], "111")
        self.assertEqual(cta["type"], "LEARN_MORE")  # a copy keeps its own button when lead forms allow it

    def test_whole_funnel_in_one_add_and_push(self):
        """New form + Leads campaign + LEAD_GENERATION ad set + ad, linked by refs; push fills in the real ids in order."""
        changes = [dict(FORM, ref="f1"),
                   {"type": "meta_new_campaign", "ref": "c", "name": "Leads", "objective": "leads"},
                   {"type": "meta_new_adset", "ref": "s", "campaign_id": "d-c", "name": "Set", "daily_budget": 20,
                    "countries": ["GB"], "optimization_goal": "LEAD_GENERATION"},
                   {"type": "meta_new_ad", "adset_id": "d-s", "name": "Ad", "media_id": self.media, "primary_text": "T",
                    "headline": "H", "lead_form_id": "d-f1"}]
        with mock.patch.object(meta, "_min_budget", lambda d: 1.0), mock.patch.object(meta, "_live_campaigns", lambda: []):
            items = meta.add(changes)
            try:
                for it in items:
                    self.assertEqual(it["problems"], [], it["summary"])
                ids = {it["change"]["type"]: it["id"] for it in items}
                self.assertEqual(items[3]["change"]["lead_form_id"], "d-" + ids["meta_leadform"])
                pool = {it["id"]: it for it in items}
                with mock.patch.object(meta, "_stand_in_media", lambda kind: {"hash": "stand"}):
                    steps = [s for it in items for s in meta.ops_for(it["change"], pool)]
                adset_step = next(s for s in steps if s.get("edge") == "adsets")
                self.assertEqual(adset_step["params"]["destination_type"], "ON_AD")
                self.assertEqual(adset_step["params"]["promoted_object"], {"page_id": "p1"})
                ad_step = next(s for s in steps if s["kind"] == "new_ad")
                self.assertEqual(ad_step["lead_form_ref"], ids["meta_leadform"])
                self.assertEqual(ad_step["stand_in"], "image")  # media stand-in already named; form stand-in rides along
                ld = ad_step["creative"]["object_story_spec"]["link_data"]
                self.assertEqual(ld["call_to_action"]["value"]["lead_gen_form_id"], "111")  # the stand-in form for Meta's check
                # push: the ad gets the new form's id
                for s, it in zip(steps, items):
                    s["item"] = it["id"]
                steps.sort(key=lambda s: meta.PHASE.get(s.get("phase"), 3))
                self.assertEqual(steps[0]["kind"], "leadform_create")
                posted = []

                def post(path, params, **kw):
                    posted.append((path, params))
                    if path.endswith("/adimages"):
                        return {"images": {"x": {"hash": "real"}}}
                    return {"id": f"id{len(posted)}"}
                ctx = {}
                with mock.patch.object(meta, "post", post), \
                        mock.patch.object(meta, "get", lambda path, **kw: {"access_token": "PAGE"}), \
                        mock.patch.object(meta.meta_api, "call", lambda *a, **k: {"id": "FORM9"}):
                    for s in steps:
                        meta._do(s, ctx)
                cr = next(p for path, p in posted if path.endswith("/adcreatives"))
                self.assertEqual(cr["object_story_spec"]["link_data"]["call_to_action"]["value"]["lead_gen_form_id"], "FORM9")
            finally:
                with core._locked(meta.acct()) as dr:
                    dr["items"] = []


if __name__ == "__main__":
    unittest.main()
