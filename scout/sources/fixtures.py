"""Offline fixture sources.

These exist so the pipeline is runnable, testable and demonstrable the moment
you clone the repo — no API keys, no approvals, no rate limits. The numbers are
plausible rather than real; treat output from these sources as a dry run.

They are also what CI runs against, which keeps the tests deterministic.
"""

from __future__ import annotations

import hashlib
from datetime import date

from ..models import DemandStats, SupplierOffer, TrendSignal

# term -> (rank, views, posts, sold_30d, active, median_sold_gbp, unit_cost, ship)
_CATALOGUE: dict[str, tuple] = {
    "mini waffle maker":      (3,  9_100_000, 4_200, 180, 210, 24.99, 2.10, 0.00),
    "led strip lights":       (7, 22_400_000, 31_000, 640, 2_900, 13.99, 1.35, 0.00),
    "car headrest hook":      (12, 1_800_000, 900, 310, 380, 8.99, 0.42, 0.00),
    "silicone pot strainer":  (18, 2_600_000, 1_400, 95, 120, 11.49, 0.88, 0.00),
    "cloud slippers":         (5, 14_700_000, 22_000, 520, 1_650, 18.99, 3.20, 0.00),
    "sunset projector lamp":  (9,  6_300_000, 8_800, 240, 1_900, 21.99, 4.60, 1.20),
    "magnetic phone mount":   (22, 3_100_000, 2_100, 410, 3_400, 12.99, 1.05, 0.00),
    "heatless curler":        (4, 11_200_000, 17_500, 380, 900, 9.99, 0.75, 0.00),
    "acrylic makeup organiser": (28, 900_000, 600, 70, 850, 16.99, 5.40, 2.10),
    "collapsible water bottle": (31, 1_200_000, 1_100, 45, 620, 10.49, 2.95, 0.00),
}

# Terms the trend source emits that should be filtered out before any lookup.
_JUNK = ["#fyp", "#tiktokmademebuyit", "#nikedunks", "#viral"]


def _jitter(term: str, on: date, spread: float = 0.15) -> float:
    """Deterministic pseudo-random multiplier, stable for a given term+date.

    Deterministic matters: reruns of the same day produce the same digest, so
    the cooldown and history logic can be tested meaningfully.
    """
    seed = hashlib.sha256(f"{term}{on.isoformat()}".encode()).digest()
    unit = int.from_bytes(seed[:4], "big") / 0xFFFFFFFF   # 0..1
    return 1.0 + (unit * 2 - 1) * spread


class FixtureTrendSource:
    name = "fixture-trend"

    def __init__(self, cfg=None):
        self.cfg = cfg

    def fetch(self, on: date, limit: int) -> list[TrendSignal]:
        signals = [
            TrendSignal(
                term=term,
                platform="tiktok",
                observed_on=on,
                rank=meta[0],
                views=int(meta[1] * _jitter(term, on, 0.25)),
                posts=meta[2],
                region="GB",
                source_url="https://ads.tiktok.com/business/creativecenter/",
            )
            for term, meta in _CATALOGUE.items()
        ]
        # Mix in the junk so the filtering stages have something to remove.
        signals += [
            TrendSignal(term=j, platform="tiktok", observed_on=on, rank=i + 1,
                        views=50_000_000, posts=900_000, region="GB")
            for i, j in enumerate(_JUNK)
        ]
        signals.sort(key=lambda s: s.rank or 999)
        return signals[:limit]


class FixtureDemandSource:
    name = "fixture-demand"

    def __init__(self, cfg=None):
        self.cfg = cfg

    def lookup(self, query: str, on: date, lookback_days: int) -> DemandStats | None:
        meta = _CATALOGUE.get(query)
        if not meta:
            return None
        jitter = _jitter(query, on, 0.20)
        return DemandStats(
            term=query,
            marketplace="ebay",
            observed_on=on,
            sold_count=max(0, int(meta[3] * jitter)),
            active_count=max(1, int(meta[4] * _jitter(query + "a", on, 0.10))),
            median_sold_price=round(meta[5], 2),
            currency="GBP",
            lookback_days=lookback_days,
            sample_urls=(f"https://www.ebay.co.uk/sch/i.html?_nkw={query.replace(' ', '+')}&LH_Sold=1",),
        )


class FixtureSupplierSource:
    name = "fixture-supplier"

    def __init__(self, cfg=None):
        self.cfg = cfg

    def search(self, query: str, limit: int = 5) -> list[SupplierOffer]:
        meta = _CATALOGUE.get(query)
        if not meta:
            return []
        base_cost, ship = meta[6], meta[7]
        offers = []
        for i in range(min(limit, 3)):
            markup = 1.0 + i * 0.22          # cheapest first, then pricier alternates
            offers.append(
                SupplierOffer(
                    term=query,
                    supplier="aliexpress",
                    product_id=f"fixture-{abs(hash((query, i))) % 10**10}",
                    title=f"{'2024 New ' if i == 0 else ''}{query.title()} "
                          f"{'Wholesale' if i else 'Dropshipping'}",
                    unit_price=round(base_cost * markup, 2),
                    shipping_price=round(ship, 2),
                    currency="GBP",
                    orders=int(3000 / (i + 1)),
                    rating=round(4.8 - i * 0.15, 1),
                    ship_days=10 + i * 4,
                    url=f"https://www.aliexpress.com/w/wholesale-{query.replace(' ', '-')}.html",
                )
            )
        return offers
