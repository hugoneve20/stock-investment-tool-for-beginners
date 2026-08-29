"""Configuration loading.

Config lives in a TOML file; anything secret (API keys, SMTP password) comes
from the environment so credentials never land in the repo.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path("config.toml")


class ConfigError(RuntimeError):
    """Raised when the config file is missing required values."""


@dataclass
class FeeModel:
    """Everything that eats into the sale price besides the goods themselves.

    Rates are fractions of the sale price; flat amounts are per order in the
    report currency.
    """

    marketplace_fee_pct: float = 0.128       # eBay UK final value fee, typical
    payment_fee_pct: float = 0.029           # card / PayPal processing
    payment_fee_flat: float = 0.30
    packaging_cost: float = 0.45
    outbound_shipping: float = 2.95          # what it costs you to post it
    ad_cost_pct: float = 0.05                # promoted listings / paid social
    returns_allowance_pct: float = 0.03      # expected refund + loss rate
    vat_pct: float = 0.0                     # set to 0.20 if VAT registered

    def total_variable_pct(self) -> float:
        return (
            self.marketplace_fee_pct
            + self.payment_fee_pct
            + self.ad_cost_pct
            + self.returns_allowance_pct
            + self.vat_pct
        )

    def total_flat(self) -> float:
        return self.payment_fee_flat + self.packaging_cost + self.outbound_shipping


@dataclass
class Thresholds:
    min_margin_pct: float = 0.50     # the "50%+ margin" gate
    min_sold_30d: int = 15           # demand proof floor
    min_sell_through: float = 0.25   # avoid saturated niches
    min_unit_profit: float = 4.00    # skip pennies-per-sale items
    max_ship_days: int = 21
    min_supplier_rating: float = 4.4
    min_supplier_orders: int = 50


@dataclass
class Weights:
    """Relative pull of each factor in the 0-100 opportunity score."""

    margin: float = 0.30
    demand: float = 0.25
    trend: float = 0.20
    sell_through: float = 0.15
    supply: float = 0.10

    def normalised(self) -> dict[str, float]:
        raw = {
            "margin": self.margin,
            "demand": self.demand,
            "trend": self.trend,
            "sell_through": self.sell_through,
            "supply": self.supply,
        }
        total = sum(raw.values())
        if total <= 0:
            raise ConfigError("scoring weights must sum to more than zero")
        return {k: v / total for k, v in raw.items()}


@dataclass
class Config:
    region: str = "GB"
    currency: str = "GBP"
    top_n: int = 3                      # the "order these 3 items" count
    trend_limit: int = 40               # hashtags pulled per day
    lookback_days: int = 30
    db_path: Path = Path("data/scout.db")
    report_dir: Path = Path("data/reports")
    cooldown_days: int = 14             # don't re-suggest a recent pick
    sources: dict[str, str] = field(default_factory=lambda: {
        "trend": "fixture",
        "demand": "fixture",
        "supplier": "fixture",
    })
    fees: FeeModel = field(default_factory=FeeModel)
    thresholds: Thresholds = field(default_factory=Thresholds)
    weights: Weights = field(default_factory=Weights)
    seed_terms: list[str] = field(default_factory=list)
    aliases: dict[str, str] = field(default_factory=dict)
    blocklist: list[str] = field(default_factory=list)
    notify: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        path = Path(path) if path else DEFAULT_CONFIG_PATH
        if not path.exists():
            # A missing config is fine: defaults run the whole pipeline offline.
            return cls()
        with path.open("rb") as fh:
            raw = tomllib.load(fh)
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Config":
        cfg = cls()
        general = raw.get("general", {})
        cfg.region = general.get("region", cfg.region)
        cfg.currency = general.get("currency", cfg.currency)
        cfg.top_n = int(general.get("top_n", cfg.top_n))
        cfg.trend_limit = int(general.get("trend_limit", cfg.trend_limit))
        cfg.lookback_days = int(general.get("lookback_days", cfg.lookback_days))
        cfg.cooldown_days = int(general.get("cooldown_days", cfg.cooldown_days))
        cfg.db_path = Path(general.get("db_path", cfg.db_path))
        cfg.report_dir = Path(general.get("report_dir", cfg.report_dir))

        cfg.sources = {**cfg.sources, **raw.get("sources", {})}
        cfg.fees = _build(FeeModel, raw.get("fees", {}))
        cfg.thresholds = _build(Thresholds, raw.get("thresholds", {}))
        cfg.weights = _build(Weights, raw.get("weights", {}))
        cfg.seed_terms = list(raw.get("trends", {}).get("seed_terms", []))
        cfg.aliases = {k.lower(): v for k, v in raw.get("aliases", {}).items()}
        cfg.blocklist = [t.lower() for t in raw.get("blocklist", {}).get("terms", [])]
        cfg.notify = raw.get("notify", {})
        return cfg

    @staticmethod
    def secret(name: str, required: bool = False) -> str | None:
        val = os.environ.get(name)
        if required and not val:
            raise ConfigError(
                f"missing required environment variable {name!r}; "
                "see .env.example for the full list"
            )
        return val


def _build(cls_: type, values: dict[str, Any]):
    """Instantiate a dataclass from a dict, ignoring unknown keys."""
    known = {f for f in cls_.__dataclass_fields__}  # type: ignore[attr-defined]
    unknown = set(values) - known
    if unknown:
        raise ConfigError(
            f"unknown {cls_.__name__} option(s): {', '.join(sorted(unknown))}"
        )
    return cls_(**values)
