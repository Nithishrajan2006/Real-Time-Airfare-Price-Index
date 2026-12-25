"""
index_calculation/calculator.py
================================
Module 4 — Laspeyres Airfare Price Index (RAPI) Calculator.

Algorithm
---------
1.  Load all valid fare observations from `fare_observations` for a given
    collection date (defaults to today).
2.  Deduplicate: for each unique (flight_number, departure_date) keep only
    the **lowest observed price** across all sources — this prevents the same
    flight listed by multiple OTAs from being double-counted.
3.  For each route compute the **route mean fare** (arithmetic mean across
    deduplicated flights for the standard booking window).
4.  Compute the Laspeyres composite index (matching docs/methodology.md):

        RAPI_t = (Σ p_i_t × q_i_0) / (Σ p_i_0 × q_i_0) × 100

    where q_i_0 is the fixed base-period passenger-volume share of route i
    (`ROUTE_WEIGHTS`) and p_i_0 is the earliest stored DB mean fare for that
    route (returned alongside its actual `base_period_date`). Only routes
    present with positive fares in both numerator and denominator are included.

5.  Persist per-route index rows and the composite "ALL" index row into
    `daily_price_index`, then print a colourful rich summary.

Usage (standalone)
------------------
    python -m index_calculation.calculator          # today
    python -m index_calculation.calculator --date 2026-12-01
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

import pandas as pd
from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from sqlalchemy import text

from backend.config import settings
from database.db import SessionLocal, init_db
from database.models import DailyPriceIndex, FareObservation

console = Console()

# ── Route basket & weights ────────────────────────────────────────────────────
# Weights are proportional to DGCA annual domestic pax share for these routes.
# They must sum to 1.0.
ROUTE_WEIGHTS: Dict[Tuple[str, str], float] = {
    ("DEL", "BOM"): 0.22,
    ("DEL", "BLR"): 0.18,
    ("BOM", "BLR"): 0.16,
    ("MAA", "DEL"): 0.15,
    ("BLR", "HYD"): 0.15,
    ("CJB", "MAA"): 0.14,
}
assert abs(sum(ROUTE_WEIGHTS.values()) - 1.0) < 1e-9, "Weights must sum to 1.0"

# Standard booking window used for the daily index (days before departure).
# Using 14 days as the reference window — represents the most typical leisure
# booking horizon for Indian domestic travel.
INDEX_BOOKING_WINDOW: int = 14

# The composite "ALL" route sentinel stored in daily_price_index
ALL_ORIGIN = "ALL"
ALL_DEST = "ALL"

BASE_INDEX_VALUE = 100.0

# Authorised live-provider source labels (kept strictly separate from synthetic
# sample/historical data so index & analytics calculations never mix them).
LIVE_SOURCES: frozenset[str] = frozenset(
    {
        "Google Flights (SerpApi)",
        "Amadeus Live API",
        "Google Flights (Apify)",
    }
)


# ── Core calculation functions ────────────────────────────────────────────────

def _get_db_session():
    """Always reads SessionLocal from database.db at call time — patchable in tests."""
    import database.db as _db_mod
    return _db_mod.SessionLocal()


def load_observations_for_date(
    collection_date: date,
    booking_window: int = INDEX_BOOKING_WINDOW,
    source_mode: str = "sample",
) -> pd.DataFrame:
    """
    Load fare_observations for flights departing `booking_window` days after
    `collection_date`.

    `source_mode`:
      - `"sample"` (default): synthetic historical/calibrated sources only
      - `"live"`: authorised live-provider sources only
      - `"all"`: all sources (avoid mixing unless explicitly requested)
    """
    departure_date = collection_date + timedelta(days=booking_window)
    db = _get_db_session()
    try:
        q = db.query(FareObservation).filter(
            FareObservation.departure_date == departure_date,
            FareObservation.booking_window_days == booking_window,
            FareObservation.is_valid == True,
        )
        if source_mode == "sample":
            q = q.filter(FareObservation.source.notin_(LIVE_SOURCES))
        elif source_mode == "live":
            q = q.filter(FareObservation.source.in_(LIVE_SOURCES))
        rows = q.all()
        if not rows:
            return pd.DataFrame()
        return pd.DataFrame(
            [
                {
                    "origin": r.origin,
                    "destination": r.destination,
                    "flight_number": r.flight_number,
                    "departure_date": r.departure_date,
                    "price": r.price,
                    "source": r.source,
                    "airline": r.airline,
                }
                for r in rows
            ]
        )
    finally:
        db.close()


def deduplicate_flights(df: pd.DataFrame) -> pd.DataFrame:
    """
    For each unique (flight_number, departure_date) across all sources,
    keep only the row with the **lowest price**.

    This eliminates double-counting when the same physical flight is listed
    by multiple OTAs (e.g. 6E-204 on 2026-12-31 appears on both MakeMyTrip
    and Cleartrip — only the cheaper listing counts toward the index).
    """
    if df.empty:
        return df
    return (
        df.sort_values("price")
        .drop_duplicates(subset=["flight_number", "departure_date"], keep="first")
        .reset_index(drop=True)
    )


def compute_route_mean_fares(deduped_df: pd.DataFrame) -> Dict[Tuple[str, str], float]:
    """
    Compute the arithmetic mean fare per route from the deduplicated dataset.

    Returns {(origin, destination): mean_fare_INR}
    """
    if deduped_df.empty:
        return {}
    grouped = deduped_df.groupby(["origin", "destination"])["price"].mean()
    return {(orig, dest): float(mean) for (orig, dest), mean in grouped.items()}


def get_base_period_info(
    booking_window: int = INDEX_BOOKING_WINDOW,
) -> Tuple[Optional[date], Dict[Tuple[str, str], float]]:
    """
    Retrieve the earliest available `index_date` and corresponding `mean_fare`
    for each basket route from `daily_price_index` to use as the true
    base-period (p_i_0). Never fabricates a 2024 base date when DB history
    starts later.
    """
    db = _get_db_session()
    try:
        base_fares: Dict[Tuple[str, str], float] = {}
        dates_found: List[date] = []
        for origin, dest in ROUTE_WEIGHTS:
            row = (
                db.query(DailyPriceIndex)
                .filter(
                    DailyPriceIndex.origin == origin,
                    DailyPriceIndex.destination == dest,
                    DailyPriceIndex.booking_window_days == booking_window,
                    DailyPriceIndex.origin != ALL_ORIGIN,
                )
                .order_by(DailyPriceIndex.index_date.asc())
                .first()
            )
            if row and row.mean_fare > 0:
                base_fares[(origin, dest)] = float(row.mean_fare)
                dates_found.append(row.index_date)
        base_date = min(dates_found) if dates_found else None
        return base_date, base_fares
    finally:
        db.close()


def get_base_period_fares(booking_window: int = INDEX_BOOKING_WINDOW) -> Dict[Tuple[str, str], float]:
    """Retrieve base-period mean fares (p_i_0) per basket route."""
    _base_date, base_fares = get_base_period_info(booking_window=booking_window)
    return base_fares


def _fallback_base_fares() -> Dict[Tuple[str, str], float]:
    """Return the collector's base fares as the fallback base period."""
    from scraper.collectors.india_airlines import ROUTES
    # Apply standard 14-day window multiplier (midpoint ~1.15) to base fares
    result: Dict[Tuple[str, str], float] = {}
    for route, (base_fare, _dist, demand) in ROUTES.items():
        result[route] = base_fare * demand * 1.15
    return result


def compute_laspeyres_index(
    current_fares: Dict[Tuple[str, str], float],
    base_fares: Dict[Tuple[str, str], float],
) -> Tuple[float, Dict[Tuple[str, str], float]]:
    """
    Compute the classic Laspeyres composite index and per-route sub-indices,
    matching `docs/methodology.md` Section 5.1:

        RAPI_t = (Σ p_i_t × q_i_0) / (Σ p_i_0 × q_i_0) × 100

    where `q_i_0` is the fixed base-period passenger-volume share (`ROUTE_WEIGHTS`)
    for route `i`. Routes missing from either `current_fares` or `base_fares` (or
    with non-positive fares) are excluded from BOTH numerator and denominator.

    Returns
    -------
    (composite_index, {route: route_index_value})
    """
    route_indices: Dict[Tuple[str, str], float] = {}
    numerator = 0.0
    denominator = 0.0

    for route, qty_share in ROUTE_WEIGHTS.items():
        p_t = current_fares.get(route)
        p_0 = base_fares.get(route)
        if p_t is None or p_0 is None or p_t <= 0 or p_0 <= 0:
            console.print(
                f"  [yellow]⚠[/yellow]  Route {route[0]}→{route[1]} missing from "
                f"today's or base data; excluded from composite index."
            )
            continue
        route_index = (p_t / p_0) * BASE_INDEX_VALUE
        route_indices[route] = round(route_index, 4)
        numerator += p_t * qty_share
        denominator += p_0 * qty_share

    if denominator == 0:
        return BASE_INDEX_VALUE, route_indices

    composite = (numerator / denominator) * BASE_INDEX_VALUE
    return round(composite, 4), route_indices


# ── Persistence ───────────────────────────────────────────────────────────────

def save_index_results(
    index_date: date,
    current_fares: Dict[Tuple[str, str], float],
    deduped_df: pd.DataFrame,
    route_indices: Dict[Tuple[str, str], float],
    composite_index: float,
    booking_window: int = INDEX_BOOKING_WINDOW,
) -> dict[str, int]:
    """
    Persist per-route index rows and the composite ALL row into
    `daily_price_index`, using UPSERT (delete-then-insert) so re-runs
    on the same date overwrite stale values.
    """
    db = _get_db_session()
    if not db.in_transaction():
        db.begin()

    inserted = 0
    updated = 0

    try:
        for route, weight in ROUTE_WEIGHTS.items():
            origin, dest = route
            mean_fare = current_fares.get(route, 0.0)
            if mean_fare == 0:
                continue

            # Per-route stats from deduped data
            route_df = deduped_df[
                (deduped_df["origin"] == origin) & (deduped_df["destination"] == dest)
            ] if not deduped_df.empty else pd.DataFrame()

            min_f = float(route_df["price"].min()) if not route_df.empty else mean_fare
            max_f = float(route_df["price"].max()) if not route_df.empty else mean_fare
            med_f = float(route_df["price"].median()) if not route_df.empty else mean_fare
            n_obs = int(len(route_df))

            # Delete existing row for this date/route/window (upsert)
            with db.begin_nested():
                db.query(DailyPriceIndex).filter(
                    DailyPriceIndex.origin == origin,
                    DailyPriceIndex.destination == dest,
                    DailyPriceIndex.index_date == index_date,
                    DailyPriceIndex.booking_window_days == booking_window,
                ).delete()
                row = DailyPriceIndex(
                    origin=origin,
                    destination=dest,
                    index_date=index_date,
                    booking_window_days=booking_window,
                    median_fare=round(med_f, 2),
                    mean_fare=round(mean_fare, 2),
                    min_fare=round(min_f, 2),
                    max_fare=round(max_f, 2),
                    num_observations=max(n_obs, 1),
                    computed_at=datetime.utcnow(),
                )
                db.add(row)
            inserted += 1

        # Composite ALL row — re-normalise weighted mean over routes actually present
        present = [
            (w, current_fares[r])
            for r, w in ROUTE_WEIGHTS.items()
            if current_fares.get(r, 0.0) > 0
        ]
        total_w = sum(w for w, _ in present)
        composite_mean = (
            sum(w * p for w, p in present) / total_w
            if total_w > 0
            else 0.0
        )
        with db.begin_nested():
            db.query(DailyPriceIndex).filter(
                DailyPriceIndex.origin == ALL_ORIGIN,
                DailyPriceIndex.destination == ALL_DEST,
                DailyPriceIndex.index_date == index_date,
                DailyPriceIndex.booking_window_days == booking_window,
            ).delete()
            composite_row = DailyPriceIndex(
                origin=ALL_ORIGIN,
                destination=ALL_DEST,
                index_date=index_date,
                booking_window_days=booking_window,
                median_fare=round(composite_index, 4),
                mean_fare=round(composite_mean, 2),
                min_fare=round(composite_index, 4),
                max_fare=round(composite_index, 4),
                num_observations=len(route_indices),
                computed_at=datetime.utcnow(),
            )
            db.add(composite_row)
        inserted += 1

        db.commit()
    except Exception as exc:
        db.rollback()
        console.print(f"[red]Index save failed: {exc}[/red]")
        raise
    finally:
        db.close()

    return {"inserted": inserted, "updated": updated}


# ── Full pipeline entry point ─────────────────────────────────────────────────

def run_index_calculation(
    index_date: Optional[date] = None,
    booking_window: int = INDEX_BOOKING_WINDOW,
    verbose: bool = True,
) -> dict:
    """
    Run the full index calculation for `index_date` and persist results.

    Returns a summary dict with composite_index, route_indices, and counts.
    """
    target_date = index_date or date.today()
    if verbose:
        console.rule(
            f"[bold cyan]  RAPI Calculator -- {target_date}  [/bold cyan]"
        )

    # ── Step 1: Load & deduplicate ────────────────────────────────────────────
    raw_df = load_observations_for_date(target_date, booking_window)
    if raw_df.empty:
        if verbose:
            console.print(
                f"[yellow]⚠  No fare observations found for {target_date} "
                f"(window={booking_window}d). Skipping calculation.[/yellow]"
            )
        return {
            "index_date": str(target_date),
            "composite_index": None,
            "route_indices": {},
            "records_used": 0,
        }

    deduped_df = deduplicate_flights(raw_df)
    dedup_removed = len(raw_df) - len(deduped_df)

    if verbose:
        console.print(
            f"  [blue]Step 1[/blue]  Loaded [bold]{len(raw_df)}[/bold] observations, "
            f"deduplicated to [bold green]{len(deduped_df)}[/bold green] "
            f"([yellow]{dedup_removed} cross-source dupes removed[/yellow])"
        )

    # ── Step 2: Current route mean fares ─────────────────────────────────────
    current_fares = compute_route_mean_fares(deduped_df)
    if verbose:
        console.print(
            f"  [blue]Step 2[/blue]  Computed mean fares for "
            f"[bold]{len(current_fares)}[/bold] routes"
        )

    # ── Step 3: Base period fares ─────────────────────────────────────────────
    base_fares = get_base_period_fares(booking_window)
    if not base_fares:
        base_fares = _fallback_base_fares()
        if verbose:
            console.print(
                "  [blue]Step 3[/blue]  [dim]No DB history — using parametric "
                "base fares from collector[/dim]"
            )
    else:
        if verbose:
            console.print(
                f"  [blue]Step 3[/blue]  Loaded base-period fares from DB "
                f"([bold]{len(base_fares)}[/bold] routes)"
            )

    # ── Step 4: Laspeyres index ───────────────────────────────────────────────
    composite_index, route_indices = compute_laspeyres_index(current_fares, base_fares)
    if verbose:
        console.print(
            f"  [blue]Step 4[/blue]  Computed composite RAPI: "
            f"[bold {'green' if composite_index >= 100 else 'red'}]"
            f"{composite_index:.2f}[/bold {'green' if composite_index >= 100 else 'red'}]"
        )

    # ── Step 5: Persist ───────────────────────────────────────────────────────
    save_result = save_index_results(
        index_date=target_date,
        current_fares=current_fares,
        deduped_df=deduped_df,
        route_indices=route_indices,
        composite_index=composite_index,
        booking_window=booking_window,
    )
    if verbose:
        console.print(
            f"  [blue]Step 5[/blue]  Saved [bold green]{save_result['inserted']}[/bold green] "
            f"index rows to database"
        )

    # ── Step 6: Print summary table ───────────────────────────────────────────
    if verbose:
        _print_index_summary(
            index_date=target_date,
            composite_index=composite_index,
            current_fares=current_fares,
            base_fares=base_fares,
            route_indices=route_indices,
            deduped_count=len(deduped_df),
            dedup_removed=dedup_removed,
        )

    return {
        "index_date": str(target_date),
        "composite_index": composite_index,
        "route_indices": {f"{o}-{d}": v for (o, d), v in route_indices.items()},
        "records_used": len(deduped_df),
        "cross_source_dupes_removed": dedup_removed,
        "db_rows_saved": save_result["inserted"],
    }


def compute_booking_window_summary(
    origin: Optional[str] = None,
    destination: Optional[str] = None,
    windows: Optional[List[int]] = None,
    source_mode: str = "sample",
) -> List[dict]:
    """
    Secondary booking-window index (see `docs/methodology.md` Section 5.3).

    Aggregates valid `fare_observations` by `booking_window_days` AFTER
    deduplicating cross-source listings on `(flight_number, departure_date)`
    (lowest fare kept) so multi-OTA flights are never double-counted.

    Defaults to `source_mode="sample"` so live observations are never mixed
    with synthetic historical data.
    """
    target_windows = sorted(windows or [1, 3, 7, 14, 30, 60, 90])
    db = _get_db_session()
    try:
        q = db.query(FareObservation).filter(
            FareObservation.is_valid == True,
            FareObservation.booking_window_days.in_(target_windows),
        )
        if source_mode == "sample":
            q = q.filter(FareObservation.source.notin_(LIVE_SOURCES))
        elif source_mode == "live":
            q = q.filter(FareObservation.source.in_(LIVE_SOURCES))
        if origin and destination and origin != ALL_ORIGIN:
            q = q.filter(
                FareObservation.origin == origin.upper().strip(),
                FareObservation.destination == destination.upper().strip(),
            )
        rows = q.all()
    finally:
        db.close()

    if not rows:
        return []

    df = pd.DataFrame(
        [
            {
                "flight_number": r.flight_number,
                "departure_date": r.departure_date,
                "booking_window_days": int(r.booking_window_days),
                "price": float(r.price),
            }
            for r in rows
        ]
    )
    # Cross-source deduplication: keep cheapest price per physical flight/date
    deduped = deduplicate_flights(df)

    grouped = (
        deduped.groupby("booking_window_days")["price"]
        .agg(avg_fare="mean", min_fare="min", max_fare="max", num_observations="count")
        .reset_index()
        .sort_values("booking_window_days")
    )

    ref_row = grouped[grouped["booking_window_days"] == INDEX_BOOKING_WINDOW]
    ref_fare = float(ref_row["avg_fare"].iloc[0]) if not ref_row.empty else float(grouped["avg_fare"].mean())

    result: List[dict] = []
    for _, row in grouped.iterrows():
        avg_f = round(float(row["avg_fare"]), 2)
        idx_vs_14 = round((avg_f / ref_fare) * BASE_INDEX_VALUE, 2) if ref_fare > 0 else BASE_INDEX_VALUE
        result.append(
            {
                "booking_window_days": int(row["booking_window_days"]),
                "avg_fare": avg_f,
                "min_fare": round(float(row["min_fare"]), 2),
                "max_fare": round(float(row["max_fare"]), 2),
                "num_observations": int(row["num_observations"]),
                "index_vs_14d": idx_vs_14,
            }
        )
    return result


# ── Rich terminal output ──────────────────────────────────────────────────────

def _print_index_summary(
    index_date: date,
    composite_index: float,
    current_fares: Dict[Tuple[str, str], float],
    base_fares: Dict[Tuple[str, str], float],
    route_indices: Dict[Tuple[str, str], float],
    deduped_count: int,
    dedup_removed: int,
) -> None:
    """Print a colourful rich table with the per-route index breakdown."""

    # Determine index direction colour
    if composite_index > 105:
        idx_color = "red"
        idx_icon = "^"
    elif composite_index < 95:
        idx_color = "green"
        idx_icon = "v"
    else:
        idx_color = "yellow"
        idx_icon = "="

    table = Table(
        title=(
            f"[bold magenta]India Airfare Price Index -- {index_date}[/bold magenta]\n"
            f"[dim]Base Period = {BASE_INDEX_VALUE:.0f} | "
            f"Window = 14 days | Laspeyres formula[/dim]"
        ),
        show_header=True,
        header_style="bold white on dark_blue",
        border_style="bright_cyan",
        row_styles=["", "dim"],
        min_width=72,
    )
    table.add_column("Route", style="cyan", no_wrap=True, min_width=14)
    table.add_column("Weight", justify="right", style="dim white")
    table.add_column("Base Fare (₹)", justify="right", style="blue")
    table.add_column("Today Fare (₹)", justify="right", style="white")
    table.add_column("Route Index", justify="right")
    table.add_column("Δ vs Base", justify="right")

    for route in ROUTE_WEIGHTS:
        origin, dest = route
        weight = ROUTE_WEIGHTS[route]
        p_0 = base_fares.get(route, 0.0)
        p_t = current_fares.get(route, 0.0)
        idx_val = route_indices.get(route)

        if idx_val is None:
            table.add_row(
                f"{origin} → {dest}", f"{weight:.0%}", "—", "—",
                "[dim]n/a[/dim]", "[dim]—[/dim]",
            )
            continue

        delta_pct = (idx_val - BASE_INDEX_VALUE)
        delta_str = f"{delta_pct:+.1f}%"
        delta_color = "red" if delta_pct > 0 else "green"
        idx_color_route = "red" if idx_val > 105 else ("green" if idx_val < 95 else "yellow")

        table.add_row(
            f"{origin} → {dest}",
            f"{weight:.0%}",
            f"₹{p_0:,.0f}",
            f"₹{p_t:,.0f}",
            f"[{idx_color_route}]{idx_val:.2f}[/{idx_color_route}]",
            f"[{delta_color}]{delta_str}[/{delta_color}]",
        )

    table.add_section()
    table.add_row(
        "[bold]COMPOSITE (ALL)[/bold]",
        "100%",
        "—",
        "—",
        f"[bold {idx_color}]{idx_icon} {composite_index:.2f}[/bold {idx_color}]",
        f"[bold {idx_color}]{composite_index - BASE_INDEX_VALUE:+.2f}%[/bold {idx_color}]",
    )

    console.print()
    console.print(table)

    # Summary panel
    dedup_msg = (
        f"[dim]{dedup_removed} cross-source duplicates removed before calculation[/dim]"
        if dedup_removed
        else "[dim]No cross-source duplicates found[/dim]"
    )
    console.print(
        Panel.fit(
            f"[bold {idx_color}]{idx_icon}  Composite RAPI: {composite_index:.2f}[/bold {idx_color}]\n"
            f"[white]Observations used: {deduped_count:,}[/white]  |  {dedup_msg}",
            border_style=idx_color,
            title=f"[bold]India RAPI -- {index_date}[/bold]",
        )
    )
    console.print()


# ── CLI entry point ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run RAPI index calculation")
    parser.add_argument(
        "--date",
        type=lambda s: date.fromisoformat(s),
        default=date.today(),
        help="Calculation date (YYYY-MM-DD, default: today)",
    )
    parser.add_argument(
        "--window",
        type=int,
        default=INDEX_BOOKING_WINDOW,
        help=f"Booking window in days (default: {INDEX_BOOKING_WINDOW})",
    )
    args = parser.parse_args()

    init_db()
    result = run_index_calculation(index_date=args.date, booking_window=args.window)
    if result["composite_index"] is None:
        sys.exit(1)
