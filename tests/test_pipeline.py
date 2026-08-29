"""End-to-end pipeline behaviour, driven entirely by fixture sources."""

import logging
import tempfile
import unittest
from datetime import date
from pathlib import Path

from scout.config import Config
from scout.pipeline import _best_offer, run
from scout.models import SupplierOffer
from scout.storage import Store


class FakeSupply:
    def __init__(self, offers):
        self._offers = offers

    def search(self, query, limit=8):
        return self._offers


class ExplodingSupply:
    def search(self, query, limit=8):
        raise RuntimeError("supplier API is down")


def make_cfg(tmp: Path) -> Config:
    cfg = Config()
    cfg.db_path = tmp / "scout.db"
    cfg.report_dir = tmp / "reports"
    return cfg


class PipelineTests(unittest.TestCase):
    def setUp(self):
        # The pipeline logs handled failures at exception level by design;
        # keep that noise out of the test output.
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.dir.name)
        self.cfg = make_cfg(self.tmp)
        self.store = Store(self.cfg.db_path)

    def tearDown(self):
        self.dir.cleanup()

    def test_run_produces_picks_from_fixtures(self):
        rep = run(self.cfg, self.store, date(2026, 8, 29))
        self.assertTrue(rep.picks)
        self.assertLessEqual(len(rep.picks), self.cfg.top_n)

    def test_every_pick_clears_the_margin_floor(self):
        rep = run(self.cfg, self.store, date(2026, 8, 29))
        for pick in rep.picks:
            self.assertGreaterEqual(pick.margin_pct, self.cfg.thresholds.min_margin_pct)

    def test_picks_are_ordered_by_score(self):
        self.cfg.top_n = 10
        rep = run(self.cfg, self.store, date(2026, 8, 29))
        scores = [p.score for p in rep.picks]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_noise_and_restricted_terms_are_filtered(self):
        rep = run(self.cfg, self.store, date(2026, 8, 29))
        self.assertGreater(rep.filtered_noise, 0)
        self.assertGreater(rep.filtered_restricted, 0)
        for pick in rep.picks:
            self.assertNotIn("fyp", pick.term)

    def test_rejections_carry_a_reason(self):
        rep = run(self.cfg, self.store, date(2026, 8, 29))
        self.assertTrue(rep.failed_gate)
        for term, reasons in rep.failed_gate:
            self.assertTrue(reasons, f"{term} was rejected with no reason")

    def test_cooldown_suppresses_a_repeat_suggestion(self):
        first = run(self.cfg, self.store, date(2026, 8, 29))
        self.assertTrue(first.picks)
        # Same day + 1: the cooldown window still covers yesterday's picks.
        second = run(self.cfg, self.store, date(2026, 8, 30))
        repeated = {p.term for p in first.picks} & {p.term for p in second.picks}
        self.assertEqual(repeated, set(), "cooldown failed to suppress a repeat")

    def test_rejected_decision_removes_a_term_permanently(self):
        rep = run(self.cfg, self.store, date(2026, 8, 29))
        term = rep.picks[0].term
        self.store.set_decision(term, "rejected")
        later = run(self.cfg, self.store, date(2027, 1, 1))
        self.assertNotIn(term, {p.term for p in later.picks})

    def test_growth_is_computed_from_history_not_today(self):
        # Disable the cooldown, otherwise the only qualifying term is
        # suppressed on the second run and there is nothing to inspect.
        self.cfg.cooldown_days = 0
        run(self.cfg, self.store, date(2026, 8, 29))
        rep = run(self.cfg, self.store, date(2026, 8, 31))
        growths = [p.trend.growth_7d for p in rep.considered]
        self.assertTrue(any(g is not None for g in growths),
                        "no growth figure was derived from stored history")

    def test_funnel_accounts_for_every_trend(self):
        rep = run(self.cfg, self.store, date(2026, 8, 29))
        accounted = (rep.filtered_noise + rep.filtered_restricted + rep.no_demand
                     + rep.no_supplier + len(rep.failed_gate)
                     + rep.skipped_cooldown + len(rep.considered))
        self.assertEqual(accounted, rep.trends_seen)

    def test_unknown_source_name_is_a_warning_not_a_crash(self):
        self.cfg.sources["demand"] = "does-not-exist"
        rep = run(self.cfg, self.store, date(2026, 8, 29))
        self.assertEqual(rep.picks, [])
        self.assertTrue(any("unavailable" in w or "failed" in w for w in rep.warnings))


class BestOfferTests(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.cfg = Config()

    def test_prefers_a_title_that_matches_the_query(self):
        offers = [
            SupplierOffer("q", "ali", "1", "Phone Screen Protector", 0.30),
            SupplierOffer("q", "ali", "2", "Magnetic Phone Mount Car Holder", 1.20),
        ]
        best = _best_offer(FakeSupply(offers), "magnetic phone mount", 12.99, self.cfg)
        self.assertEqual(best.product_id, "2")

    def test_rejects_implausibly_cheap_decoys(self):
        offers = [
            SupplierOffer("q", "ali", "1", "Mini Waffle Maker Spare Plate", 0.05),
            SupplierOffer("q", "ali", "2", "Mini Waffle Maker Machine", 2.10),
        ]
        best = _best_offer(FakeSupply(offers), "mini waffle maker", 24.99, self.cfg)
        self.assertEqual(best.product_id, "2")

    def test_supplier_failure_returns_none(self):
        self.assertIsNone(_best_offer(ExplodingSupply(), "x", 10.0, self.cfg))

    def test_no_offers_returns_none(self):
        self.assertIsNone(_best_offer(FakeSupply([]), "x", 10.0, self.cfg))


if __name__ == "__main__":
    unittest.main()
