"""Margin arithmetic and opportunity ranking.

Two separate ideas live here and it matters that they stay separate:

* `price_out` answers "what do I actually keep per unit?" It is plain
  arithmetic with no judgement in it, and it is what the 50% margin gate
  is applied to.
* `score` answers "of the things that clear the gate, which should I buy
  first?" That one is a weighted opinion, and the weights are configurable.
"""

from __future__ import annotations

import math

from .config import Config, FeeModel, Thresholds
from .models import DemandStats, Opportunity, SupplierOffer, TrendSignal


def price_out(sell_price: float, offer: SupplierOffer, fees: FeeModel) -> dict[str, float]:
    """Break a sale down into every cost line, ending at profit and margin.

    Returns a dict rather than a tuple so the report can show the operator
    exactly where the money went, which is the difference between a number
    they trust and one they don't.
    """
    goods = offer.landed_unit_cost
    marketplace = sell_price * fees.marketplace_fee_pct
    payment = sell_price * fees.payment_fee_pct + fees.payment_fee_flat
    ads = sell_price * fees.ad_cost_pct
    returns = sell_price * fees.returns_allowance_pct
    vat = sell_price * fees.vat_pct
    fulfilment = fees.packaging_cost + fees.outbound_shipping

    total_cost = goods + marketplace + payment + ads + returns + vat + fulfilment
    profit = sell_price - total_cost
    margin = profit / sell_price if sell_price > 0 else 0.0

    return {
        "sell_price": round(sell_price, 2),
        "goods": round(goods, 2),
        "marketplace_fee": round(marketplace, 2),
        "payment_fee": round(payment, 2),
        "ad_cost": round(ads, 2),
        "returns_allowance": round(returns, 2),
        "vat": round(vat, 2),
        "fulfilment": round(fulfilment, 2),
        "total_cost": round(total_cost, 2),
        "unit_profit": round(profit, 2),
        "margin_pct": round(margin, 4),
    }


def passes_gate(costs: dict[str, float], demand: DemandStats,
                offer: SupplierOffer, t: Thresholds) -> tuple[bool, list[str]]:
    """Apply the hard filters. Returns (passed, reasons_it_failed)."""
    failures: list[str] = []
    if costs["margin_pct"] < t.min_margin_pct:
        failures.append(
            f"margin {costs['margin_pct']:.2%} below {t.min_margin_pct:.2%} floor"
        )
    if costs["unit_profit"] < t.min_unit_profit:
        failures.append(
            f"profit {costs['unit_profit']:.2f} below {t.min_unit_profit:.2f} floor"
        )
    if demand.sold_count < t.min_sold_30d:
        failures.append(
            f"only {demand.sold_count} sold in {demand.lookback_days}d "
            f"(need {t.min_sold_30d})"
        )
    if demand.sell_through < t.min_sell_through:
        failures.append(
            f"sell-through {demand.sell_through:.1%} below "
            f"{t.min_sell_through:.1%} (market looks saturated)"
        )
    if offer.ship_days is not None and offer.ship_days > t.max_ship_days:
        failures.append(f"{offer.ship_days}d shipping exceeds {t.max_ship_days}d")
    if offer.rating is not None and offer.rating < t.min_supplier_rating:
        failures.append(f"supplier rated {offer.rating} below {t.min_supplier_rating}")
    if offer.orders is not None and offer.orders < t.min_supplier_orders:
        failures.append(f"supplier has only {offer.orders} orders")
    return (not failures, failures)


# ---- score components, each normalised to 0..1 --------------------------

def _margin_component(margin_pct: float, floor: float) -> float:
    """Linear from the margin floor up to 75%, where it saturates."""
    ceiling = 0.75
    if margin_pct <= floor:
        return 0.0
    return min(1.0, (margin_pct - floor) / max(ceiling - floor, 0.01))


def _demand_component(sold_count: int) -> float:
    """Log-scaled: 300 sales/month is a strong signal, 3000 is not 10x better."""
    if sold_count <= 0:
        return 0.0
    return min(1.0, math.log10(sold_count + 1) / math.log10(301))


def _trend_component(trend: TrendSignal, trend_limit: int) -> float:
    """Blend week-over-week growth with position in today's trending list."""
    growth = 0.0
    if trend.growth_7d is not None:
        # +100% week over week saturates the growth half of the signal.
        growth = max(0.0, min(1.0, trend.growth_7d))
    rank = 0.0
    if trend.rank is not None and trend_limit > 0:
        rank = max(0.0, 1.0 - (trend.rank - 1) / trend_limit)
    if trend.growth_7d is None:
        return rank
    return 0.6 * growth + 0.4 * rank


def _supply_component(offer: SupplierOffer, t: Thresholds) -> float:
    """Confidence that the supplier will actually deliver."""
    parts: list[float] = []
    if offer.rating is not None:
        parts.append(max(0.0, min(1.0, (offer.rating - 4.0) / 1.0)))
    if offer.orders is not None:
        parts.append(min(1.0, math.log10(offer.orders + 1) / math.log10(5001)))
    if offer.ship_days is not None:
        parts.append(max(0.0, min(1.0, (t.max_ship_days - offer.ship_days) / t.max_ship_days)))
    return sum(parts) / len(parts) if parts else 0.5


def score(trend: TrendSignal, demand: DemandStats, offer: SupplierOffer,
          costs: dict[str, float], cfg: Config) -> tuple[float, dict[str, float]]:
    """Weighted 0-100 opportunity score plus the component breakdown."""
    weights = cfg.weights.normalised()
    parts = {
        "margin": _margin_component(costs["margin_pct"], cfg.thresholds.min_margin_pct),
        "demand": _demand_component(demand.sold_count),
        "trend": _trend_component(trend, cfg.trend_limit),
        "sell_through": max(0.0, min(1.0, demand.sell_through)),
        "supply": _supply_component(offer, cfg.thresholds),
    }
    total = sum(parts[k] * weights[k] for k in weights) * 100
    return round(total, 1), {k: round(v, 3) for k, v in parts.items()}


def build_opportunity(trend: TrendSignal, demand: DemandStats,
                      offer: SupplierOffer, cfg: Config) -> Opportunity | None:
    """Assemble a scored Opportunity, or None if it fails the hard gate."""
    sell_price = demand.median_sold_price
    costs = price_out(sell_price, offer, cfg.fees)
    ok, failures = passes_gate(costs, demand, offer, cfg.thresholds)
    if not ok:
        return None

    total, parts = score(trend, demand, offer, costs, cfg)
    return Opportunity(
        term=demand.term,
        trend=trend,
        demand=demand,
        offer=offer,
        sell_price=sell_price,
        cost_breakdown=costs,
        unit_profit=costs["unit_profit"],
        margin_pct=costs["margin_pct"],
        score=total,
        score_parts=parts,
        reasons=_reasons(trend, demand, offer, costs),
    )


def _reasons(trend: TrendSignal, demand: DemandStats, offer: SupplierOffer,
             costs: dict[str, float]) -> list[str]:
    """Plain-English justification lines for the digest."""
    out = [
        f"{costs['margin_pct']:.0%} margin — £{costs['unit_profit']:.2f} profit "
        f"per unit at a £{costs['sell_price']:.2f} sale price",
        f"{demand.sold_count} sold on {demand.marketplace} in the last "
        f"{demand.lookback_days} days ({demand.sell_through:.0%} sell-through)",
    ]
    if trend.growth_7d is not None:
        out.append(
            f"{trend.platform} interest {trend.growth_7d:+.0%} week over week"
            + (f" (rank #{trend.rank})" if trend.rank else "")
        )
    elif trend.rank is not None:
        out.append(f"ranked #{trend.rank} on {trend.platform} today")
    supply_bits = []
    if offer.rating is not None:
        supply_bits.append(f"{offer.rating}★")
    if offer.orders is not None:
        supply_bits.append(f"{offer.orders} orders")
    if offer.ship_days is not None:
        supply_bits.append(f"{offer.ship_days}d shipping")
    if supply_bits:
        out.append(f"supplier: {', '.join(supply_bits)} at £{offer.landed_unit_cost:.2f}/unit")
    return out
