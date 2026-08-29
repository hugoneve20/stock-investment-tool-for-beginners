"""Command line entry point.

    python -m scout run                 # today's digest
    python -m scout run --dry-run       # no delivery, no history written
    python -m scout explain "term"      # full unit economics for one product
    python -m scout breakeven 24.99     # what can I pay for this to clear the bar?
    python -m scout mark <term> ordered # record a decision so it stops recurring
    python -m scout history
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date

from .config import Config, ConfigError
from .matching import to_query
from .scoring import passes_gate, price_out
from .sources import demand_source, supplier_source
from .storage import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scout", description=__doc__)
    parser.add_argument("-c", "--config", default="config.toml")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="fetch, score and deliver today's digest")
    p_run.add_argument("--dry-run", action="store_true",
                       help="print only: no delivery, no history recorded")
    p_run.add_argument("--date", help="run as if it were this date (YYYY-MM-DD)")
    p_run.add_argument("--top", type=int, help="override how many picks to show")

    p_ex = sub.add_parser("explain", help="unit economics for a single term")
    p_ex.add_argument("term")

    p_be = sub.add_parser("breakeven",
                          help="max landed cost that still clears the margin bar")
    p_be.add_argument("sell_price", type=float)

    p_mark = sub.add_parser("mark", help="record a decision about a product")
    p_mark.add_argument("term")
    p_mark.add_argument("status", choices=["ordered", "rejected", "watching"])
    p_mark.add_argument("--note", default="")

    p_hist = sub.add_parser("history", help="recent suggestions")
    p_hist.add_argument("-n", type=int, default=20)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    try:
        cfg = Config.load(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    store = Store(cfg.db_path)
    handlers = {
        "run": lambda: _cmd_run(args, cfg, store),
        "explain": lambda: _cmd_explain(args, cfg),
        "breakeven": lambda: _cmd_breakeven(args, cfg),
        "mark": lambda: _cmd_mark(args, store),
        "history": lambda: _cmd_history(args, store),
    }
    return handlers[args.command]()


def _cmd_run(args, cfg: Config, store: Store) -> int:
    from .notify import deliver
    from .pipeline import run
    from .report import to_markdown, write_files

    if args.top:
        cfg.top_n = args.top
    on = date.fromisoformat(args.date) if args.date else date.today()

    if args.dry_run:
        # Swap in a throwaway store so a dry run never pollutes real history.
        # Growth figures will be absent on a dry run because there is no
        # history behind them; that is the honest result, not a bug.
        import tempfile
        from pathlib import Path
        store = Store(Path(tempfile.mkdtemp()) / "dry-run.db")

    rep = run(cfg, store, on)
    print(to_markdown(rep, cfg))

    for warning in rep.warnings:
        print(f"warning: {warning}", file=sys.stderr)

    if args.dry_run:
        print("\n(dry run — nothing delivered, nothing recorded)", file=sys.stderr)
        return 0

    paths = write_files(rep, cfg)
    print(f"\nwritten: {paths['markdown']}", file=sys.stderr)
    for line in deliver(rep, cfg):
        print(f"delivery: {line}", file=sys.stderr)
    return 0


def _cmd_explain(args, cfg: Config) -> int:
    """Run one term through demand + supply + costing, showing every step."""
    query = to_query(args.term, cfg.aliases)
    print(f"term:  {args.term!r}\nquery: {query!r}\n")

    demand = demand_source(cfg.sources.get("demand", "fixture"), cfg)
    supply = supplier_source(cfg.sources.get("supplier", "fixture"), cfg)

    stats = demand.lookup(query, date.today(), cfg.lookback_days)
    if stats is None:
        print("no demand data for that query")
        return 1
    print(f"demand: {stats.sold_count} sold / {stats.active_count} active "
          f"({stats.sell_through:.0%} sell-through), median "
          f"{cfg.currency} {stats.median_sold_price:.2f}")
    if stats.sold_is_estimate:
        print("        ^ sold count is ESTIMATED, not measured")

    offers = supply.search(query, limit=5)
    if not offers:
        print("no supplier offers found")
        return 1

    print(f"\n{len(offers)} supplier offer(s):")
    for o in offers:
        costs = price_out(stats.median_sold_price, o, cfg.fees)
        ok, why = passes_gate(costs, stats, o, cfg.thresholds)
        verdict = "PASS" if ok else f"REJECT — {why[0]}"
        print(f"  {o.landed_unit_cost:7.2f} landed  margin {costs['margin_pct']:6.1%}  "
              f"profit {costs['unit_profit']:6.2f}  {verdict}")
        print(f"     {o.title[:70]}")

    best = min(offers, key=lambda o: o.landed_unit_cost)
    print("\ncost breakdown at the cheapest offer:")
    for k, v in price_out(stats.median_sold_price, best, cfg.fees).items():
        print(f"  {k:20} {v}")
    return 0


def _cmd_breakeven(args, cfg: Config) -> int:
    """Solve for the landed cost that exactly hits the margin floor.

    Answers the question you actually have when sourcing: 'I can sell this for
    £25 — what is the most I can pay a supplier?'
    """
    sell = args.sell_price
    fees = cfg.fees
    floor = cfg.thresholds.min_margin_pct
    # profit = sell - goods - sell*var - flat ; margin = profit/sell >= floor
    # => goods <= sell * (1 - floor - var) - flat
    max_goods = sell * (1 - floor - fees.total_variable_pct()) - fees.total_flat()
    sym = {"GBP": "£", "USD": "$", "EUR": "€"}.get(cfg.currency, "")

    print(f"Sale price:              {sym}{sell:.2f}")
    print(f"Variable fees:           {fees.total_variable_pct():.1%} "
          f"({sym}{sell * fees.total_variable_pct():.2f})")
    print(f"Fixed per order:         {sym}{fees.total_flat():.2f}")
    print(f"Margin floor:            {floor:.0%}")
    print("-" * 46)
    if max_goods <= 0:
        print(f"IMPOSSIBLE at this price: fixed costs alone "
              f"({sym}{fees.total_flat():.2f}) plus fees exceed what "
              f"{floor:.0%} margin leaves.")
        needed = (fees.total_flat()) / max(1 - floor - fees.total_variable_pct(), 0.01)
        print(f"You would need to sell at {sym}{needed:.2f}+ before any "
              f"supplier cost is affordable.")
        return 1
    print(f"Max landed unit cost:    {sym}{max_goods:.2f}")
    print(f"Required markup:         {sell / max_goods:.1f}x")
    return 0


def _cmd_mark(args, store: Store) -> int:
    store.set_decision(args.term.lower(), args.status, args.note)
    print(f"marked {args.term!r} as {args.status}")
    if args.status == "rejected":
        print("it will be skipped in future runs")
    return 0


def _cmd_history(args, store: Store) -> int:
    rows = store.history(limit=args.n)
    if not rows:
        print("no suggestions recorded yet")
        return 0
    print(f"{'date':12} {'score':>6} {'margin':>7}  term")
    for r in rows:
        print(f"{r['suggested_on']:12} {r['score']:6.1f} "
              f"{r['margin_pct']:6.1%}  {r['term']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
