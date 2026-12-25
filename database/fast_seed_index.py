"""
database/fast_seed_index.py
============================
Fast batch insert for daily_price_index rows — bypasses the full
calculator pipeline by computing index values directly from the
already-seeded fare_observations, batch-inserting all rows at once.

Usage:
    python database/fast_seed_index.py
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Dict, Tuple

from sqlalchemy import func

from database.db import SessionLocal, init_db
from database.models import DailyPriceIndex, FareObservation
from index_calculation.calculator import (
    ALL_DEST,
    ALL_ORIGIN,
    BASE_INDEX_VALUE,
    INDEX_BOOKING_WINDOW,
    ROUTE_WEIGHTS,
    _fallback_base_fares,
    compute_laspeyres_index,
)

print("Fast index seeder starting...")
init_db()

db = SessionLocal()
db.begin()

today = date.today()

# Get all distinct collection dates from fare_observations
dates_rows = (
    db.query(func.date(FareObservation.collected_at).label("coll_date"))
    .filter(FareObservation.booking_window_days == INDEX_BOOKING_WINDOW)
    .distinct()
    .all()
)
collection_dates = sorted([date.fromisoformat(str(r.coll_date)) for r in dates_rows])
print(f"Found {len(collection_dates)} collection dates to process")

# Get fallback base fares once
base_fares = _fallback_base_fares()

rows_to_insert = []
for coll_date in collection_dates:
    dep_date = coll_date + timedelta(days=INDEX_BOOKING_WINDOW)

    # Load all observations for this collection date / booking window
    obs = (
        db.query(
            FareObservation.origin,
            FareObservation.destination,
            FareObservation.flight_number,
            FareObservation.departure_date,
            FareObservation.price,
        )
        .filter(
            FareObservation.departure_date == dep_date,
            FareObservation.booking_window_days == INDEX_BOOKING_WINDOW,
            FareObservation.is_valid == True,
        )
        .all()
    )

    if not obs:
        continue

    # Deduplicate: keep cheapest per (flight_number, departure_date)
    best: Dict[tuple, float] = {}
    route_prices: Dict[Tuple[str, str], list] = {}
    for row in obs:
        key = (row.flight_number, row.departure_date)
        if key not in best or row.price < best[key]:
            best[key] = row.price
        rkey = (row.origin, row.destination)
        if rkey not in route_prices:
            route_prices[rkey] = []
        route_prices[rkey].append(row.price)

    # Compute route mean fares
    current_fares: Dict[Tuple[str, str], float] = {}
    for route, prices in route_prices.items():
        # Only include basket routes
        if route in ROUTE_WEIGHTS:
            current_fares[route] = sum(prices) / len(prices)

    composite, route_indices = compute_laspeyres_index(current_fares, base_fares)
    composite_mean = sum(current_fares.get(r, 0.0) * w for r, w in ROUTE_WEIGHTS.items())

    # Per-route rows
    for (origin, dest) in ROUTE_WEIGHTS:
        prices = route_prices.get((origin, dest), [])
        if not prices:
            continue
        rows_to_insert.append(DailyPriceIndex(
            origin=origin,
            destination=dest,
            index_date=coll_date,
            booking_window_days=INDEX_BOOKING_WINDOW,
            median_fare=round(sorted(prices)[len(prices) // 2], 2),
            mean_fare=round(sum(prices) / len(prices), 2),
            min_fare=round(min(prices), 2),
            max_fare=round(max(prices), 2),
            num_observations=len(prices),
            computed_at=datetime.utcnow(),
        ))

    # Composite ALL row
    if composite:
        rows_to_insert.append(DailyPriceIndex(
            origin=ALL_ORIGIN,
            destination=ALL_DEST,
            index_date=coll_date,
            booking_window_days=INDEX_BOOKING_WINDOW,
            median_fare=round(composite, 4),
            mean_fare=round(composite_mean, 2),
            min_fare=round(composite, 4),
            max_fare=round(composite, 4),
            num_observations=len(route_indices),
            computed_at=datetime.utcnow(),
        ))

print(f"Inserting {len(rows_to_insert)} index rows...")

# Delete existing rows for these dates then bulk insert
for d in collection_dates:
    db.query(DailyPriceIndex).filter(DailyPriceIndex.index_date == d).delete()

db.bulk_save_objects(rows_to_insert)
db.commit()
db.close()

print(f"Done — {len(rows_to_insert)} index rows written to daily_price_index.")
