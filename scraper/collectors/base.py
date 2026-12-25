"""
scraper/collectors/base.py
==========================
Abstract base class that every airfare collector must implement.
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import List

from rich.console import Console
from rich.text import Text

from scraper.models import AirfareRecord, CollectionSummary

console = Console()


class BaseCollector(ABC):
    """
    Every concrete collector inherits from this class and implements
    `collect()`.  The base class handles:
      - timing the collection run
      - printing a coloured start/stop banner via rich
      - returning a CollectionSummary alongside the raw records
    """

    # Subclasses set this to identify themselves in logs
    SOURCE_NAME: str = "Unknown Source"

    def __init__(self) -> None:
        self._errors: int = 0
        self._records: List[AirfareRecord] = []

    # ── Public interface ──────────────────────────────────────────────────────

    def run(self) -> tuple[List[AirfareRecord], CollectionSummary]:
        """
        Wrapper that times `collect()` and prints a rich status banner.
        Returns (records, summary).
        """
        self._print_start_banner()
        t0 = time.perf_counter()

        records = self.collect()

        elapsed = time.perf_counter() - t0
        summary = CollectionSummary(
            source=self.SOURCE_NAME,
            routes_attempted=self._routes_attempted(),
            records_collected=len(records),
            errors=self._errors,
            duration_seconds=round(elapsed, 3),
        )
        self._print_end_banner(summary)
        return records, summary

    @abstractmethod
    def collect(self) -> List[AirfareRecord]:
        """
        Perform the actual data collection and return a list of
        validated AirfareRecord instances.
        """
        ...

    @abstractmethod
    def _routes_attempted(self) -> int:
        """Return the number of origin-destination pairs attempted."""
        ...

    # ── Rich terminal output helpers ──────────────────────────────────────────

    def _print_start_banner(self) -> None:
        console.rule(
            Text(f"  ✈  Starting collector: {self.SOURCE_NAME}  ✈  ", style="bold cyan")
        )

    def _print_end_banner(self, summary: CollectionSummary) -> None:
        status_color = "green" if summary.errors == 0 else "yellow"
        status_icon = "✅" if summary.errors == 0 else "⚠️ "
        console.print(
            f"\n[{status_color}]{status_icon} [{self.SOURCE_NAME}] "
            f"Collected [bold]{summary.records_collected}[/bold] records "
            f"across [bold]{summary.routes_attempted}[/bold] routes "
            f"in [bold]{summary.duration_seconds}s[/bold] "
            f"| Errors: [bold]{summary.errors}[/bold][/{status_color}]\n"
        )

    def _log_info(self, message: str) -> None:
        console.print(f"  [dim cyan]ℹ[/dim cyan]  {message}")

    def _log_success(self, message: str) -> None:
        console.print(f"  [green]✓[/green]  {message}")

    def _log_warning(self, message: str) -> None:
        console.print(f"  [yellow]⚠[/yellow]  {message}")
        self._errors += 1

    def _log_error(self, message: str) -> None:
        console.print(f"  [red]✗[/red]  [red]{message}[/red]")
        self._errors += 1
