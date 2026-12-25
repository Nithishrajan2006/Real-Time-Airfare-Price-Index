"""
tests/test_index.py
===================
Unit tests for Module 4: index_calculation/calculator.py
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Dict, Tuple

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, DailyPriceIndex, FareObservation
from index_calculation.calculator import (
    ALL_DEST,
    ALL_ORIGIN,
    BASE_INDEX_VALUE,
    INDEX_BOOKING_WINDOW,
    ROUTE_WEIGHTS,
    compute_laspeyres_index,
    compute_route_mean_fares,
    deduplicate_flights,
    load_observations_for_date,
    run_index_calculation,
    save_index_results,
)


# ── In-memory DB fixture ──────────────────────────────────────────────────────

@pytest.fixture(scope="function")
def mem_engine():
    # Named shared in-memory DB so all connections see the same data
    import uuid
    db_name = uuid.uuid4().hex
    engine = create_engine(
        f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
        echo=False,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(scope="function")
def mem_session(mem_engine):
    Session = sessionmaker(bind=mem_engine)
    session = Session()
    session.begin()
    yield session
    session.rollback()
    session.close()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_obs_df(
    origin: str = "DEL",
    dest: str = "BOM",
    prices: list[float] | None = None,
    flight_prefix: str = "6E",
    source: str = "MakeMyTrip",
    booking_window: int = INDEX_BOOKING_WINDOW,
    dep_date: date | None = None,
) -> pd.DataFrame:
    if prices is None:
        prices = [3000.0, 3200.0, 3500.0]
    dep = dep_date or (date.today() + timedelta(days=booking_window))
    rows = []
    for i, price in enumerate(prices):
        rows.append(
            {
                "origin": origin,
                "destination": dest,
                "flight_number": f"{flight_prefix}-{200 + i}",
                "departure_date": dep,
                "price": price,
                "source": source,
                "airline": "IndiGo",
            }
        )
    return pd.DataFrame(rows)


# ── deduplicate_flights() ─────────────────────────────────────────────────────

class TestDeduplicateFlights:

    def test_empty_df_returns_empty(self):
        result = deduplicate_flights(pd.DataFrame())
        assert result.empty

    def test_no_duplicates_unchanged(self):
        df = _make_obs_df(prices=[3000.0, 3500.0, 4000.0])
        result = deduplicate_flights(df)
        assert len(result) == 3

    def test_cross_source_duplicate_keeps_cheapest(self):
        """Same flight, two sources — keep the cheaper one."""
        dep = date.today() + timedelta(days=14)
        df = pd.DataFrame([
            {"origin": "DEL", "destination": "BOM", "flight_number": "6E-204",
             "departure_date": dep, "price": 4000.0, "source": "MakeMyTrip", "airline": "IndiGo"},
            {"origin": "DEL", "destination": "BOM", "flight_number": "6E-204",
             "departure_date": dep, "price": 3200.0, "source": "Cleartrip", "airline": "IndiGo"},
        ])
        result = deduplicate_flights(df)
        assert len(result) == 1
        assert result.iloc[0]["price"] == 3200.0
        assert result.iloc[0]["source"] == "Cleartrip"

    def test_different_flights_all_kept(self):
        dep = date.today() + timedelta(days=14)
        df = pd.DataFrame([
            {"origin": "DEL", "destination": "BOM", "flight_number": "6E-204",
             "departure_date": dep, "price": 3000.0, "source": "MakeMyTrip", "airline": "IndiGo"},
            {"origin": "DEL", "destination": "BOM", "flight_number": "AI-101",
             "departure_date": dep, "price": 4500.0, "source": "MakeMyTrip", "airline": "Air India"},
        ])
        result = deduplicate_flights(df)
        assert len(result) == 2

    def test_three_sources_same_flight_keeps_cheapest(self):
        dep = date.today() + timedelta(days=14)
        df = pd.DataFrame([
            {"origin": "DEL", "destination": "BOM", "flight_number": "6E-204",
             "departure_date": dep, "price": 4500.0, "source": "MakeMyTrip", "airline": "IndiGo"},
            {"origin": "DEL", "destination": "BOM", "flight_number": "6E-204",
             "departure_date": dep, "price": 3100.0, "source": "Ixigo", "airline": "IndiGo"},
            {"origin": "DEL", "destination": "BOM", "flight_number": "6E-204",
             "departure_date": dep, "price": 3300.0, "source": "Cleartrip", "airline": "IndiGo"},
        ])
        result = deduplicate_flights(df)
        assert len(result) == 1
        assert result.iloc[0]["price"] == 3100.0

    def test_different_departure_dates_both_kept(self):
        df = pd.DataFrame([
            {"origin": "DEL", "destination": "BOM", "flight_number": "6E-204",
             "departure_date": date.today() + timedelta(days=14),
             "price": 3000.0, "source": "MakeMyTrip", "airline": "IndiGo"},
            {"origin": "DEL", "destination": "BOM", "flight_number": "6E-204",
             "departure_date": date.today() + timedelta(days=15),
             "price": 3200.0, "source": "MakeMyTrip", "airline": "IndiGo"},
        ])
        result = deduplicate_flights(df)
        assert len(result) == 2


# ── compute_route_mean_fares() ────────────────────────────────────────────────

class TestComputeRouteMeanFares:

    def test_empty_returns_empty_dict(self):
        result = compute_route_mean_fares(pd.DataFrame())
        assert result == {}

    def test_single_route_single_fare(self):
        df = _make_obs_df(origin="DEL", dest="BOM", prices=[3000.0])
        result = compute_route_mean_fares(df)
        assert ("DEL", "BOM") in result
        assert result[("DEL", "BOM")] == pytest.approx(3000.0)

    def test_single_route_mean_of_multiple_fares(self):
        df = _make_obs_df(prices=[3000.0, 4000.0])
        result = compute_route_mean_fares(df)
        assert result[("DEL", "BOM")] == pytest.approx(3500.0)

    def test_multiple_routes_computed_separately(self):
        dep = date.today() + timedelta(days=14)
        df = pd.DataFrame([
            {"origin": "DEL", "destination": "BOM", "flight_number": "6E-1",
             "departure_date": dep, "price": 3000.0, "source": "MakeMyTrip", "airline": "IndiGo"},
            {"origin": "DEL", "destination": "BLR", "flight_number": "6E-2",
             "departure_date": dep, "price": 4000.0, "source": "MakeMyTrip", "airline": "IndiGo"},
        ])
        result = compute_route_mean_fares(df)
        assert result[("DEL", "BOM")] == pytest.approx(3000.0)
        assert result[("DEL", "BLR")] == pytest.approx(4000.0)

    def test_returns_float_values(self):
        df = _make_obs_df(prices=[3100.0])
        result = compute_route_mean_fares(df)
        for v in result.values():
            assert isinstance(v, float)


# ── compute_laspeyres_index() ─────────────────────────────────────────────────

class TestComputeLaspeyreyIndex:

    def _all_routes_equal(self, multiplier: float = 1.0) -> tuple[dict, dict]:
        """Helper: current = multiplier × base for all routes."""
        base = {r: 3500.0 for r in ROUTE_WEIGHTS}
        current = {r: v * multiplier for r, v in base.items()}
        return current, base

    def test_equal_prices_give_base_100(self):
        current, base = self._all_routes_equal(1.0)
        composite, _ = compute_laspeyres_index(current, base)
        assert composite == pytest.approx(BASE_INDEX_VALUE, abs=0.01)

    def test_10pct_increase_gives_index_110(self):
        current, base = self._all_routes_equal(1.10)
        composite, _ = compute_laspeyres_index(current, base)
        assert composite == pytest.approx(110.0, abs=0.01)

    def test_10pct_decrease_gives_index_90(self):
        current, base = self._all_routes_equal(0.90)
        composite, _ = compute_laspeyres_index(current, base)
        assert composite == pytest.approx(90.0, abs=0.01)

    def test_route_indices_returned_per_route(self):
        current, base = self._all_routes_equal(1.05)
        _, route_indices = compute_laspeyres_index(current, base)
        for route in ROUTE_WEIGHTS:
            assert route in route_indices
            assert route_indices[route] == pytest.approx(105.0, abs=0.1)

    def test_missing_route_excluded_gracefully(self):
        """If one route's current fare is missing, composite still computed."""
        base = {r: 3500.0 for r in ROUTE_WEIGHTS}
        routes = list(ROUTE_WEIGHTS.keys())
        current = {r: 3500.0 for r in routes[:-1]}  # one route missing
        composite, route_indices = compute_laspeyres_index(current, base)
        # Should return a valid number, not 100 exactly (re-normalised)
        assert isinstance(composite, float)
        assert 90 < composite < 115  # reasonable range

    def test_zero_base_fare_route_excluded(self):
        base = {r: 3500.0 for r in ROUTE_WEIGHTS}
        first_route = list(ROUTE_WEIGHTS.keys())[0]
        base[first_route] = 0.0  # bad base data
        current = {r: 3500.0 for r in ROUTE_WEIGHTS}
        composite, _ = compute_laspeyres_index(current, base)
        assert isinstance(composite, float)

    def test_weights_sum_verified(self):
        assert abs(sum(ROUTE_WEIGHTS.values()) - 1.0) < 1e-9


# ── save_index_results() ──────────────────────────────────────────────────────

class TestSaveIndexResults:

    def test_saves_route_rows_and_composite(self, monkeypatch, mem_engine):
        """Patch database.db.SessionLocal to use the in-memory engine."""
        import database.db as db_mod

        Base.metadata.create_all(bind=mem_engine)
        from sqlalchemy.orm import sessionmaker as SM
        MemSession = SM(bind=mem_engine, autocommit=False, autoflush=False)
        monkeypatch.setattr(db_mod, "SessionLocal", MemSession)

        today = date.today()
        dep = today + timedelta(days=INDEX_BOOKING_WINDOW)
        df = pd.DataFrame([
            {"origin": o, "destination": d,
             "flight_number": f"6E-{i}",
             "departure_date": dep,
             "price": 3500.0 + i * 100,
             "source": "MakeMyTrip", "airline": "IndiGo"}
            for i, (o, d) in enumerate(ROUTE_WEIGHTS.keys())
        ])

        current_fares = {r: 3500.0 + i * 100 for i, r in enumerate(ROUTE_WEIGHTS)}
        route_indices = {r: 100.0 for r in ROUTE_WEIGHTS}

        result = save_index_results(
            index_date=today,
            current_fares=current_fares,
            deduped_df=df,
            route_indices=route_indices,
            composite_index=100.0,
        )
        # Should save len(ROUTE_WEIGHTS) + 1 (composite) rows
        expected = len(ROUTE_WEIGHTS) + 1
        assert result["inserted"] == expected

    def test_rerun_overwrites_existing(self, monkeypatch, mem_engine):
        """Running twice for the same date should not create duplicates."""
        import database.db as db_mod

        Base.metadata.create_all(bind=mem_engine)
        from sqlalchemy.orm import sessionmaker as SM
        MemSession = SM(bind=mem_engine, autocommit=False, autoflush=False)
        monkeypatch.setattr(db_mod, "SessionLocal", MemSession)

        today = date.today()
        dep = today + timedelta(days=INDEX_BOOKING_WINDOW)
        df = pd.DataFrame([
            {"origin": o, "destination": d, "flight_number": f"6E-{i}",
             "departure_date": dep, "price": 3500.0,
             "source": "MakeMyTrip", "airline": "IndiGo"}
            for i, (o, d) in enumerate(ROUTE_WEIGHTS.keys())
        ])
        current_fares = {r: 3500.0 for r in ROUTE_WEIGHTS}
        route_indices = {r: 100.0 for r in ROUTE_WEIGHTS}

        save_index_results(today, current_fares, df, route_indices, 100.0)
        save_index_results(today, current_fares, df, route_indices, 102.0)

        s = MemSession()
        total = s.query(DailyPriceIndex).count()
        s.close()
        assert total == len(ROUTE_WEIGHTS) + 1


# ── run_index_calculation() integration ──────────────────────────────────────

class TestRunIndexCalculation:

    def test_no_data_returns_none_composite(self, monkeypatch, mem_engine):
        """With no DB data, composite_index should be None."""
        import database.db as db_mod

        Base.metadata.create_all(bind=mem_engine)
        from sqlalchemy.orm import sessionmaker as SM
        MemSession = SM(bind=mem_engine, autocommit=False, autoflush=False)
        monkeypatch.setattr(db_mod, "SessionLocal", MemSession)

        far_future = date.today() + timedelta(days=365)
        result = run_index_calculation(index_date=far_future, verbose=False)
        assert result["composite_index"] is None

    def test_with_data_returns_numeric_composite(self, monkeypatch, mem_engine):
        """Seed some fare observations then run the calculator."""
        import database.db as db_mod

        Base.metadata.create_all(bind=mem_engine)
        from sqlalchemy.orm import sessionmaker as SM
        MemSession = SM(bind=mem_engine, autocommit=False, autoflush=False)
        monkeypatch.setattr(db_mod, "SessionLocal", MemSession)

        today = date.today()
        dep = today + timedelta(days=INDEX_BOOKING_WINDOW)

        s = MemSession()
        s.begin()
        for i, (origin, dest) in enumerate(ROUTE_WEIGHTS.keys()):
            for j in range(3):
                obs = FareObservation(
                    airline="IndiGo",
                    flight_number=f"6E-{i*10+j}",
                    source="MakeMyTrip",
                    origin=origin,
                    destination=dest,
                    departure_date=dep,
                    price=3500.0 + i * 200 + j * 50,
                    currency="INR",
                    collected_at=datetime.utcnow(),
                    stops=0,
                    booking_window_days=INDEX_BOOKING_WINDOW,
                    is_valid=True,
                )
                s.add(obs)
        s.commit()
        s.close()

        result = run_index_calculation(index_date=today, verbose=False)
        assert result["composite_index"] is not None
        assert isinstance(result["composite_index"], float)
        assert 0 < result["composite_index"] < 200

    def test_result_has_expected_keys(self, monkeypatch, mem_engine):
        import database.db as db_mod

        Base.metadata.create_all(bind=mem_engine)
        from sqlalchemy.orm import sessionmaker as SM
        MemSession = SM(bind=mem_engine, autocommit=False, autoflush=False)
        monkeypatch.setattr(db_mod, "SessionLocal", MemSession)

        far_future = date.today() + timedelta(days=366)
        result = run_index_calculation(index_date=far_future, verbose=False)
        for key in ["index_date", "composite_index", "route_indices", "records_used"]:
            assert key in result
