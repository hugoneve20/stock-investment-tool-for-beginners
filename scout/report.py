"""Digest rendering.

The daily output has to survive being read on a phone at 7am, so it leads with
the decision ("order these"), then the money, then the evidence, then the
funnel that explains what was rejected and why.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from .config import Config
from .models import Opportunity
from .pipeline import RunReport

CURRENCY_SYMBOL = {"GBP": "£", "USD": "$", "EUR": "€"}


def _sym(cfg: Config) -> str:
    return CURRENCY_SYMBOL.get(cfg.currency, "")


def subject(rep: RunReport, cfg: Config) -> str:
    if not rep.picks:
        return f"Product scout {rep.run_date}: nothing cleared the bar"
    lead = rep.picks[0]
    return (
        f"Product scout {rep.run_date}: {len(rep.picks)} to order — "
        f"top pick {lead.term} ({lead.margin_pct:.0%} margin)"
    )


def to_markdown(rep: RunReport, cfg: Config) -> str:
    s = _sym(cfg)
    out: list[str] = [f"# Product scout — {rep.run_date}", ""]

    if rep.warnings:
        out.append("> **Warnings**")
        out += [f"> - {w}" for w in rep.warnings]
        out.append("")

    if not rep.picks:
        out += [
            "## Nothing to order today", "",
            "No candidate cleared every gate. The funnel below shows where they "
            "dropped out — if everything is dying at the margin gate, the bar is "
            "working; if nothing had demand data, check your API access.", "",
        ]
    else:
        heading = ("## Order this one" if len(rep.picks) == 1
                   else f"## Order these {len(rep.picks)}")
        out += [heading, ""]
        for i, o in enumerate(rep.picks, start=1):
            out += _pick_markdown(i, o, s)

    near = [o for o in rep.considered[len(rep.picks):]][:5]
    if near:
        out += ["## Also qualified", ""]
        out += [
            f"- **{o.term}** — score {o.score}, {o.margin_pct:.0%} margin, "
            f"{s}{o.unit_profit:.2f}/unit, {o.demand.sold_count} sold"
            for o in near
        ]
        out.append("")

    if rep.failed_gate:
        out += ["## Rejected, and why", ""]
        for term, reasons in rep.failed_gate[:10]:
            out.append(f"- **{term}** — {reasons[0]}")
        if len(rep.failed_gate) > 10:
            out.append(f"- _...and {len(rep.failed_gate) - 10} more_")
        out.append("")

    out += ["## Funnel", "", "| stage | count |", "| --- | ---: |"]
    out += [f"| {label} | {n} |" for label, n in rep.funnel]
    out.append("")
    return "\n".join(out)


def _pick_markdown(i: int, o: Opportunity, s: str) -> list[str]:
    c = o.cost_breakdown
    estimate_note = (
        "  \n  _Sold count is an estimate — no eBay Marketplace Insights access._"
        if o.demand.sold_is_estimate else ""
    )
    lines = [
        f"### {i}. {o.term} — score {o.score}/100",
        "",
        f"**Buy at {s}{o.offer.landed_unit_cost:.2f} · sell at {s}{o.sell_price:.2f} · "
        f"keep {s}{o.unit_profit:.2f} ({o.margin_pct:.0%})**",
        "",
    ]
    lines += [f"- {r}" for r in o.reasons]
    if estimate_note:
        lines.append(estimate_note.strip())
    if o.offer.url:
        lines.append(f"- [Supplier listing]({o.offer.url})")
    for url in o.demand.sample_urls[:1]:
        lines.append(f"- [Sold comparables]({url})")
    lines += [
        "",
        "<details><summary>Unit economics</summary>",
        "",
        "| line | amount |",
        "| --- | ---: |",
        f"| Sale price | {s}{c['sell_price']:.2f} |",
        f"| Goods (landed) | -{s}{c['goods']:.2f} |",
        f"| Marketplace fee | -{s}{c['marketplace_fee']:.2f} |",
        f"| Payment fee | -{s}{c['payment_fee']:.2f} |",
        f"| Ads | -{s}{c['ad_cost']:.2f} |",
        f"| Returns allowance | -{s}{c['returns_allowance']:.2f} |",
        f"| Packaging + postage | -{s}{c['fulfilment']:.2f} |",
    ]
    if c.get("vat"):
        lines.append(f"| VAT | -{s}{c['vat']:.2f} |")
    lines += [
        f"| **Profit per unit** | **{s}{c['unit_profit']:.2f}** |",
        "",
        "</details>",
        "",
    ]
    return lines


def to_html(rep: RunReport, cfg: Config) -> str:
    """Email-safe HTML: inline styles, no external assets, no dark-mode tricks."""
    s = _sym(cfg)
    rows = []
    for i, o in enumerate(rep.picks, start=1):
        reasons = "".join(f"<li>{html.escape(r)}</li>" for r in o.reasons)
        link = (f'<a href="{html.escape(o.offer.url)}" '
                f'style="color:#0b6bcb;">Supplier listing</a>' if o.offer.url else "")
        rows.append(f"""
        <tr><td style="padding:18px 0;border-bottom:1px solid #e5e5e5;">
          <div style="font:600 17px/1.3 -apple-system,Segoe UI,sans-serif;">
            {i}. {html.escape(o.term)}
            <span style="color:#666;font-weight:400;">score {o.score}/100</span>
          </div>
          <div style="font:700 15px/1.6 -apple-system,Segoe UI,sans-serif;margin:6px 0;">
            Buy {s}{o.offer.landed_unit_cost:.2f} → sell {s}{o.sell_price:.2f}
            → keep <span style="color:#127a3d;">{s}{o.unit_profit:.2f}
            ({o.margin_pct:.0%})</span>
          </div>
          <ul style="font:400 13px/1.6 -apple-system,Segoe UI,sans-serif;color:#333;
                     margin:6px 0 8px;padding-left:18px;">{reasons}</ul>
          <div style="font:400 13px/1.5 -apple-system,Segoe UI,sans-serif;">{link}</div>
        </td></tr>""")

    if not rows:
        rows.append(
            '<tr><td style="padding:18px 0;font:400 14px/1.5 -apple-system,sans-serif;'
            'color:#666;">Nothing cleared the gate today.</td></tr>'
        )

    funnel = "".join(
        f'<tr><td style="padding:3px 0;color:#555;">{html.escape(label)}</td>'
        f'<td style="padding:3px 0;text-align:right;color:#555;">{n}</td></tr>'
        for label, n in rep.funnel
    )

    return f"""<div style="max-width:600px;margin:0 auto;padding:24px;
        font:400 14px/1.5 -apple-system,Segoe UI,sans-serif;color:#111;">
      <h1 style="font-size:20px;margin:0 0 4px;">Product scout</h1>
      <div style="color:#666;font-size:13px;margin-bottom:18px;">{rep.run_date}</div>
      <table style="width:100%;border-collapse:collapse;">{''.join(rows)}</table>
      <h2 style="font-size:14px;margin:24px 0 8px;color:#444;">Funnel</h2>
      <table style="width:100%;border-collapse:collapse;font-size:13px;">{funnel}</table>
    </div>"""


def write_files(rep: RunReport, cfg: Config) -> dict[str, Path]:
    """Persist the digest as markdown, HTML and JSON. Returns the paths."""
    cfg.report_dir.mkdir(parents=True, exist_ok=True)
    stem = rep.run_date.isoformat()
    paths = {
        "markdown": cfg.report_dir / f"{stem}.md",
        "html": cfg.report_dir / f"{stem}.html",
        "json": cfg.report_dir / f"{stem}.json",
    }
    paths["markdown"].write_text(to_markdown(rep, cfg), encoding="utf-8")
    paths["html"].write_text(to_html(rep, cfg), encoding="utf-8")
    paths["json"].write_text(
        json.dumps(
            {
                "run_date": stem,
                "picks": [o.as_dict() for o in rep.picks],
                "funnel": dict(rep.funnel),
                "rejected": [{"term": t, "reasons": r} for t, r in rep.failed_gate],
                "warnings": rep.warnings,
            },
            indent=2, default=str,
        ),
        encoding="utf-8",
    )
    return paths
