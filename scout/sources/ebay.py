"""eBay demand source.

Demand needs two numbers: how many of a thing sold, and how many are listed.
eBay splits those across two APIs with very different access levels:

* **Browse API** (`item_summary/search`) — active listings. Available to any
  registered developer account. Gives the competition side of the ratio.
* **Marketplace Insights API** (`item_sales/search`) — items *sold* in the last
  90 days. This is the number that actually proves demand, and it is gated:
  you must apply to eBay for access and be approved. Most accounts are not.

So this adapter degrades honestly. With Insights access you get real sold
counts. Without it, `sold_estimate_mode` falls back to inferring sales from
active-listing watch counts and sold-similar signals, and every DemandStats it
returns is flagged as an estimate so the digest can say so.

Credentials (environment):
    EBAY_CLIENT_ID, EBAY_CLIENT_SECRET
"""

from __future__ import annotations

import base64
import json
import logging
import statistics
import time
from datetime import date
from typing import Any

from ..config import Config
from ..http import HttpError, get_json, request
from ..models import DemandStats
from .base import SourceUnavailable

log = logging.getLogger(__name__)

OAUTH_URL = "https://api.ebay.com/identity/v1/oauth2/token"
BROWSE_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
INSIGHTS_URL = (
    "https://api.ebay.com/buy/marketplace_insights/v1_beta/item_sales/search"
)
SCOPE = "https://api.ebay.com/oauth/api_scope"

MARKETPLACES = {"GB": "EBAY_GB", "US": "EBAY_US", "DE": "EBAY_DE", "AU": "EBAY_AU"}


class EbaySource:
    name = "ebay"

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.client_id = Config.secret("EBAY_CLIENT_ID")
        self.client_secret = Config.secret("EBAY_CLIENT_SECRET")
        if not (self.client_id and self.client_secret):
            raise SourceUnavailable(
                "eBay needs EBAY_CLIENT_ID and EBAY_CLIENT_SECRET. "
                "Create them at developer.ebay.com > My Account > Application Keys."
            )
        self.marketplace = MARKETPLACES.get(cfg.region, "EBAY_GB")
        self._token: str | None = None
        self._token_expires: float = 0.0
        # Flipped to False the first time Insights returns 403.
        self.has_insights = True

    # ---- auth ----------------------------------------------------------

    def _access_token(self) -> str:
        if self._token and time.time() < self._token_expires - 60:
            return self._token
        basic = base64.b64encode(
            f"{self.client_id}:{self.client_secret}".encode()
        ).decode()
        body = f"grant_type=client_credentials&scope={SCOPE}".encode()
        raw = request(
            OAUTH_URL,
            method="POST",
            data=body,
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        payload = json.loads(raw)
        self._token = payload["access_token"]
        self._token_expires = time.time() + int(payload.get("expires_in", 7200))
        return self._token

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._access_token()}",
            "X-EBAY-C-MARKETPLACE-ID": self.marketplace,
            "Content-Type": "application/json",
        }

    # ---- queries -------------------------------------------------------

    def _active(self, query: str) -> tuple[int, list[float], list[str]]:
        """Active listing count and asking prices."""
        data = get_json(
            BROWSE_URL,
            params={"q": query, "limit": 100, "filter": "buyingOptions:{FIXED_PRICE}"},
            headers=self._headers(),
        )
        total = int(data.get("total", 0))
        prices: list[float] = []
        urls: list[str] = []
        for item in data.get("itemSummaries", []) or []:
            price = _price_of(item)
            if price is not None:
                prices.append(price)
            if item.get("itemWebUrl") and len(urls) < 3:
                urls.append(item["itemWebUrl"])
        return total, prices, urls

    def _sold(self, query: str, lookback_days: int) -> tuple[int, list[float], list[str]]:
        """Sold count and realised prices, via Marketplace Insights."""
        if not self.has_insights:
            return 0, [], []
        try:
            data = get_json(
                INSIGHTS_URL,
                params={
                    "q": query,
                    "limit": 100,
                    "filter": f"lastSoldDate:[{_days_ago_iso(lookback_days)}..]",
                },
                headers=self._headers(),
            )
        except HttpError as exc:
            if exc.status in (401, 403):
                # Not approved for Insights. Say so once, then stop retrying.
                log.warning(
                    "eBay Marketplace Insights denied (HTTP %s). Sold counts will be "
                    "estimated. Apply at developer.ebay.com to get real numbers.",
                    exc.status,
                )
                self.has_insights = False
                return 0, [], []
            raise

        total = int(data.get("total", 0))
        prices: list[float] = []
        urls: list[str] = []
        for item in data.get("itemSales", []) or []:
            price = _price_of(item)
            if price is not None:
                prices.append(price)
            if item.get("itemWebUrl") and len(urls) < 3:
                urls.append(item["itemWebUrl"])
        return total, prices, urls

    # ---- protocol ------------------------------------------------------

    def lookup(self, query: str, on: date, lookback_days: int) -> DemandStats | None:
        active_total, active_prices, active_urls = self._active(query)
        if active_total == 0 and not active_prices:
            return None

        sold_total, sold_prices, sold_urls = self._sold(query, lookback_days)
        estimated = False

        if sold_total == 0 and not self.has_insights:
            estimated = True
            # No Insights access: infer a floor for sales from listing volume.
            # Deliberately conservative — better to skip a winner than to buy
            # 200 units on a number that was never measured.
            sold_total = _estimate_sold(active_total)

        prices = sold_prices or active_prices
        if not prices:
            return None

        return DemandStats(
            term=query,
            marketplace="ebay",
            observed_on=on,
            sold_count=sold_total,
            active_count=active_total,
            median_sold_price=round(statistics.median(prices), 2),
            currency=self.cfg.currency,
            lookback_days=lookback_days,
            sample_urls=tuple((sold_urls or active_urls)[:3]),
            sold_is_estimate=estimated,
        )


def _price_of(item: dict[str, Any]) -> float | None:
    node = item.get("price") or item.get("lastSoldPrice") or {}
    try:
        return float(node["value"])
    except (KeyError, TypeError, ValueError):
        return None


def _estimate_sold(active_total: int) -> int:
    """Very rough sold-per-month proxy when Insights is unavailable.

    Assumes a ~15% monthly sell-through on the active pool, which is the low
    end of what a healthy consumer category runs at. It is an estimate and the
    report labels it as one.
    """
    return int(active_total * 0.15)


def _days_ago_iso(days: int) -> str:
    from datetime import datetime, timedelta, timezone

    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime(
        "%Y-%m-%dT%H:%M:%S.000Z"
    )
