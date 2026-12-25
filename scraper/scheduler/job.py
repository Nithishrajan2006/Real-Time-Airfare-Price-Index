"""
scraper/scheduler/job.py
========================
Module 7 — Background pipeline scheduler.

Runs the full Collection → Cleaning → DB Save → Index Calculation
pipeline at a configurable interval using a simple time.sleep loop
with colourful rich terminal output.

Usage
-----
    # Run every 60 minutes (default):
    python scraper/scheduler/job.py

    # Run every 30 minutes:
    python scraper/scheduler/job.py --interval 30

    # Run once immediately then exit:
    python scraper/scheduler/job.py --once
    # Run once with explicit opt-in live collection (quota-capped, never default):
    python scraper/scheduler/job.py --once --mode live --max-live-calls 2 --routes DEL-BOM,MAA-DEL
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional, Tuple

from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table

console = Console()

DEFAULT_INTERVAL_MINUTES = 60
DEFAULT_MAX_LIVE_CALLS = 2
HARD_MAX_LIVE_CALLS = 6


def _parse_routes_arg(routes_str: Optional[str]) -> List[Tuple[str, str]]:
    if not routes_str:
        return [("DEL", "BOM"), ("MAA", "DEL")]
    pairs: List[Tuple[str, str]] = []
    for token in routes_str.split(","):
        t = token.strip().upper()
        if not t:
            continue
        parts = t.split("-")
        if len(parts) != 2 or any(len(p) != 3 or not p.isalpha() for p in parts) or parts[0] == parts[1]:
            raise ValueError(f"Invalid route '{token}'. Expected format like DEL-BOM.")
        pairs.append((parts[0], parts[1]))
    return pairs


def run_live_collection_once(
    routes: Optional[List[Tuple[str, str]]] = None,
    max_live_calls: int = DEFAULT_MAX_LIVE_CALLS,
    booking_window_days: int = 14,
) -> dict:
    """
    Opt-in, quota-capped live collection cycle.
    - Never runs by default (scheduler defaults to `sample` mode).
    - Stops immediately on auth/rate-limit errors (401/403/429).
    - Never falls back to synthetic data and never mixes live rows into the
      synthetic daily index.
    """
    from data_processing.cleaning import clean_records
    from database.db import init_db, save_fare_observations
    from scraper.collectors.aggregator_adapter import ProviderAPIError
    from scraper.collectors.provider_registry import fetch_live_flights, get_active_live_provider
    from scraper.models import AirfareRecord

    t0 = time.perf_counter()
    cap = max(0, min(int(max_live_calls), HARD_MAX_LIVE_CALLS))
    target_routes = (routes or [("DEL", "BOM"), ("MAA", "DEL")])[:cap]

    provider = get_active_live_provider()
    if provider is None:
        return {
            "status": "error",
            "mode": "live",
            "error": "No authorised live flight provider is configured in root .env.",
            "calls_made": 0,
            "db_inserted": 0,
            "errors": 1,
        }

    init_db()
    dep_date = date.today() + timedelta(days=booking_window_days)
    calls_made = 0
    collected_records: List[AirfareRecord] = []
    errors = 0
    stopped_reason: Optional[str] = None

    for origin, dest in target_routes:
        if calls_made >= cap:
            break
        calls_made += 1
        try:
            live_result = fetch_live_flights(origin, dest, dep_date)
            if not live_result or not live_result.offers:
                continue
            for row in live_result.offers:
                try:
                    collected_records.append(
                        AirfareRecord(
                            airline=row["airline"],
                            flight_number=row["flight_number"],
                            source=row["source"],
                            origin=row["origin"],
                            destination=row["destination"],
                            departure_date=row["departure_date"],
                            price=float(row["price"]),
                            currency=row.get("currency", "INR"),
                            collected_at=live_result.fetched_at,
                            stops=int(row.get("stops", 0)),
                            booking_window_days=int(row.get("booking_window_days", booking_window_days)),
                        )
                    )
                except Exception:
                    errors += 1
        except ProviderAPIError as exc:
            errors += 1
            stopped_reason = str(exc)
            if exc.status_code in (401, 403, 429):
                console.print(f"  [red]Stopping live scheduler early (HTTP {exc.status_code}): {exc}[/red]")
                break
        except Exception as exc:
            errors += 1
            stopped_reason = str(exc)
            console.print(f"  [red]Live route {origin}→{dest} failed.[/red]")

    clean_count = 0
    inserted = 0
    skipped = 0
    if collected_records:
        cleaning_result = clean_records(collected_records)
        clean_count = cleaning_result.clean_count
        if not cleaning_result.cleaned_df.empty:
            save_result = save_fare_observations(cleaning_result.cleaned_df)
            inserted = save_result["inserted"]
            skipped = save_result["skipped_duplicates"]

    elapsed = round(time.perf_counter() - t0, 2)
    status = "success" if errors == 0 and inserted >= 0 else ("partial" if collected_records else "error")
    summary_data = {
        "status": status,
        "mode": "live",
        "provider": provider.label,
        "run_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        "calls_made": calls_made,
        "max_live_calls": cap,
        "records_collected": len(collected_records),
        "records_cleaned": clean_count,
        "db_inserted": inserted,
        "db_skipped": skipped,
        "composite_index": None,
        "duration_seconds": elapsed,
        "errors": errors,
        "stopped_reason": stopped_reason,
    }
    _print_run_summary(summary_data)
    return summary_data


def run_pipeline_once() -> dict:
    """Execute one full pipeline cycle and return a summary dict."""
    from scraper.collectors.india_airlines import IndiaAirfareCollector
    from data_processing.cleaning import clean_records
    from database.db import init_db, save_fare_observations
    from index_calculation.calculator import run_index_calculation
    from datetime import date

    t0 = time.perf_counter()
    errors = 0

    console.rule("[bold cyan]Pipeline Cycle Starting (Sample / Configured Source)[/bold cyan]")

    # Step 1: Init DB
    init_db()

    # Step 2: Collect
    console.print("[blue]Step 1[/blue] Collecting airfare data (calibrated sample collector)...")
    collector = IndiaAirfareCollector()
    try:
        records, summary = collector.run()
        errors += summary.errors
        console.print(f"  [green]Collected {summary.records_collected:,} records[/green]")
    except Exception as exc:
        console.print(f"  [red]Collection failed: {exc}[/red]")
        return {"status": "error", "error": str(exc)}

    # Step 3: Clean
    console.print("[blue]Step 2[/blue] Cleaning data...")
    try:
        result = clean_records(records)
        console.print(
            f"  [green]Clean: {result.clean_count:,} records "
            f"({result.removed_exact_duplicates} dupes removed)[/green]"
        )
    except Exception as exc:
        console.print(f"  [red]Cleaning failed: {exc}[/red]")
        return {"status": "error", "error": str(exc)}

    # Step 4: Save
    console.print("[blue]Step 3[/blue] Saving to database...")
    save_result = {"inserted": 0, "skipped_duplicates": 0}
    try:
        save_result = save_fare_observations(result.cleaned_df)
        console.print(
            f"  [green]Saved: {save_result['inserted']:,} new, "
            f"{save_result['skipped_duplicates']:,} skipped[/green]"
        )
    except Exception as exc:
        console.print(f"  [red]DB save failed: {exc}[/red]")
        errors += 1

    # Step 5: Index calculation
    console.print("[blue]Step 4[/blue] Computing price index...")
    idx_result: dict = {}
    try:
        idx_result = run_index_calculation(index_date=date.today(), verbose=False)
        rapi = idx_result.get("composite_index")
        rapi_str = f"{rapi:.2f}" if rapi is not None else "N/A"
        console.print(
            f"  [green]RAPI = {rapi_str} "
            f"({idx_result.get('records_used', 0):,} obs used)[/green]"
        )
    except Exception as exc:
        console.print(f"  [red]Index calc failed: {exc}[/red]")
        idx_result = {}
        errors += 1

    elapsed = round(time.perf_counter() - t0, 2)

    summary_data = {
        "status": "success" if errors == 0 else "partial",
        "run_at": datetime.utcnow().isoformat(),
        "records_collected": summary.records_collected,
        "records_cleaned": result.clean_count,
        "db_inserted": save_result.get("inserted", 0) if isinstance(save_result, dict) else 0,
        "composite_index": idx_result.get("composite_index"),
        "duration_seconds": elapsed,
        "errors": errors,
    }

    _print_run_summary(summary_data)
    return summary_data


def _print_run_summary(data: dict) -> None:
    status_color = "green" if data["status"] == "success" else "yellow" if data["status"] == "partial" else "red"
    rapi = data.get("composite_index")
    rapi_str = f"{rapi:.2f}" if rapi is not None else "N/A"

    table = Table(
        title="[bold]Pipeline Run Summary[/bold]",
        show_header=False,
        border_style="bright_blue",
        min_width=48,
    )
    table.add_column("Key", style="dim cyan", no_wrap=True)
    table.add_column("Value", style="white")

    table.add_row("Status",           f"[{status_color}]{data['status'].upper()}[/{status_color}]")
    table.add_row("Run at (UTC)",     data["run_at"])
    table.add_row("Records collected", f"{data['records_collected']:,}")
    table.add_row("Records cleaned",   f"{data['records_cleaned']:,}")
    table.add_row("DB rows inserted",  f"{data['db_inserted']:,}")
    table.add_row("Composite RAPI",    f"[bold]{rapi_str}[/bold]")
    table.add_row("Duration",          f"{data['duration_seconds']}s")
    table.add_row("Errors",            str(data["errors"]))

    console.print()
    console.print(table)
    console.print()


def scheduler_loop(interval_minutes: int) -> None:
    """Run the pipeline every `interval_minutes` minutes indefinitely."""
    console.print(
        Panel(
            f"[bold cyan]Airfare Pipeline Scheduler[/bold cyan]\n"
            f"[dim]Interval: every {interval_minutes} minute(s)\n"
            f"Press Ctrl+C to stop.[/dim]",
            border_style="cyan",
            expand=False,
        )
    )

    run_count = 0
    while True:
        run_count += 1
        console.print(
            f"\n[dim]{datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}[/dim]  "
            f"[bold]Run #{run_count}[/bold]"
        )
        try:
            run_pipeline_once()
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            console.print(f"[red]Unexpected error in run #{run_count}: {exc}[/red]")

        # Countdown display
        console.print(
            f"[dim]Next run in {interval_minutes} minute(s). "
            f"Press Ctrl+C to stop.[/dim]"
        )
        try:
            time.sleep(interval_minutes * 60)
        except KeyboardInterrupt:
            break

    console.print("\n[yellow]Scheduler stopped by user.[/yellow]")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Airfare pipeline scheduler")
    parser.add_argument(
        "--interval",
        type=int,
        default=DEFAULT_INTERVAL_MINUTES,
        help=f"Run interval in minutes (default: {DEFAULT_INTERVAL_MINUTES})",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run the pipeline exactly once then exit",
    )
    parser.add_argument(
        "--mode",
        choices=["sample", "live"],
        default="sample",
        help="Collection mode (default: sample — zero paid API calls)",
    )
    parser.add_argument(
        "--max-live-calls",
        type=int,
        default=DEFAULT_MAX_LIVE_CALLS,
        help=f"Max live API requests per run (default: {DEFAULT_MAX_LIVE_CALLS}, hard cap: {HARD_MAX_LIVE_CALLS})",
    )
    parser.add_argument(
        "--routes",
        type=str,
        default=None,
        help="Comma-separated IATA pairs for --mode live (e.g. DEL-BOM,MAA-DEL)",
    )
    args = parser.parse_args()

    if args.mode == "live":
        try:
            target_routes = _parse_routes_arg(args.routes)
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")
            sys.exit(2)
        if not args.once:
            console.print(
                "[yellow]Safety guard:[/yellow] continuous loop is disabled for live mode "
                "to protect API quota. Running once with cap "
                f"(max_live_calls={args.max_live_calls})."
            )
        result = run_live_collection_once(
            routes=target_routes,
            max_live_calls=args.max_live_calls,
        )
        sys.exit(0 if result.get("status") != "error" else 1)

    if args.once:
        result = run_pipeline_once()
        sys.exit(0 if result.get("status") != "error" else 1)
    else:
        try:
            scheduler_loop(args.interval)
        except KeyboardInterrupt:
            console.print("\n[yellow]Interrupted.[/yellow]")
