"""
tests/test_database.py
======================
Unit tests for Module 3: database ORM models and helper functions.
Uses an in-memory SQLite database — no files created on disk.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import List

import pandas as pd
import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from database.models import Base, DailyPriceIndex, FareObservation
from database.db import (
    save_fare_observations,
    save_daily_index,
    db_health_check,
    init_db,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="function")
def in_memory_engine():
    """Create a fresh in-memory SQLite engine for each test."""
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(scope="function")
def db_session(in_memory_engine):
    """Provide a transactional session that is rolled back after each test."""
    Session = sessionmaker(bind=in_memory_engine)
    session = Session()
    session.begin()   # ensure an open transaction so begin_nested() works
    yield session
    session.rollback()
    session.close()


def _make_fare_df(n: int = 5, base_price: float = 3000.0) -> pd.DataFrame:
    """Return a minimal cleaned DataFrame suitable for save_fare_observations."""
    today = date.today()
    rows = []
    for i in range(n):
        rows.append({
            "airline": "IndiGo",
            "flight_number": f"6E-{200 + i}",
            "source": "MakeMyTrip",
            "origin": "DEL",
            "destination": "BOM",
            "departure_date": today + timedelta(days=14 + i),
            "price": base_price + i * 100,
            "currency": "INR",
            "collected_at": datetime.utcnow(),
            "stops": 0,
            "booking_window_days": 14,
        })
    return pd.DataFrame(rows)


def _make_route_view_df(n: int = 3) -> pd.DataFrame:
    """Create n route-view rows with distinct (origin, destination, booking_window_days)."""
    routes = [
        ("DEL", "BOM", 7),
        ("DEL", "BLR", 14),
        ("BOM", "BLR", 30),
        ("MAA", "DEL", 7),
        ("CJB", "MAA", 14),
    ]
    today = date.today()
    rows = []
    for i in range(min(n, len(routes))):
        origin, destination, window = routes[i]
        rows.append({
            "origin": origin,
            "destination": destination,
            "departure_date": today + timedelta(days=window),
            "booking_window_days": window,
            "min_price": 3000.0 + i * 100,
            "max_price": 4000.0 + i * 100,
            "avg_price": 3500.0 + i * 100,
            "num_observations": 5,
            "airlines_observed": "IndiGo, Air India",
        })
    return pd.DataFrame(rows)


# ── Schema tests ──────────────────────────────────────────────────────────────

class TestSchema:

    def test_fare_observations_table_exists(self, in_memory_engine):
        inspector = inspect(in_memory_engine)
        assert "fare_observations" in inspector.get_table_names()

    def test_daily_price_index_table_exists(self, in_memory_engine):
        inspector = inspect(in_memory_engine)
        assert "daily_price_index" in inspector.get_table_names()

    def test_fare_observations_columns(self, in_memory_engine):
        inspector = inspect(in_memory_engine)
        cols = {c["name"] for c in inspector.get_columns("fare_observations")}
        required = {
            "id", "airline", "flight_number", "source",
            "origin", "destination", "departure_date", "price",
            "currency", "collected_at", "stops", "booking_window_days", "is_valid",
        }
        assert required.issubset(cols)

    def test_daily_price_index_columns(self, in_memory_engine):
        inspector = inspect(in_memory_engine)
        cols = {c["name"] for c in inspector.get_columns("daily_price_index")}
        required = {
            "id", "origin", "destination", "index_date",
            "booking_window_days", "median_fare", "mean_fare",
            "min_fare", "max_fare", "num_observations", "computed_at",
        }
        assert required.issubset(cols)


# ── FareObservation ORM tests ─────────────────────────────────────────────────

class TestFareObservationORM:

    def test_insert_single_record(self, db_session):
        obs = FareObservation(
            airline="IndiGo",
            flight_number="6E-204",
            source="MakeMyTrip",
            origin="DEL",
            destination="BOM",
            departure_date=date.today() + timedelta(days=14),
            price=3500.0,
            currency="INR",
            collected_at=datetime.utcnow(),
            stops=0,
            booking_window_days=14,
        )
        db_session.add(obs)
        db_session.flush()
        assert obs.id is not None

    def test_insert_and_query(self, db_session):
        obs = FareObservation(
            airline="Air India",
            flight_number="AI-101",
            source="Cleartrip",
            origin="BOM",
            destination="BLR",
            departure_date=date.today() + timedelta(days=7),
            price=4200.0,
            currency="INR",
            collected_at=datetime.utcnow(),
            stops=0,
            booking_window_days=7,
        )
        db_session.add(obs)
        db_session.flush()

        fetched = db_session.query(FareObservation).filter_by(flight_number="AI-101").first()
        assert fetched is not None
        assert fetched.price == pytest.approx(4200.0)
        assert fetched.origin == "BOM"
        assert fetched.destination == "BLR"

    def test_repr_contains_flight_number(self, db_session):
        obs = FareObservation(
            airline="IndiGo",
            flight_number="6E-999",
            source="Ixigo",
            origin="MAA",
            destination="DEL",
            departure_date=date.today() + timedelta(days=30),
            price=5000.0,
            currency="INR",
            collected_at=datetime.utcnow(),
            stops=0,
            booking_window_days=30,
        )
        assert "6E-999" in repr(obs)

    def test_is_valid_defaults_true(self, db_session):
        obs = FareObservation(
            airline="IndiGo",
            flight_number="6E-200",
            source="MakeMyTrip",
            origin="DEL",
            destination="BOM",
            departure_date=date.today() + timedelta(days=14),
            price=3200.0,
            currency="INR",
            collected_at=datetime.utcnow(),
        )
        db_session.add(obs)
        db_session.flush()
        assert obs.is_valid is True


# ── DailyPriceIndex ORM tests ─────────────────────────────────────────────────

class TestDailyPriceIndexORM:

    def test_insert_index_row(self, db_session):
        idx = DailyPriceIndex(
            origin="DEL",
            destination="BOM",
            index_date=date.today(),
            booking_window_days=14,
            median_fare=3500.0,
            mean_fare=3600.0,
            min_fare=3000.0,
            max_fare=4500.0,
            num_observations=20,
            computed_at=datetime.utcnow(),
        )
        db_session.add(idx)
        db_session.flush()
        assert idx.id is not None

    def test_repr_contains_route(self, db_session):
        idx = DailyPriceIndex(
            origin="BOM",
            destination="BLR",
            index_date=date.today(),
            booking_window_days=7,
            median_fare=2800.0,
            mean_fare=2900.0,
            min_fare=2600.0,
            max_fare=3400.0,
            num_observations=10,
            computed_at=datetime.utcnow(),
        )
        assert "BOM" in repr(idx)
        assert "BLR" in repr(idx)


# ── save_fare_observations() tests ────────────────────────────────────────────

class TestSaveFareObservations:

    def test_inserts_all_rows(self, db_session):
        df = _make_fare_df(5)
        result = save_fare_observations(df, session=db_session)
        assert result["inserted"] == 5
        assert result["errors"] == 0

    def test_returns_dict_with_expected_keys(self, db_session):
        df = _make_fare_df(3)
        result = save_fare_observations(df, session=db_session)
        assert "inserted" in result
        assert "skipped_duplicates" in result
        assert "errors" in result

    def test_duplicate_rows_are_skipped(self, db_session):
        df = _make_fare_df(1)
        # Save twice
        save_fare_observations(df, session=db_session)
        db_session.commit()
        result2 = save_fare_observations(df, session=db_session)
        assert result2["skipped_duplicates"] == 1

    def test_empty_dataframe(self, db_session):
        df = pd.DataFrame()
        result = save_fare_observations(df, session=db_session)
        assert result["inserted"] == 0

    def test_rows_persisted_in_db(self, db_session):
        df = _make_fare_df(4)
        save_fare_observations(df, session=db_session)
        db_session.commit()
        count = db_session.query(FareObservation).count()
        assert count == 4


# ── save_daily_index() tests ──────────────────────────────────────────────────

class TestSaveDailyIndex:

    def test_inserts_index_rows(self, db_session):
        df = _make_route_view_df(3)
        result = save_daily_index(df, index_date=date.today(), session=db_session)
        assert result["inserted"] == 3

    def test_returns_expected_keys(self, db_session):
        df = _make_route_view_df(2)
        result = save_daily_index(df, session=db_session)
        assert set(result.keys()) == {"inserted", "skipped_duplicates", "errors"}

    def test_duplicate_index_rows_skipped(self, db_session):
        df = _make_route_view_df(1)
        save_daily_index(df, index_date=date.today(), session=db_session)
        db_session.commit()
        result2 = save_daily_index(df, index_date=date.today(), session=db_session)
        assert result2["skipped_duplicates"] == 1


# ── db_health_check() ─────────────────────────────────────────────────────────

class TestDbHealthCheck:

    def test_health_check_returns_bool(self):
        result = db_health_check()
        # Either True (db reachable) or False (not configured) — just must be bool
        assert isinstance(result, bool)
