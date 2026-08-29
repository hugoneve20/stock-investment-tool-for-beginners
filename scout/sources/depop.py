"""Depop demand source.

Depop publishes no public API. The only programmatic routes are the internal
JSON endpoints the website itself calls, and using those for automated
collection is against Depop's terms of service.

This adapter therefore does not scrape. It reads a CSV you export or maintain
by hand, which keeps the pipeline honest: if you want Depop numbers in the
ranking, you supply them.

CSV format (header required):
    term,sold_count,active_count,median_sold_price

Point at it with `[sources] depop_csv = "data/depop.csv"` in config.
"""

from __future__ import annotations

import csv
import logging
from datetime import date
from pathlib import Path

from ..config import Config
from ..models import DemandStats
from .base import SourceUnavailable

log = logging.getLogger(__name__)


class DepopSource:
    name = "depop"

    def __init__(self, cfg: Config):
        self.cfg = cfg
        path = cfg.sources.get("depop_csv", "data/depop.csv")
        self.path = Path(path)
        if not self.path.exists():
            raise SourceUnavailable(
                f"Depop source needs a CSV at {self.path}. Depop has no public API "
                "and scraping it breaks their terms, so this adapter reads figures "
                "you supply. Columns: term,sold_count,active_count,median_sold_price"
            )
        self._rows = self._load()

    def _load(self) -> dict[str, dict[str, str]]:
        with self.path.open(newline="", encoding="utf-8") as fh:
            return {
                (r.get("term") or "").strip().lower(): r
                for r in csv.DictReader(fh)
                if r.get("term")
            }

    def lookup(self, query: str, on: date, lookback_days: int) -> DemandStats | None:
        row = self._rows.get(query.lower())
        if not row:
            return None
        try:
            return DemandStats(
                term=query,
                marketplace="depop",
                observed_on=on,
                sold_count=int(row["sold_count"]),
                active_count=int(row["active_count"]),
                median_sold_price=float(row["median_sold_price"]),
                currency=self.cfg.currency,
                lookback_days=lookback_days,
            )
        except (KeyError, ValueError) as exc:
            log.warning("bad depop row for %r: %s", query, exc)
            return None
