"""Pipeline orchestration.

The daily run in one pass:

    trends -> filter -> demand -> supply -> margin gate -> rank -> digest

Each stage records why candidates dropped out, because "no results today" is a
useless answer to wake up to. The RunReport carries those counts so the digest
can tell you whether nothing trended, nothing had demand, or everything failed
the margin test — three very different problems.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta

from .config import Config
from .matching import is_noise, is_restricted, same_product, to_query
from .models import Opportunity, SupplierOffer, TrendSignal
from .scoring import build_opportunity, passes_gate, price_out
from .sources import demand_source, supplier_source, trend_source
from .sources.base import SourceUnavailable
from .storage import Store

log = logging.getLogger(__name__)


@dataclass
class RunReport:
    """What happened on a run, including everything that got dropped."""

    run_date: date
    picks: list[Opportunity] = field(default_factory=list)
    considered: list[Opportunity] = field(default_factory=list)
    trends_seen: int = 0
    filtered_noise: int = 0
    filtered_restricted: int = 0
    no_demand: int = 0
    no_supplier: int = 0
    failed_gate: list[tuple[str, list[str]]] = field(default_factory=list)
    skipped_cooldown: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def funnel(self) -> list[tuple[str, int]]:
        return [
            ("trending terms pulled", self.trends_seen),
            ("dropped as noise", -self.filtered_noise),
            ("dropped as restricted", -self.filtered_restricted),
            ("no resale demand data", -self.no_demand),
            ("no matching supplier", -self.no_supplier),
            ("failed margin/demand gate", -len(self.failed_gate)),
            ("already suggested recently", -self.skipped_cooldown),
            ("qualified", len(self.considered)),
        ]


def run(cfg: Config, store: Store, on: date | None = None) -> RunReport:
    on = on or date.today()
    report = RunReport(run_date=on)

    signals = _fetch_trends(cfg, on, report)
    if not signals:
        return report
    report.trends_seen = len(signals)

    store.record_trends(signals)
    signals = _attach_growth(signals, store, on)

    demand = _open_source(demand_source, cfg.sources.get("demand", "fixture"),
                          cfg, "demand", report)
    supply = _open_source(supplier_source, cfg.sources.get("supplier", "fixture"),
                          cfg, "supplier", report)
    if demand is None or supply is None:
        return report

    cooldown_since = on - timedelta(days=cfg.cooldown_days)
    recent = store.recently_suggested(cooldown_since)
    rejected = {t for t, s in store.decisions().items() if s == "rejected"}

    for signal in signals:
        term = signal.term
        if is_noise(term):
            report.filtered_noise += 1
            continue
        if is_restricted(term, cfg.blocklist):
            report.filtered_restricted += 1
            continue

        query = to_query(term, cfg.aliases)
        if query in rejected:
            continue

        stats = demand.lookup(query, on, cfg.lookback_days)
        if stats is None:
            report.no_demand += 1
            continue

        offer = _best_offer(supply, query, stats.median_sold_price, cfg)
        if offer is None:
            report.no_supplier += 1
            continue

        opp = build_opportunity(signal, stats, offer, cfg)
        if opp is None:
            costs = price_out(stats.median_sold_price, offer, cfg.fees)
            _, why = passes_gate(costs, stats, offer, cfg.thresholds)
            report.failed_gate.append((query, why))
            continue

        if query in recent:
            report.skipped_cooldown += 1
            continue

        report.considered.append(opp)

    report.considered.sort(key=lambda o: o.score, reverse=True)
    report.picks = report.considered[: cfg.top_n]
    store.record_suggestions(report.picks, on)
    return report


# ---- stages -------------------------------------------------------------

def _fetch_trends(cfg: Config, on: date, report: RunReport) -> list[TrendSignal]:
    src = _open_source(trend_source, cfg.sources.get("trend", "fixture"),
                       cfg, "trend", report)
    if src is None:
        return []
    try:
        return src.fetch(on, cfg.trend_limit)
    except SourceUnavailable as exc:
        report.warnings.append(f"trend source unavailable: {exc}")
        return []
    except Exception as exc:
        report.warnings.append(f"trend source failed: {exc}")
        log.exception("trend fetch failed")
        return []


def _open_source(factory, name: str, cfg: Config, kind: str, report: RunReport):
    """Construct a source, downgrading a missing-credentials failure to a warning."""
    try:
        return factory(name, cfg)
    except SourceUnavailable as exc:
        report.warnings.append(f"{kind} source '{name}' unavailable: {exc}")
        return None
    except Exception as exc:
        report.warnings.append(f"{kind} source '{name}' failed to start: {exc}")
        log.exception("%s source failed to start", kind)
        return None


def _attach_growth(signals: list[TrendSignal], store: Store,
                   on: date) -> list[TrendSignal]:
    """Fill in growth_7d by comparing today's views with the stored history.

    Runs after `record_trends` but queries strictly earlier dates, so today's
    own row cannot contaminate its own growth figure.
    """
    out = []
    for s in signals:
        if s.growth_7d is not None or s.views is None:
            out.append(s)
            continue
        prev = store.previous_views(s.term, s.platform, on)
        growth = None
        if prev and prev > 0:
            growth = (s.views - prev) / prev
        out.append(TrendSignal(
            term=s.term, platform=s.platform, observed_on=s.observed_on,
            rank=s.rank, views=s.views, posts=s.posts, region=s.region,
            growth_7d=growth, source_url=s.source_url,
        ))
    return out


def _best_offer(supply, query: str, sell_price: float,
                cfg: Config) -> SupplierOffer | None:
    """Pick the cheapest offer that plausibly is the product we searched for.

    Cheapest-that-matches, not cheapest outright: supplier search returns
    accessories and single components for the same keywords, and buying a
    phone-case *insert* because it costs 40p is how you end up with 200 useless
    units in a spare room.
    """
    try:
        offers = supply.search(query, limit=8)
    except Exception as exc:
        log.warning("supplier search failed for %r: %s", query, exc)
        return None

    matching = [o for o in offers if same_product(query, o.title)]
    candidates = matching or offers
    if not candidates:
        return None

    # Guard against decoys priced far below the category norm.
    plausible = [o for o in candidates if o.landed_unit_cost >= sell_price * 0.02]
    return min(plausible or candidates, key=lambda o: o.landed_unit_cost)
