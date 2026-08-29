import tempfile
import unittest
from datetime import date
from pathlib import Path

from scout.config import Config, ConfigError
from scout.models import DemandStats, Opportunity, SupplierOffer, TrendSignal
from scout.pipeline import RunReport
from scout.report import subject, to_html, to_markdown, write_files
from scout.scoring import price_out


def sample_opp(estimate=False):
    cfg = Config()
    t = TrendSignal("mini waffle maker", "tiktok", date(2026, 8, 29),
                    rank=3, views=9_000_000, growth_7d=0.62)
    d = DemandStats("mini waffle maker", "ebay", date(2026, 8, 29), 180, 210,
                    24.99, sold_is_estimate=estimate)
    o = SupplierOffer("mini waffle maker", "aliexpress", "1", "Mini Waffle Maker",
                      2.10, 0.0, orders=3000, rating=4.8, ship_days=10,
                      url="https://example.com/p/1")
    costs = price_out(24.99, o, cfg.fees)
    return Opportunity(term=d.term, trend=t, demand=d, offer=o, sell_price=24.99,
                       cost_breakdown=costs, unit_profit=costs["unit_profit"],
                       margin_pct=costs["margin_pct"], score=61.0,
                       reasons=["53% margin", "180 sold"])


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config()
        self.rep = RunReport(run_date=date(2026, 8, 29), trends_seen=14)
        self.rep.picks = [sample_opp()]
        self.rep.considered = list(self.rep.picks)

    def test_subject_names_the_top_pick(self):
        self.assertIn("mini waffle maker", subject(self.rep, self.cfg))

    def test_subject_handles_an_empty_day(self):
        empty = RunReport(run_date=date(2026, 8, 29))
        self.assertIn("nothing", subject(empty, self.cfg).lower())

    def test_markdown_contains_the_decision_and_the_money(self):
        md = to_markdown(self.rep, self.cfg)
        self.assertIn("mini waffle maker", md)
        self.assertIn("£2.10", md)
        self.assertIn("£24.99", md)

    def test_markdown_singular_heading_for_one_pick(self):
        self.assertIn("Order this one", to_markdown(self.rep, self.cfg))

    def test_markdown_plural_heading_for_several(self):
        self.rep.picks = [sample_opp(), sample_opp()]
        self.assertIn("Order these 2", to_markdown(self.rep, self.cfg))

    def test_estimated_sold_counts_are_labelled(self):
        self.rep.picks = [sample_opp(estimate=True)]
        self.assertIn("estimate", to_markdown(self.rep, self.cfg).lower())

    def test_empty_day_explains_itself(self):
        empty = RunReport(run_date=date(2026, 8, 29), trends_seen=10)
        md = to_markdown(empty, self.cfg)
        self.assertIn("Nothing to order", md)
        self.assertIn("Funnel", md)

    def test_warnings_are_surfaced(self):
        self.rep.warnings = ["eBay Insights denied"]
        self.assertIn("eBay Insights denied", to_markdown(self.rep, self.cfg))

    def test_rejections_are_listed_with_reasons(self):
        self.rep.failed_gate = [("cloud slippers", ["margin 39% below 50% floor"])]
        self.assertIn("cloud slippers", to_markdown(self.rep, self.cfg))

    def test_html_escapes_untrusted_text(self):
        opp = sample_opp()
        opp.term = "<script>alert(1)</script>"
        self.rep.picks = [opp]
        html_out = to_html(self.rep, self.cfg)
        self.assertNotIn("<script>alert(1)</script>", html_out)
        self.assertIn("&lt;script&gt;", html_out)

    def test_write_files_produces_all_three_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.cfg.report_dir = Path(tmp)
            paths = write_files(self.rep, self.cfg)
            for kind in ("markdown", "html", "json"):
                self.assertTrue(paths[kind].exists(), kind)
                self.assertGreater(paths[kind].stat().st_size, 0)


class ConfigTests(unittest.TestCase):
    def test_defaults_load_without_a_file(self):
        cfg = Config.load("does-not-exist.toml")
        self.assertEqual(cfg.currency, "GBP")
        self.assertEqual(cfg.thresholds.min_margin_pct, 0.50)

    def test_weights_normalise_to_one(self):
        self.assertAlmostEqual(sum(Config().weights.normalised().values()), 1.0)

    def test_zero_weights_are_rejected(self):
        cfg = Config()
        cfg.weights.margin = cfg.weights.demand = cfg.weights.trend = 0
        cfg.weights.sell_through = cfg.weights.supply = 0
        with self.assertRaises(ConfigError):
            cfg.weights.normalised()

    def test_unknown_option_is_a_clear_error(self):
        with self.assertRaises(ConfigError) as ctx:
            Config.from_dict({"thresholds": {"min_margin_percent": 0.5}})
        self.assertIn("min_margin_percent", str(ctx.exception))

    def test_from_dict_reads_every_section(self):
        cfg = Config.from_dict({
            "general": {"region": "US", "currency": "USD", "top_n": 5},
            "sources": {"trend": "tiktok"},
            "thresholds": {"min_margin_pct": 0.4},
            "fees": {"marketplace_fee_pct": 0.10},
            "trends": {"seed_terms": ["widget"]},
            "aliases": {"Cloud Slippers": "pillow slides"},
            "blocklist": {"terms": ["Crystal"]},
        })
        self.assertEqual(cfg.region, "US")
        self.assertEqual(cfg.top_n, 5)
        self.assertEqual(cfg.sources["trend"], "tiktok")
        self.assertEqual(cfg.thresholds.min_margin_pct, 0.4)
        self.assertEqual(cfg.fees.marketplace_fee_pct, 0.10)
        self.assertEqual(cfg.seed_terms, ["widget"])
        self.assertEqual(cfg.aliases["cloud slippers"], "pillow slides")
        self.assertEqual(cfg.blocklist, ["crystal"])

    def test_missing_required_secret_raises(self):
        with self.assertRaises(ConfigError):
            Config.secret("DEFINITELY_NOT_SET_12345", required=True)


if __name__ == "__main__":
    unittest.main()
