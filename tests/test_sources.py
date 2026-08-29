"""Adapter tests.

These cover the parsing and signing logic — the parts that are pure functions
and can be tested without touching the network. No test here makes an HTTP
request; live API behaviour is verified by running the CLI against real keys.
"""

import unittest
from datetime import date

from scout.config import Config
from scout.sources import demand_source, supplier_source, trend_source
from scout.sources.aliexpress import AliExpressSource, _extract_products, _rating
from scout.sources.base import SourceUnavailable
from scout.sources.ebay import _days_ago_iso, _estimate_sold, _price_of
from scout.sources.tiktok import _dig, _int


class RegistryTests(unittest.TestCase):
    def test_fixture_sources_load_by_name(self):
        cfg = Config()
        self.assertTrue(hasattr(trend_source("fixture", cfg), "fetch"))
        self.assertTrue(hasattr(demand_source("fixture", cfg), "lookup"))
        self.assertTrue(hasattr(supplier_source("fixture", cfg), "search"))

    def test_unknown_name_raises_with_available_options(self):
        with self.assertRaises(ValueError) as ctx:
            trend_source("nope", Config())
        self.assertIn("available", str(ctx.exception))

    def test_live_sources_refuse_without_credentials(self):
        # Guards against a silent no-op run when keys are missing.
        for kind, name in (("demand", "ebay"), ("supplier", "aliexpress")):
            factory = demand_source if kind == "demand" else supplier_source
            with self.assertRaises(SourceUnavailable):
                factory(name, Config())


class FixtureSourceTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config()
        self.on = date(2026, 8, 29)

    def test_trends_are_deterministic_for_a_given_date(self):
        src = trend_source("fixture", self.cfg)
        a = [(s.term, s.views) for s in src.fetch(self.on, 40)]
        b = [(s.term, s.views) for s in src.fetch(self.on, 40)]
        self.assertEqual(a, b)

    def test_trends_change_between_dates(self):
        src = trend_source("fixture", self.cfg)
        a = [s.views for s in src.fetch(date(2026, 8, 29), 40)]
        b = [s.views for s in src.fetch(date(2026, 9, 5), 40)]
        self.assertNotEqual(a, b)

    def test_limit_is_respected(self):
        self.assertEqual(len(trend_source("fixture", self.cfg).fetch(self.on, 5)), 5)

    def test_unknown_query_returns_no_demand(self):
        src = demand_source("fixture", self.cfg)
        self.assertIsNone(src.lookup("nonexistent product", self.on, 30))

    def test_offers_are_cheapest_first(self):
        offers = supplier_source("fixture", self.cfg).search("led strip lights")
        costs = [o.landed_unit_cost for o in offers]
        self.assertEqual(costs, sorted(costs))


class EbayParsingTests(unittest.TestCase):
    def test_reads_active_price_shape(self):
        self.assertEqual(_price_of({"price": {"value": "12.50"}}), 12.50)

    def test_reads_sold_price_shape(self):
        self.assertEqual(_price_of({"lastSoldPrice": {"value": "8.00"}}), 8.00)

    def test_missing_price_is_none(self):
        self.assertIsNone(_price_of({}))
        self.assertIsNone(_price_of({"price": {"value": "not-a-number"}}))

    def test_sold_estimate_is_conservative(self):
        # The estimate must never exceed the active pool it is derived from.
        for active in (0, 10, 1000, 50_000):
            self.assertLessEqual(_estimate_sold(active), active)

    def test_lookback_filter_is_iso_zulu(self):
        stamp = _days_ago_iso(30)
        self.assertTrue(stamp.endswith("Z"))
        self.assertIn("T", stamp)


class AliExpressTests(unittest.TestCase):
    def test_signature_is_stable_and_uppercase_hex(self):
        params = {"app_key": "12345", "method": "m", "timestamp": "1700000000000"}
        sig = AliExpressSource._sign(params, "secret")
        self.assertEqual(sig, AliExpressSource._sign(params, "secret"))
        self.assertEqual(sig, sig.upper())
        self.assertEqual(len(sig), 64)          # sha256 hex

    def test_signature_is_order_independent(self):
        a = AliExpressSource._sign({"b": "2", "a": "1"}, "s")
        b = AliExpressSource._sign({"a": "1", "b": "2"}, "s")
        self.assertEqual(a, b)

    def test_signature_changes_with_secret(self):
        self.assertNotEqual(
            AliExpressSource._sign({"a": "1"}, "one"),
            AliExpressSource._sign({"a": "1"}, "two"))

    def test_percentage_rating_converts_to_five_point_scale(self):
        self.assertAlmostEqual(_rating({"evaluate_rate": "92.5%"}), 4.62, places=2)

    def test_five_point_rating_passes_through(self):
        self.assertEqual(_rating({"evaluate_rate": "4.7"}), 4.7)

    def test_missing_rating_is_none(self):
        self.assertIsNone(_rating({}))
        self.assertIsNone(_rating({"evaluate_rate": "n/a"}))

    def test_products_are_dug_out_of_the_nested_envelope(self):
        payload = {"aliexpress_affiliate_product_query_response":
                   {"resp_result": {"result": {"products":
                    {"product": [{"product_id": 1}, {"product_id": 2}]}}}}}
        self.assertEqual(len(_extract_products(payload)), 2)

    def test_malformed_envelope_returns_empty_list(self):
        self.assertEqual(_extract_products({}), [])
        self.assertEqual(_extract_products({"unexpected": "shape"}), [])


class TikTokHelperTests(unittest.TestCase):
    def test_dig_walks_nested_keys(self):
        self.assertEqual(_dig({"a": {"b": {"c": 1}}}, "a", "b", "c"), 1)

    def test_dig_returns_none_on_missing_path(self):
        self.assertIsNone(_dig({"a": {}}, "a", "b"))
        self.assertIsNone(_dig({"a": 5}, "a", "b"))

    def test_int_coercion_is_forgiving(self):
        self.assertEqual(_int("42"), 42)
        self.assertIsNone(_int(None))
        self.assertIsNone(_int("many"))

    def test_seed_terms_are_used_when_no_network(self):
        cfg = Config()
        cfg.seed_terms = ["mini waffle maker", "led strip lights"]
        from scout.sources.tiktok import TikTokCreativeCenterSource
        src = TikTokCreativeCenterSource(cfg)
        signals = src._from_seed(date(2026, 8, 29), 10)
        self.assertEqual([s.term for s in signals], cfg.seed_terms)


if __name__ == "__main__":
    unittest.main()
