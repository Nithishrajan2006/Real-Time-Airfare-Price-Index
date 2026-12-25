"""
run_pipeline.py
===============
End-to-end demonstration script for Modules 1 → 2 → 3.

Usage:
    python run_pipeline.py
"""
from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule

console = Console()


def main() -> None:
    console.print()
    console.print(
        Panel.fit(
            "[bold cyan]✈  Real-Time Airfare Price Index for India[/bold cyan]\n"
            "[dim]End-to-end pipeline demo: Collection → Cleaning → Database[/dim]",
            border_style="cyan",
        )
    )
    console.print()

    # ── Module 1: Collect ──────────────────────────────────────────────────────
    console.print(Rule("[bold blue]Module 1 — Data Collection[/bold blue]"))
    from scraper.collectors.india_airlines import IndiaAirfareCollector

    collector = IndiaAirfareCollector(booking_windows=[1, 7, 14, 30, 60])
    records, summary = collector.run()

    console.print(
        f"\n[bold green]✅ Module 1 complete:[/bold green] "
        f"[white]{summary.records_collected:,} records collected from "
        f"{summary.routes_attempted} routes in {summary.duration_seconds}s[/white]\n"
    )

    # ── Module 2: Clean ───────────────────────────────────────────────────────
    console.print(Rule("[bold yellow]Module 2 — Data Cleaning[/bold yellow]"))
    from data_processing.cleaning import clean_records

    result = clean_records(records)

    console.print(
        f"[bold green]✅ Module 2 complete:[/bold green] "
        f"[white]{result.clean_count:,} clean records, "
        f"{result.route_view_count:,} route-view rows[/white]\n"
    )

    # ── Module 3: Database ────────────────────────────────────────────────────
    console.print(Rule("[bold magenta]Module 3 — Database Storage[/bold magenta]"))
    from database.db import init_db, save_fare_observations, save_daily_index

    init_db()

    obs_result = save_fare_observations(result.cleaned_df)
    idx_result = save_daily_index(result.route_view_df)

    console.print(
        f"\n[bold green]✅ Module 3 complete:[/bold green] "
        f"[white]{obs_result['inserted']:,} fare observations saved, "
        f"{idx_result['inserted']:,} index rows saved[/white]\n"
    )

    # ── Final summary ─────────────────────────────────────────────────────────
    console.print(
        Panel.fit(
            f"[bold green]Pipeline complete! ✈[/bold green]\n\n"
            f"  Collected : [cyan]{summary.records_collected:,}[/cyan] raw records\n"
            f"  Cleaned   : [cyan]{result.clean_count:,}[/cyan] records "
            f"({result.removed_exact_duplicates} duplicates removed)\n"
            f"  Route view: [cyan]{result.route_view_count:,}[/cyan] rows\n"
            f"  Saved     : [cyan]{obs_result['inserted']:,}[/cyan] fare observations\n"
            f"  Index rows: [cyan]{idx_result['inserted']:,}[/cyan] daily index rows\n\n"
            f"  Database  : [dim]airfare_index.db[/dim]",
            border_style="green",
            title="[bold]Summary[/bold]",
        )
    )


if __name__ == "__main__":
    main()
