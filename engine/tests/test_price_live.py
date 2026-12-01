"""Price asset edits pushed live: {"type":"price","edit":true,...} -> one assetOperation update per price asset.

Run from the engine folder:  python3 -m unittest tests/test_price_live.py
No network: Ids.campaign and the live read are faked.
"""
import os as _os, tempfile as _tf
_os.environ["MSTUDIO_HOME"] = _tf.mkdtemp(prefix="mstudio-test-")
_os.environ["MSTUDIO_KEYCHAIN"] = "0"
_os.environ["GAE_EDITOR_DIR"] = _tf.mkdtemp(prefix="gae-editor-test-")

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import live  # noqa: E402

A = "3333333333"
OFFERS = [{"header": "Red Sea", "description": "Liveaboards", "price": {"amountMicros": "578000000", "currencyCode": "USD"},
           "unit": "UNSPECIFIED", "finalUrl": "https://example.com/egypt/"},
          {"header": "Galapagos", "description": "Liveaboards", "price": {"amountMicros": "7140000000", "currencyCode": "USD"},
           "unit": "UNSPECIFIED", "finalUrl": "https://example.com/galapagos/"}]


class FakeIds:
    acct = A

    def __init__(self, rows):
        self.rows = rows
        self.queries = []

    def campaign(self, name):
        return f"customers/{A}/campaigns/101", {"id": "101"}

    def read(self, gaql):
        self.queries.append(gaql)
        return self.rows


def row(aid, offers):
    return {"campaign": {"id": "101"}, "asset": {"id": aid, "priceAsset": {"priceOfferings": offers}}}


class PriceLive(unittest.TestCase):
    def test_updates_only_changed_items_and_keeps_the_rest(self):
        ids = FakeIds([row("9", OFFERS)])
        ops = live.ops_for(ids, {"type": "price", "edit": True, "campaign": "Brand", "prices": {"Galapagos": 5150, "Red Sea": 578}}, False)
        self.assertEqual(len(ops), 1)
        upd = ops[0]["op"]["assetOperation"]
        self.assertEqual(upd["updateMask"], "priceAsset.priceOfferings")
        new = upd["update"]["priceAsset"]["priceOfferings"]
        self.assertEqual(new[1]["price"]["amountMicros"], "5150000000")
        self.assertEqual(new[0], OFFERS[0])  # unchanged item written back as it was
        self.assertEqual(new[1]["finalUrl"], OFFERS[1]["finalUrl"])
        undo = ops[0]["undo"]["assetOperation"]["update"]["priceAsset"]["priceOfferings"]
        self.assertEqual(undo, OFFERS)
        self.assertIn("Galapagos 7140.00 -> 5150.00", ops[0]["line"])
        self.assertNotIn("Red Sea", ops[0]["line"])
        self.assertIn("campaign.id = 101", ids.queries[0])
        self.assertIn("SELECT campaign.id,", ids.queries[0])

    def test_no_change_no_op(self):
        ids = FakeIds([row("9", OFFERS)])
        self.assertEqual(live.ops_for(ids, {"type": "price", "edit": True, "campaign": "Brand", "prices": {"Red Sea": 578}}, False), [])

    def test_unknown_header_is_refused(self):
        ids = FakeIds([row("9", OFFERS)])
        with self.assertRaises(ValueError):
            live.ops_for(ids, {"type": "price", "edit": True, "campaign": "Brand", "prices": {"Galapagos": 5150, "Palau": 4004}}, False)

    def test_no_price_asset_is_refused(self):
        with self.assertRaises(ValueError):
            live.ops_for(FakeIds([]), {"type": "price", "edit": True, "campaign": "Brand", "prices": {"Galapagos": 5150}}, False)

    def test_account_level(self):
        ids = FakeIds([{"asset": {"id": "7", "priceAsset": {"priceOfferings": OFFERS}}}])
        ops = live.ops_for(ids, {"type": "price", "edit": True, "level": "account", "prices": {"Galapagos": 5150}}, False)
        self.assertEqual(len(ops), 1)
        self.assertIn("FROM customer_asset", ids.queries[0])


if __name__ == "__main__":
    unittest.main()


class PreviewProgress(unittest.TestCase):
    """plan(progress=...) follows every change: waiting -> checking -> done/failed, with Google's validation last."""

    def _run(self, items, ok=True):
        calls = []
        fake_ids = FakeIds([row("9", OFFERS)])
        with mock.patch.object(live, "Ids", lambda *a, **k: fake_ids), \
                mock.patch.object(live, "_plan_experiments", lambda *a, **k: live.experiments.empty()), \
                mock.patch.object(live, "BATCH_READS", False), \
                mock.patch.object(live.core, "check", lambda c, acct: ([], [])), \
                mock.patch.object(live.core.audiences, "refusals", lambda *a: []), \
                mock.patch.object(live, "mutate", lambda acct, ops, apply: (ok, [] if ok else [{"index": 0, "message": "no"}])):
            res = live.plan(A, items=items, progress=lambda *a: calls.append(a))
        return res, calls

    def test_states_per_item(self):
        items = [{"id": "p1", "summary": "Price on Brand", "by": "claude",
                  "change": {"type": "price", "edit": True, "campaign": "Brand", "prices": {"Galapagos": 5150}}}]
        res, calls = self._run(items)
        states = [c[4] for c in calls if c[3] == "p1" and c[4]]
        self.assertEqual(states, ["waiting", "checking", "done"])
        self.assertTrue(any("Google is validating" in (c[2] or "") for c in calls))
        self.assertEqual(calls[-1][0], calls[-1][1])  # ends at done == total
        self.assertTrue(res["ok"])

    def test_google_refusal_marks_failed(self):
        items = [{"id": "p1", "summary": "Price on Brand", "by": "claude",
                  "change": {"type": "price", "edit": True, "campaign": "Brand", "prices": {"Galapagos": 5150}}}]
        res, calls = self._run(items, ok=False)
        self.assertEqual([c[4] for c in calls if c[3] == "p1" and c[4]][-1], "failed")
        self.assertIn("need a fix", calls[-1][2])

    def test_progress_errors_never_break_the_check(self):
        items = [{"id": "p1", "summary": "x", "by": "claude",
                  "change": {"type": "price", "edit": True, "campaign": "Brand", "prices": {"Galapagos": 5150}}}]
        fake_ids = FakeIds([row("9", OFFERS)])
        with mock.patch.object(live, "Ids", lambda *a, **k: fake_ids), \
                mock.patch.object(live, "_plan_experiments", lambda *a, **k: live.experiments.empty()), \
                mock.patch.object(live, "BATCH_READS", False), \
                mock.patch.object(live.core, "check", lambda c, acct: ([], [])), \
                mock.patch.object(live.core.audiences, "refusals", lambda *a: []), \
                mock.patch.object(live, "mutate", lambda acct, ops, apply: (True, [])):
            res = live.plan(A, items=items, progress=lambda *a: 1 / 0)
        self.assertTrue(res["ok"])
