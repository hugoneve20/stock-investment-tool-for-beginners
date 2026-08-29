"""Source adapters.

Each adapter implements one of the three protocols in `base` and is selected
by name in config. Adapters are registered here so config stays declarative.
"""

from __future__ import annotations

from .base import DemandSource, SupplierSource, TrendSource

_TREND: dict[str, str] = {
    "fixture": "scout.sources.fixtures:FixtureTrendSource",
    "tiktok": "scout.sources.tiktok:TikTokCreativeCenterSource",
}
_DEMAND: dict[str, str] = {
    "fixture": "scout.sources.fixtures:FixtureDemandSource",
    "ebay": "scout.sources.ebay:EbaySource",
    "depop": "scout.sources.depop:DepopSource",
}
_SUPPLIER: dict[str, str] = {
    "fixture": "scout.sources.fixtures:FixtureSupplierSource",
    "aliexpress": "scout.sources.aliexpress:AliExpressSource",
}


def _resolve(spec: str):
    module_name, _, attr = spec.partition(":")
    import importlib

    return getattr(importlib.import_module(module_name), attr)


def _load(registry: dict[str, str], name: str, kind: str, cfg):
    if name not in registry:
        raise ValueError(
            f"unknown {kind} source {name!r}; available: {', '.join(sorted(registry))}"
        )
    return _resolve(registry[name])(cfg)


def trend_source(name: str, cfg) -> TrendSource:
    return _load(_TREND, name, "trend", cfg)


def demand_source(name: str, cfg) -> DemandSource:
    return _load(_DEMAND, name, "demand", cfg)


def supplier_source(name: str, cfg) -> SupplierSource:
    return _load(_SUPPLIER, name, "supplier", cfg)


__all__ = [
    "TrendSource", "DemandSource", "SupplierSource",
    "trend_source", "demand_source", "supplier_source",
]
