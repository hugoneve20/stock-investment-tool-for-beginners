"""TikTok trend source.

There is no official, generally-available API for "what hashtags are trending".
The three routes, in descending order of how much you can rely on them:

1. **Research API** (`open.tiktokapis.com`) — official, but restricted to
   approved academic/research applicants. If you have a token, set
   `TIKTOK_RESEARCH_TOKEN` and this adapter will use it.
2. **Creative Center** (`ads.tiktok.com/creative_radar_api`) — the public
   trend-discovery surface behind ads.tiktok.com. It is undocumented, not
   contractually stable, and rate-limited/anti-bot protected. It is used here
   as a best-effort fallback and may break without notice.
3. **A seed list you maintain** — set `[trends] seed_terms` in config. Boring,
   but it never breaks, and honestly it is what most operators end up doing:
   you already know your niche, and the pipeline's value is in the demand and
   margin stages, not in hashtag discovery.

The adapter tries them in that order and raises SourceUnavailable only if all
three yield nothing, so a Creative Center outage degrades to your seed list
rather than killing the morning digest.
"""

from __future__ import annotations

import logging
from datetime import date

from ..config import Config
from ..http import get_json
from ..models import TrendSignal
from .base import SourceUnavailable

log = logging.getLogger(__name__)

RESEARCH_URL = "https://open.tiktokapis.com/v2/research/hashtag/list/"
CREATIVE_CENTER_URL = (
    "https://ads.tiktok.com/creative_radar_api/v1/popular_trend/hashtag/list"
)

BROWSER_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://ads.tiktok.com/business/creativecenter/inspiration/popular/hashtag/pc/en",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
}


class TikTokCreativeCenterSource:
    name = "tiktok"

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.research_token = Config.secret("TIKTOK_RESEARCH_TOKEN")
        self.seed_terms: list[str] = list(cfg.seed_terms)

    def fetch(self, on: date, limit: int) -> list[TrendSignal]:
        for strategy in (self._from_research, self._from_creative_center, self._from_seed):
            try:
                signals = strategy(on, limit)
            except Exception as exc:  # one dead route must not kill the rest
                log.warning("tiktok strategy %s failed: %s", strategy.__name__, exc)
                continue
            if signals:
                log.info("tiktok: %d terms via %s", len(signals), strategy.__name__)
                return signals[:limit]
        raise SourceUnavailable(
            "no TikTok trend data available. Set TIKTOK_RESEARCH_TOKEN, or add "
            "[trends] seed_terms to config.toml so the pipeline has something "
            "to work with."
        )

    # ---- strategies ----------------------------------------------------

    def _from_research(self, on: date, limit: int) -> list[TrendSignal]:
        if not self.research_token:
            return []
        data = get_json(
            RESEARCH_URL,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.research_token}",
                "Content-Type": "application/json",
            },
            data={"region_code": self.cfg.region, "period": 7, "limit": limit},
        )
        out = []
        for i, row in enumerate(_dig(data, "data", "hashtag_list") or [], start=1):
            name = row.get("hashtag_name") or row.get("name")
            if not name:
                continue
            out.append(TrendSignal(
                term=name, platform="tiktok", observed_on=on, rank=i,
                views=_int(row.get("view_count")), posts=_int(row.get("publish_cnt")),
                region=self.cfg.region,
            ))
        return out

    def _from_creative_center(self, on: date, limit: int) -> list[TrendSignal]:
        data = get_json(
            CREATIVE_CENTER_URL,
            params={
                "period": 7,
                "page": 1,
                "limit": min(limit, 50),
                "country_code": self.cfg.region,
                "sort_by": "popular",
            },
            headers=BROWSER_HEADERS,
        )
        rows = _dig(data, "data", "list") or []
        out = []
        for row in rows:
            name = row.get("hashtag_name")
            if not name:
                continue
            out.append(TrendSignal(
                term=name,
                platform="tiktok",
                observed_on=on,
                rank=_int(row.get("rank")) or (len(out) + 1),
                views=_int(row.get("video_views")),
                posts=_int(row.get("publish_cnt")),
                region=self.cfg.region,
                source_url="https://ads.tiktok.com/business/creativecenter/",
            ))
        return out

    def _from_seed(self, on: date, limit: int) -> list[TrendSignal]:
        return [
            TrendSignal(term=t, platform="seed", observed_on=on, rank=i + 1,
                        region=self.cfg.region)
            for i, t in enumerate(self.seed_terms[:limit])
        ]


def _dig(data, *keys):
    cur = data
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
