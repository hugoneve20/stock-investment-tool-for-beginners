"""Protocols every source adapter implements.

Keeping these narrow is what lets the pipeline run against fixtures in CI and
against live APIs in production without any branching in the pipeline itself.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol, runtime_checkable

from ..models import DemandStats, SupplierOffer, TrendSignal


class SourceUnavailable(RuntimeError):
    """Raised when an adapter cannot run — missing credentials, API refusal.

    The pipeline treats this as a skip-with-warning rather than a crash, so one
    dead source does not lose you the whole morning's digest.
    """


@runtime_checkable
class TrendSource(Protocol):
    name: str

    def fetch(self, on: date, limit: int) -> list[TrendSignal]:
        """Return today's trending terms, best first."""


@runtime_checkable
class DemandSource(Protocol):
    name: str

    def lookup(self, query: str, on: date, lookback_days: int) -> DemandStats | None:
        """Return resale demand for a query, or None if there is no data."""


@runtime_checkable
class SupplierSource(Protocol):
    name: str

    def search(self, query: str, limit: int = 5) -> list[SupplierOffer]:
        """Return sourceable offers for a query, cheapest credible first."""
