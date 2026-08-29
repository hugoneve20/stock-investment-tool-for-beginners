import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from scout.models import DemandStats, Opportunity, SupplierOffer, TrendSignal
from scout.storage import Store


def opp(term="widget", score=70.0, margin=0.55):
    t = TrendSignal(term, "tiktok", date(2026, 8, 29), rank=1)
    d = DemandStats(term, "ebay", date(2026, 8, 29), 100, 100, 20.0)
    o = SupplierOffer(term, "aliexpress", "1", "Widget", 2.0)
    return Opportunity(term=term, trend=t, demand=d, offer=o, sell_price=20.0,
                       margin_pct=margin, score=score, unit_profit=11.0)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.dir.name) / "test.db")

    def tearDown(self):
        self.dir.cleanup()

    def test_schema_is_created_on_init(self):
        self.assertEqual(self.store.history(), [])

    def test_trend_history_roundtrip(self):
        today = date(2026, 8, 29)
        self.store.record_trends([
            TrendSignal("widget", "tiktok", today - timedelta(days=3), views=1000),
        ])
        self.assertEqual(
            self.store.previous_views("widget", "tiktok", today), 1000)

    def test_previous_views_ignores_observations_outside_the_window(self):
        today = date(2026, 8, 29)
        self.store.record_trends([
            TrendSignal("widget", "tiktok", today - timedelta(days=30), views=500),
        ])
        self.assertIsNone(self.store.previous_views("widget", "tiktok", today))

    def test_previous_views_ignores_today(self):
        """Today's own row must not be used to compute today's growth."""
        today = date(2026, 8, 29)
        self.store.record_trends([TrendSignal("widget", "tiktok", today, views=999)])
        self.assertIsNone(self.store.previous_views("widget", "tiktok", today))

    def test_recording_the_same_day_twice_does_not_duplicate(self):
        today = date(2026, 8, 29)
        sig = TrendSignal("widget", "tiktok", today, views=100)
        self.store.record_trends([sig, sig])
        self.store.record_trends([sig])
        self.assertIsNone(self.store.previous_views("widget", "tiktok", today))

    def test_suggestions_are_recorded_and_read_back(self):
        today = date(2026, 8, 29)
        self.store.record_suggestions([opp()], today)
        rows = self.store.history()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["term"], "widget")

    def test_cooldown_window_filters_by_date(self):
        today = date(2026, 8, 29)
        self.store.record_suggestions([opp()], today - timedelta(days=20))
        self.assertEqual(
            self.store.recently_suggested(today - timedelta(days=14)), set())
        self.assertEqual(
            self.store.recently_suggested(today - timedelta(days=30)), {"widget"})

    def test_decisions_roundtrip(self):
        self.store.set_decision("widget", "rejected", "too heavy to post")
        self.assertEqual(self.store.decisions()["widget"], "rejected")
        self.assertEqual(self.store.decisions(status="ordered"), {})

    def test_decision_is_updated_not_duplicated(self):
        self.store.set_decision("widget", "watching")
        self.store.set_decision("widget", "ordered")
        self.assertEqual(self.store.decisions(), {"widget": "ordered"})


if __name__ == "__main__":
    unittest.main()
