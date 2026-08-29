"""Tests for the money math.

These are the tests that matter most: an error in `price_out` means buying
stock on a margin that was never there.
"""

import unittest
from datetime import date

from scout.config import Config, FeeModel, Thresholds
from scout.models import DemandStats, SupplierOffer, TrendSignal
from scout.scoring import (
    _demand_component, _margin_component, _trend_component,
    build_opportunity, passes_gate, price_out, score,
)


def offer(cost=2.00, ship=0.0, **kw):
    kw.setdefault("orders", 1000)
    kw.setdefault("rating", 4.7)
    kw.setdefault("ship_days", 12)
    return SupplierOffer("t", "aliexpress", "1", "Test Product", cost, ship, **kw)


def demand(sold=100, active=100, price=24.99):
    return DemandStats("t", "ebay", date(2026, 8, 29), sold, active, price)


class PriceOutTests(unittest.TestCase):
    def test_every_cost_line_is_subtracted(self):
        fees = FeeModel()
        c = price_out(24.99, offer(2.00), fees)
        components = (
            c["goods"] + c["marketplace_fee"] + c["payment_fee"] + c["ad_cost"]
            + c["returns_allowance"] + c["vat"] + c["fulfilment"]
        )
        self.assertAlmostEqual(components, c["total_cost"], places=2)
        self.assertAlmostEqual(c["sell_price"] - c["total_cost"], c["unit_profit"], places=2)

    def test_margin_is_profit_over_sale_price(self):
        c = price_out(50.00, offer(5.00), FeeModel())
        self.assertAlmostEqual(c["margin_pct"], c["unit_profit"] / 50.00, places=4)

    def test_shipping_is_included_in_goods_cost(self):
        with_ship = price_out(24.99, offer(2.00, ship=1.50), FeeModel())
        without = price_out(24.99, offer(2.00, ship=0.0), FeeModel())
        self.assertAlmostEqual(with_ship["goods"] - without["goods"], 1.50, places=2)

    def test_vat_reduces_margin_when_registered(self):
        plain = price_out(24.99, offer(2.00), FeeModel())
        vatted = price_out(24.99, offer(2.00), FeeModel(vat_pct=0.20))
        self.assertLess(vatted["margin_pct"], plain["margin_pct"])
        self.assertAlmostEqual(vatted["vat"], 24.99 * 0.20, places=2)

    def test_cheap_items_lose_margin_to_fixed_costs(self):
        """A £9.99 item cannot clear 50% even at near-zero goods cost.

        Fixed fulfilment is £3.70 regardless of price, so it eats 37% of a
        £9.99 sale before any fee or goods cost applies. This is the single
        most useful thing the model tells an operator.
        """
        c = price_out(9.99, offer(0.01), FeeModel())
        self.assertLess(c["margin_pct"], 0.50)

    def test_zero_sale_price_does_not_divide_by_zero(self):
        c = price_out(0.0, offer(1.00), FeeModel())
        self.assertEqual(c["margin_pct"], 0.0)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.t = Thresholds()

    def test_margin_below_floor_is_rejected(self):
        c = price_out(24.99, offer(6.00), FeeModel())
        ok, why = passes_gate(c, demand(), offer(6.00), self.t)
        self.assertFalse(ok)
        self.assertIn("margin", why[0])

    def test_good_item_passes(self):
        o = offer(2.00)
        c = price_out(24.99, o, FeeModel())
        ok, why = passes_gate(c, demand(sold=100, active=100), o, self.t)
        self.assertTrue(ok, why)

    def test_thin_demand_is_rejected(self):
        o = offer(2.00)
        c = price_out(24.99, o, FeeModel())
        ok, why = passes_gate(c, demand(sold=3, active=100), o, self.t)
        self.assertFalse(ok)
        self.assertTrue(any("sold" in w for w in why))

    def test_saturated_market_is_rejected(self):
        o = offer(2.00)
        c = price_out(24.99, o, FeeModel())
        ok, why = passes_gate(c, demand(sold=20, active=5000), o, self.t)
        self.assertFalse(ok)
        self.assertTrue(any("sell-through" in w for w in why))

    def test_slow_supplier_is_rejected(self):
        o = offer(2.00, ship_days=45)
        c = price_out(24.99, o, FeeModel())
        ok, why = passes_gate(c, demand(), o, self.t)
        self.assertFalse(ok)
        self.assertTrue(any("shipping" in w for w in why))

    def test_untrusted_supplier_is_rejected(self):
        o = offer(2.00, rating=3.9, orders=4)
        c = price_out(24.99, o, FeeModel())
        ok, why = passes_gate(c, demand(), o, self.t)
        self.assertFalse(ok)

    def test_all_failures_are_reported_not_just_the_first(self):
        o = offer(9.00, ship_days=60, rating=3.0, orders=1)
        c = price_out(24.99, o, FeeModel())
        ok, why = passes_gate(c, demand(sold=1, active=9000), o, self.t)
        self.assertFalse(ok)
        self.assertGreaterEqual(len(why), 4)


class ComponentTests(unittest.TestCase):
    def test_margin_component_is_zero_at_the_floor(self):
        self.assertEqual(_margin_component(0.50, 0.50), 0.0)

    def test_margin_component_saturates(self):
        self.assertEqual(_margin_component(0.95, 0.50), 1.0)

    def test_demand_component_is_monotonic(self):
        vals = [_demand_component(n) for n in (0, 10, 50, 200, 1000)]
        self.assertEqual(vals, sorted(vals))
        self.assertEqual(vals[0], 0.0)

    def test_demand_component_is_bounded(self):
        self.assertLessEqual(_demand_component(10**9), 1.0)

    def test_trend_component_uses_rank_when_growth_unknown(self):
        no_growth = TrendSignal("t", "tiktok", date(2026, 8, 29), rank=1)
        self.assertGreater(_trend_component(no_growth, 40), 0.9)

    def test_trend_component_rewards_growth(self):
        flat = TrendSignal("t", "tiktok", date(2026, 8, 29), rank=10, growth_7d=0.0)
        rising = TrendSignal("t", "tiktok", date(2026, 8, 29), rank=10, growth_7d=0.9)
        self.assertGreater(_trend_component(rising, 40), _trend_component(flat, 40))

    def test_falling_trend_does_not_go_negative(self):
        falling = TrendSignal("t", "tiktok", date(2026, 8, 29), rank=10, growth_7d=-0.8)
        self.assertGreaterEqual(_trend_component(falling, 40), 0.0)


class ScoreTests(unittest.TestCase):
    def test_score_is_bounded_0_100(self):
        cfg = Config()
        o = offer(0.50)
        c = price_out(99.99, o, cfg.fees)
        t = TrendSignal("t", "tiktok", date(2026, 8, 29), rank=1, growth_7d=5.0)
        total, _ = score(t, demand(sold=99999, active=1), o, c, cfg)
        self.assertLessEqual(total, 100.0)
        self.assertGreaterEqual(total, 0.0)

    def test_build_opportunity_returns_none_when_gate_fails(self):
        cfg = Config()
        t = TrendSignal("t", "tiktok", date(2026, 8, 29), rank=1)
        self.assertIsNone(build_opportunity(t, demand(), offer(9.00), cfg))

    def test_build_opportunity_populates_reasons(self):
        cfg = Config()
        t = TrendSignal("t", "tiktok", date(2026, 8, 29), rank=1, growth_7d=0.5)
        opp = build_opportunity(t, demand(sold=200, active=200), offer(1.50), cfg)
        self.assertIsNotNone(opp)
        self.assertTrue(opp.reasons)
        self.assertGreater(opp.margin_pct, 0.50)


if __name__ == "__main__":
    unittest.main()
