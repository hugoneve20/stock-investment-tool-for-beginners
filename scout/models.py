"""Core data types passed between pipeline stages.

Every source adapter converts its own wire format into one of these, so the
scoring and reporting stages never need to know where a number came from.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date
from typing import Any


@dataclass(frozen=True)
class TrendSignal:
    """A trending term observed on a social platform on a given day."""

    term: str
    platform: str
    observed_on: date
    rank: int | None = None
    views: int | None = None
    posts: int | None = None
    region: str = "GB"
    # Fraction change vs the previous observation, e.g. 0.42 == +42%.
    growth_7d: float | None = None
    source_url: str | None = None

    def key(self) -> str:
        return f"{self.platform}:{self.term.lower()}"


@dataclass(frozen=True)
class DemandStats:
    """Resale demand for a search term on one marketplace."""

    term: str
    marketplace: str
    observed_on: date
    sold_count: int
    active_count: int
    median_sold_price: float
    currency: str = "GBP"
    lookback_days: int = 30
    sample_urls: tuple[str, ...] = ()
    # True when sold_count was inferred rather than measured (e.g. no eBay
    # Marketplace Insights access). The digest labels these explicitly.
    sold_is_estimate: bool = False

    @property
    def sell_through(self) -> float:
        """Sold divided by total listings seen. 1.0 == everything sells."""
        total = self.sold_count + self.active_count
        if total <= 0:
            return 0.0
        return self.sold_count / total


@dataclass(frozen=True)
class SupplierOffer:
    """A sourceable listing for a product, from a supplier marketplace."""

    term: str
    supplier: str
    product_id: str
    title: str
    unit_price: float
    shipping_price: float = 0.0
    currency: str = "GBP"
    orders: int | None = None
    rating: float | None = None
    ship_days: int | None = None
    url: str | None = None

    @property
    def landed_unit_cost(self) -> float:
        return round(self.unit_price + self.shipping_price, 2)


@dataclass
class Opportunity:
    """A scored, ranked candidate ready for the daily digest."""

    term: str
    trend: TrendSignal
    demand: DemandStats
    offer: SupplierOffer
    sell_price: float
    cost_breakdown: dict[str, float] = field(default_factory=dict)
    unit_profit: float = 0.0
    margin_pct: float = 0.0
    score: float = 0.0
    score_parts: dict[str, float] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)

    def to_row(self) -> dict[str, Any]:
        """Flat dict for SQLite / CSV / JSON export."""
        return {
            "term": self.term,
            "platform": self.trend.platform,
            "marketplace": self.demand.marketplace,
            "supplier": self.offer.supplier,
            "supplier_url": self.offer.url,
            "sold_30d": self.demand.sold_count,
            "sold_is_estimate": self.demand.sold_is_estimate,
            "active": self.demand.active_count,
            "sell_through": round(self.demand.sell_through, 4),
            "sell_price": self.sell_price,
            "unit_cost": self.offer.landed_unit_cost,
            "unit_profit": self.unit_profit,
            "margin_pct": self.margin_pct,
            "score": self.score,
        }

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["trend"]["observed_on"] = self.trend.observed_on.isoformat()
        d["demand"]["observed_on"] = self.demand.observed_on.isoformat()
        return d
