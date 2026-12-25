"""
data_processing/cleaning.py
============================
Module 2 — Airfare Data Cleaning Pipeline.

Steps
-----
1. Load raw AirfareRecord objects into a Pandas DataFrame.
2. Remove rows with invalid / non-positive prices.
3. Standardise IATA airport codes (uppercase, strip whitespace).
4. Standardise airline names via CANONICAL_AIRLINES lookup.
5. Enforce INR currency — drop rows with any other currency.
6. Remove exact duplicates (same flight_number + departure_date + source).
7. Build a deduplicated route-level view: for each
   (origin, destination, departure_date, booking_window_days)
   keep only the cheapest observed price so the same flight listed by
   multiple aggregators is not double-counted in the index.
8. Print a colourful rich summary table with cleaning statistics.

Returns
-------
CleaningResult(cleaned_df, route_view_df, summary)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

import pandas as pd
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from scraper.models import CANONICAL_AIRLINES, AirfareRecord

console = Console()


# ── Data class for the cleaning result ───────────────────────────────────────

@dataclass
class CleaningResult:
    """Container returned by `clean_records()`."""
    cleaned_df: pd.DataFrame
    """Full cleaned record-level DataFrame (one row per observed price)."""

    route_view_df: pd.DataFrame
    """Deduplicated route-level view: cheapest observed price per
    (origin, destination, departure_date, booking_window_days) combination."""

    raw_count: int
    removed_invalid_price: int
    removed_wrong_currency: int
    removed_exact_duplicates: int
    clean_count: int
    route_view_count: int


# ── Main cleaning function ────────────────────────────────────────────────────

def clean_records(records: List[AirfareRecord]) -> CleaningResult:
    """
    Run the full cleaning pipeline on a list of AirfareRecord instances.

    Parameters
    ----------
    records : list[AirfareRecord]
        Raw records straight from a collector's `.collect()` call.

    Returns
    -------
    CleaningResult
        Named container with the cleaned DataFrame, route view, and stats.
    """
    console.rule(Text("  🧹  Airfare Data Cleaning Pipeline  🧹  ", style="bold yellow"))

    # ── Step 0: Convert to DataFrame ─────────────────────────────────────────
    if not records:
        console.print("[red]No records supplied to cleaner.[/red]")
        empty = pd.DataFrame()
        return CleaningResult(empty, empty, 0, 0, 0, 0, 0, 0)

    df = pd.DataFrame([r.model_dump() for r in records])
    raw_count = len(df)
    _log_step(0, "Loaded records into DataFrame", raw_count)

    # ── Step 1: Standardise IATA codes ───────────────────────────────────────
    df["origin"] = df["origin"].str.strip().str.upper()
    df["destination"] = df["destination"].str.strip().str.upper()
    _log_step(1, "Standardised IATA codes", len(df))

    # ── Step 2: Standardise airline names ────────────────────────────────────
    def _normalise_airline(name: str) -> str:
        return CANONICAL_AIRLINES.get(name.strip().lower(), name.strip())

    df["airline"] = df["airline"].apply(_normalise_airline)
    _log_step(2, "Standardised airline names", len(df))

    # ── Step 3: Enforce INR currency ──────────────────────────────────────────
    before_currency = len(df)
    df = df[df["currency"].str.upper() == "INR"].copy()
    removed_wrong_currency = before_currency - len(df)
    if removed_wrong_currency:
        console.print(
            f"  [yellow]⚠[/yellow]  Dropped [bold red]{removed_wrong_currency}[/bold red]"
            f" rows with non-INR currency."
        )
    _log_step(3, "Enforced INR currency", len(df))

    # ── Step 4: Filter invalid / non-positive prices ──────────────────────────
    before_price = len(df)
    df = df[df["price"] > 0].copy()
    removed_invalid_price = before_price - len(df)
    if removed_invalid_price:
        console.print(
            f"  [yellow]⚠[/yellow]  Dropped [bold red]{removed_invalid_price}[/bold red]"
            f" rows with invalid prices."
        )
    _log_step(4, "Filtered invalid / zero prices", len(df))

    # ── Step 5: Remove exact duplicates ───────────────────────────────────────
    # Definition: same flight number collected from same source on same date
    before_dedup = len(df)
    df = df.drop_duplicates(
        subset=["flight_number", "departure_date", "source"], keep="first"
    )
    removed_exact_duplicates = before_dedup - len(df)
    if removed_exact_duplicates:
        console.print(
            f"  [yellow]⚠[/yellow]  Dropped [bold red]{removed_exact_duplicates}[/bold red]"
            f" exact duplicate rows."
        )
    _log_step(5, "Removed exact duplicates", len(df))

    clean_count = len(df)

    # ── Step 6: Build route-level deduplicated view ───────────────────────────
    # First deduplicate cross-source listings for the same physical flight
    # (flight_number + departure_date), keeping the lowest observed fare so a
    # flight appearing on multiple OTAs is never counted multiple times in
    # route-level averages or medians.
    dedup_flights_df = (
        df.sort_values("price")
        .drop_duplicates(subset=["flight_number", "departure_date"], keep="first")
    )
    route_view_df = (
        dedup_flights_df.groupby(
            ["origin", "destination", "departure_date", "booking_window_days"],
            as_index=False,
        )
        .agg(
            min_price=("price", "min"),
            max_price=("price", "max"),
            avg_price=("price", "mean"),
            median_price=("price", "median"),
            num_observations=("price", "count"),
            airlines_observed=("airline", lambda x: ", ".join(sorted(set(x)))),
        )
    )
    route_view_df["avg_price"] = route_view_df["avg_price"].round(2)
    route_view_df["median_price"] = route_view_df["median_price"].round(2)
    route_view_count = len(route_view_df)
    _log_step(6, "Built deduplicated route-level view", route_view_count)

    # ── Step 7: Print colourful summary ───────────────────────────────────────
    _print_summary_table(
        raw_count=raw_count,
        removed_invalid_price=removed_invalid_price,
        removed_wrong_currency=removed_wrong_currency,
        removed_exact_duplicates=removed_exact_duplicates,
        clean_count=clean_count,
        route_view_count=route_view_count,
    )

    return CleaningResult(
        cleaned_df=df,
        route_view_df=route_view_df,
        raw_count=raw_count,
        removed_invalid_price=removed_invalid_price,
        removed_wrong_currency=removed_wrong_currency,
        removed_exact_duplicates=removed_exact_duplicates,
        clean_count=clean_count,
        route_view_count=route_view_count,
    )


# ── Route-level convenience function ─────────────────────────────────────────

def get_route_summary(cleaned_df: pd.DataFrame) -> pd.DataFrame:
    """
    Returns a human-readable per-route summary from an already-cleaned
    DataFrame — useful for quick inspection in notebooks or the CLI.
    """
    return (
        cleaned_df.groupby(["origin", "destination"])
        .agg(
            total_records=("price", "count"),
            min_fare=("price", "min"),
            max_fare=("price", "max"),
            avg_fare=("price", "mean"),
        )
        .round(2)
        .reset_index()
    )


# ── Internal helpers ──────────────────────────────────────────────────────────

def _log_step(step: int, description: str, remaining: int) -> None:
    console.print(
        f"  [bold blue]Step {step}[/bold blue]  "
        f"[white]{description}[/white]  "
        f"→ [bold green]{remaining:,}[/bold green] rows remaining"
    )


def _print_summary_table(
    raw_count: int,
    removed_invalid_price: int,
    removed_wrong_currency: int,
    removed_exact_duplicates: int,
    clean_count: int,
    route_view_count: int,
) -> None:
    """Render a colourful rich table with cleaning statistics."""

    table = Table(
        title="[bold yellow]🧹  Data Cleaning Summary[/bold yellow]",
        show_header=True,
        header_style="bold magenta",
        border_style="bright_yellow",
        row_styles=["", "dim"],
        min_width=55,
    )
    table.add_column("Metric", style="cyan", no_wrap=True)
    table.add_column("Count", justify="right", style="white")
    table.add_column("Status", justify="center")

    def _status(n: int, good_is_zero: bool = True) -> str:
        if good_is_zero:
            return "[green]✓ OK[/green]" if n == 0 else "[yellow]⚠ Removed[/yellow]"
        return "[green]✓[/green]"

    total_removed = removed_invalid_price + removed_wrong_currency + removed_exact_duplicates
    retention_pct = (clean_count / raw_count * 100) if raw_count else 0.0

    table.add_row("Raw records loaded",             f"{raw_count:,}",              "[blue]📥 Input[/blue]")
    table.add_row("Removed — invalid price (≤0)",   f"{removed_invalid_price:,}",  _status(removed_invalid_price))
    table.add_row("Removed — non-INR currency",     f"{removed_wrong_currency:,}", _status(removed_wrong_currency))
    table.add_row("Removed — exact duplicates",     f"{removed_exact_duplicates:,}", _status(removed_exact_duplicates))
    table.add_row("Total removed",                  f"{total_removed:,}",          "[red]🗑  Dropped[/red]")
    table.add_section()
    table.add_row("Clean records",                  f"{clean_count:,}",            "[green]✅ Output[/green]")
    table.add_row("Retention rate",                 f"{retention_pct:.1f}%",       _status(0, good_is_zero=True))
    table.add_section()
    table.add_row("Route-level view rows",          f"{route_view_count:,}",       "[magenta]📊 Index input[/magenta]")

    console.print()
    console.print(table)
    console.print()

    # Print a bottom panel
    if retention_pct == 100.0:
        panel_msg = "[bold green]All records passed cleaning — dataset is clean! ✨[/bold green]"
        panel_style = "green"
    elif retention_pct >= 90.0:
        panel_msg = f"[bold yellow]{retention_pct:.1f}% of records retained — minor removals.[/bold yellow]"
        panel_style = "yellow"
    else:
        panel_msg = (
            f"[bold red]{100 - retention_pct:.1f}% of records removed — "
            f"investigate data quality.[/bold red]"
        )
        panel_style = "red"

    console.print(Panel(panel_msg, border_style=panel_style, expand=False))
    console.print()
