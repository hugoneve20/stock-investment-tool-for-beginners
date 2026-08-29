"""AliExpress supplier source.

Uses the AliExpress Open Platform (the affiliate/dropshipping API served from
`api-sg.aliexpress.com/sync`). You need an app key and secret, which means
registering at openservice.aliexpress.com and being approved for the affiliate
or dropshipping API. Approval is not instant and not guaranteed.

Requests are signed: parameters sorted by key, concatenated as key+value into
one string, wrapped in the app secret, then HMAC-SHA256 (the `sha256` sign
method) and uppercased hex. Getting this wrong returns a generic error, so the
signing is isolated in `_sign` and covered by a unit test with a known vector.

Credentials (environment):
    ALIEXPRESS_APP_KEY, ALIEXPRESS_APP_SECRET, ALIEXPRESS_TRACKING_ID
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from typing import Any

from ..config import Config
from ..http import get_json
from ..models import SupplierOffer
from .base import SourceUnavailable

log = logging.getLogger(__name__)

GATEWAY = "https://api-sg.aliexpress.com/sync"
METHOD = "aliexpress.affiliate.product.query"


class AliExpressSource:
    name = "aliexpress"

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.app_key = Config.secret("ALIEXPRESS_APP_KEY")
        self.app_secret = Config.secret("ALIEXPRESS_APP_SECRET")
        self.tracking_id = Config.secret("ALIEXPRESS_TRACKING_ID") or "default"
        if not (self.app_key and self.app_secret):
            raise SourceUnavailable(
                "AliExpress needs ALIEXPRESS_APP_KEY and ALIEXPRESS_APP_SECRET. "
                "Register an app at openservice.aliexpress.com and request access "
                "to the affiliate product API."
            )

    # ---- signing -------------------------------------------------------

    @staticmethod
    def _sign(params: dict[str, str], secret: str) -> str:
        """AliExpress TOP-style signature: HMAC-SHA256 over sorted key+value."""
        payload = "".join(f"{k}{params[k]}" for k in sorted(params))
        digest = hmac.new(
            secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return digest.upper()

    def _call(self, method: str, **business: Any) -> dict:
        params: dict[str, str] = {
            "app_key": self.app_key or "",
            "method": method,
            "sign_method": "sha256",
            "timestamp": str(int(time.time() * 1000)),
            "format": "json",
            "v": "2.0",
            **{k: str(v) for k, v in business.items() if v is not None},
        }
        params["sign"] = self._sign(params, self.app_secret or "")
        return get_json(GATEWAY, method="POST", params=params)

    # ---- protocol ------------------------------------------------------

    def search(self, query: str, limit: int = 5) -> list[SupplierOffer]:
        try:
            data = self._call(
                METHOD,
                keywords=query,
                page_size=max(limit, 10),
                page_no=1,
                target_currency=self.cfg.currency,
                target_language="EN",
                ship_to_country=self.cfg.region,
                tracking_id=self.tracking_id,
                sort="SALE_PRICE_ASC",
            )
        except Exception as exc:
            log.warning("aliexpress search failed for %r: %s", query, exc)
            return []

        products = _extract_products(data)
        offers: list[SupplierOffer] = []
        for p in products[:limit]:
            price = _float(p.get("target_sale_price") or p.get("sale_price"))
            if price is None:
                continue
            offers.append(SupplierOffer(
                term=query,
                supplier="aliexpress",
                product_id=str(p.get("product_id") or ""),
                title=str(p.get("product_title") or "")[:160],
                unit_price=price,
                shipping_price=_float(p.get("target_shipping_price")) or 0.0,
                currency=self.cfg.currency,
                orders=_int(p.get("lastest_volume") or p.get("volume")),
                rating=_rating(p),
                ship_days=_int(p.get("ship_to_days")),
                url=p.get("product_detail_url") or p.get("promotion_link"),
            ))
        offers.sort(key=lambda o: o.landed_unit_cost)
        return offers


def _extract_products(data: dict) -> list[dict]:
    """Dig the product list out of AliExpress's deeply nested envelope."""
    node: Any = data
    for key in (
        "aliexpress_affiliate_product_query_response",
        "resp_result",
        "result",
        "products",
    ):
        if isinstance(node, dict) and key in node:
            node = node[key]
    if isinstance(node, dict):
        node = node.get("product", [])
    if isinstance(node, str):
        try:
            node = json.loads(node)
        except json.JSONDecodeError:
            return []
    return node if isinstance(node, list) else []


def _rating(p: dict) -> float | None:
    """Normalise evaluation score, which arrives as '92.5%' or '4.7'."""
    raw = p.get("evaluate_rate") or p.get("product_rating")
    if raw is None:
        return None
    text = str(raw).strip().rstrip("%")
    val = _float(text)
    if val is None:
        return None
    return round(val / 20, 2) if val > 5 else val   # percent -> 5-point scale


def _float(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _int(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None
