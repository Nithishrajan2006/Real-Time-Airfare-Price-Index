"""
database/seed_history.py
========================
Populates `airfare_index.db` with 30 days of realistic historical
fare_observations and daily_price_index records so the API and frontend
charts have data to display immediately.

Realism features
----------------
- Weekday vs weekend price variation (Fri/Sun ~8% premium)
- Month-end demand surge (last 3 days of month ~5% premium)
- Route-level seasonal noise seeded per day for reproducibility
- All 6 basket routes × 4 airlines × 5 sources × 7 booking windows
- After seeding observations, re-runs the index calculator for each date

Usage
-----
    python database/seed_history.py           # seeds 30 days
    python database/seed_history.py --days 7  # seeds only last 7 days
"""
from __future__ import annotations

import argparse
import hashlib
import random
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple

from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn
from rich.rule import Rule
from rich.table import Table

console = Console()


# ── Import project modules ────────────────────────────────────────────────────
from database.db import SessionLocal, init_db, save_fare_observations
from database.models import DailyPriceIndex, FareObservation
from scraper.collectors.india_airlines import (
    AIRLINES,
    ROUTES,
    SOURCE_MULTIPLIERS,
    SOURCES,
    _deterministic_seed,
    _make_flight_number,
)
from index_calculation.calculator import (
    INDEX_BOOKING_WINDOW,
    run_index_calculation,
    ALL_ORIGIN,
    ALL_DEST,
)

import pandas as pd

BOOKING_WINDOWS: List[int] = [1, 3, 7, 14, 30, 60, 90]


# ── Day-level price modifiers ─────────────────────────────────────────────────

def _day_modifier(d: date, route: Tuple[str, str]) -> float:
    """
    Returns a combined price multiplier for a given collection date,
    capturing realistic demand patterns:
      - Friday/Sunday weekend premium
      - Month-end demand surge
      - Deterministic per-day, per-route noise
    """
    multiplier = 1.0

    # Weekend premium (Fri=4, Sun=6)
    if d.weekday() in (4, 6):
        multiplier *= random.uniform(1.05, 1.11)

    # Month-end surge (last 3 days)
    days_to_month_end = (
        date(d.year + (d.month // 12), (d.month % 12) + 1, 1) - d
    ).days
    if days_to_month_end <= 3:
        multiplier *= random.uniform(1.03, 1.07)

    # Deterministic per-day route noise for reproducibility
    seed_key = f"daymod_{d.isoformat()}_{route[0]}{route[1]}"
    rng = random.Random(int(hashlib.md5(seed_key.encode()).hexdigest(), 16) % (2**31))
    multiplier *= rng.uniform(0.96, 1.04)

    return multiplier


def _build_day_seed(collection_date: date, route: Tuple[str, str], airline: str,
                    dep_date: date, source: str) -> int:
    base = _deterministic_seed(route, airline, dep_date, source)
    day_hash = int(hashlib.md5(collection_date.isoformat().encode()).hexdigest(), 16) % 1000
    return (base + day_hash) % (2**31)


# ── Seed one day's observations ───────────────────────────────────────────────

def seed_day(collection_date: date) -> List[dict]:
    """Generate all fare observation dicts for a single collection date."""
    rows: List[dict] = []

    for route, (base_fare, _dist, demand_factor) in ROUTES.items():
        origin, destination = route
        day_mod = _day_modifier(collection_date, route)

        for window in BOOKING_WINDOWS:
            dep_date = collection_date + timedelta(days=window)

            for airline_name, iata_prefix, airline_mult in AIRLINES:
                for source in SOURCES:
                    if "Direct" in source and airline_name not in source:
                        continue

                    seed = _build_day_seed(
                        collection_date, route, airline_name, dep_date, source
                    )
                    rng = random.Random(seed)

                    # Booking-window multiplier (deterministic for this date+window)
                    bw_seed = int(
                        hashlib.md5(
                            f"{collection_date.isoformat()}_{window}".encode()
                        ).hexdigest(),
                        16,
                    ) % (2**31)
                    bw_rng = random.Random(bw_seed)
                    if window < 3:
                        bw_mult = bw_rng.uniform(1.8, 2.5)
                    elif window < 7:
                        bw_mult = bw_rng.uniform(1.3, 1.8)
                    elif window < 22:
                        bw_mult = bw_rng.uniform(1.0, 1.3)
                    elif window < 61:
                        bw_mult = bw_rng.uniform(0.85, 1.0)
                    else:
                        bw_mult = bw_rng.uniform(0.75, 0.90)

                    noise = rng.uniform(0.97, 1.03)
                    price = round(
                        base_fare
                        * demand_factor
                        * airline_mult
                        * bw_mult
                        * SOURCE_MULTIPLIERS[source]
                        * day_mod
                        * noise,
                        2,
                    )

                    flight_num = _make_flight_number(iata_prefix, route, seed)

                    rows.append(
                        {
                            "airline": airline_name,
                            "flight_number": flight_num,
                            "source": source,
                            "origin": origin,
                            "destination": destination,
                            "departure_date": dep_date,
                            "price": price,
                            "currency": "INR",
                            "collected_at": datetime.combine(
                                collection_date, datetime.min.time()
                            ).replace(hour=9),
                            "stops": 0,
                            "booking_window_days": window,
                        }
                    )
    return rows


# ── Main seeder ───────────────────────────────────────────────────────────────

def seed_history(days: int = 30) -> None:
    console.print()
    console.print(
        Panel.fit(
            f"[bold cyan]Airfare Historical Seeder[/bold cyan]\n"
            f"[dim]Seeding {days} days of fare observations + index calculations[/dim]",
            border_style="cyan",
        )
    )

    init_db()
    today = date.today()
    dates = [today - timedelta(days=i) for i in range(days - 1, -1, -1)]

    # ── Phase 1: Seed fare_observations ──────────────────────────────────────
    console.print()
    console.rule("[bold blue]Phase 1 — Seeding Fare Observations[/bold blue]")

    total_inserted = 0
    total_skipped = 0

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        console=console,
        transient=False,
    ) as progress:
        day_task = progress.add_task("[cyan]Seeding days…", total=len(dates))

        for d in dates:
            progress.update(
                day_task,
                description=f"[cyan]Seeding [bold]{d.isoformat()}[/bold]",
            )
            rows = seed_day(d)
            df = pd.DataFrame(rows)
            result = save_fare_observations(df)
            total_inserted += result["inserted"]
            total_skipped += result["skipped_duplicates"]
            progress.advance(day_task)

    console.print(
        f"\n[bold green]✅ Phase 1 complete:[/bold green] "
        f"[green]{total_inserted:,} observations inserted[/green], "
        f"[yellow]{total_skipped:,} skipped (already exist)[/yellow]\n"
    )

    # ── Phase 2: Run index calculation for each day ───────────────────────────
    console.print()
    console.rule("[bold yellow]Phase 2 — Computing Daily Index Values[/bold yellow]")

    index_rows = 0
    index_summary: List[dict] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        console=console,
        transient=False,
    ) as progress:
        idx_task = progress.add_task("[yellow]Computing indices…", total=len(dates))

        for d in dates:
            progress.update(
                idx_task,
                description=f"[yellow]Index for [bold]{d.isoformat()}[/bold]",
            )
            result = run_index_calculation(
                index_date=d,
                booking_window=INDEX_BOOKING_WINDOW,
                verbose=False,
            )
            if result["composite_index"] is not None:
                index_rows += result.get("db_rows_saved", 0)
                index_summary.append(
                    {
                        "date": d.isoformat(),
                        "index": result["composite_index"],
                        "records": result["records_used"],
                    }
                )
            progress.advance(idx_task)

    console.print(
        f"\n[bold green]✅ Phase 2 complete:[/bold green] "
        f"[green]{index_rows:,} index rows saved[/green]\n"
    )

    # ── Phase 3: Print history summary table ──────────────────────────────────
    if index_summary:
        _print_history_table(index_summary)

    # Grand total
    console.print(
        Panel.fit(
            f"[bold green]Seeding complete![/bold green]\n\n"
            f"  Observations : [cyan]{total_inserted + total_skipped:,}[/cyan] total "
            f"([green]{total_inserted:,}[/green] new)\n"
            f"  Index rows   : [cyan]{index_rows:,}[/cyan] rows written\n"
            f"  Date range   : [cyan]{dates[0].isoformat()}[/cyan] -> "
            f"[cyan]{dates[-1].isoformat()}[/cyan]",
            border_style="green",
            title="[bold]Seed Summary[/bold]",
        )
    )


def _print_history_table(summary: List[dict]) -> None:
    """Print the last N days of index values as a colourful table."""
    table = Table(
        title="[bold cyan]Historical RAPI — Last 30 Days[/bold cyan]",
        show_header=True,
        header_style="bold white on dark_blue",
        border_style="bright_cyan",
        row_styles=["", "dim"],
    )
    table.add_column("Date", style="cyan", no_wrap=True)
    table.add_column("RAPI", justify="right")
    table.add_column("vs Base", justify="right")
    table.add_column("Records", justify="right", style="dim white")

    for item in summary[-30:]:
        idx = item["index"]
        delta = idx - 100.0
        color = "red" if delta > 0 else "green"
        icon = "^" if delta > 2 else ("v" if delta < -2 else "=")
        table.add_row(
            item["date"],
            f"[{color}]{idx:.2f}[/{color}]",
            f"[{color}]{icon} {delta:+.2f}%[/{color}]",
            str(item["records"]),
        )

    console.print(table)
    console.print()


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed historical airfare data")
    parser.add_argument(
        "--days", type=int, default=30,
        help="Number of past days to seed (default: 30)",
    )
    args = parser.parse_args()
    seed_history(days=args.days)
