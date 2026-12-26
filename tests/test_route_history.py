"""
tests/test_route_history.py
===========================
Automated tests for all-routes historical price analysis (`GET /api/index/history`):
- Composite `ALL` kept separate.
- Basket route strictly isolated from unrelated routes and live observations.
- Non-basket route dynamically built from deduplicated `fare_observations`.
- Single-date route returns `sufficient_for_trend=False` (never fabricated).
- Uncollected route returns HTTP 404.
- Strict `source_mode="live"` vs `source_mode="sample"` separation.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, DailyPriceIndex, FareObservation


@pytest.fixture
def env(monkeypatch):
    import backend.main as main_mod
    import database.db as db_mod

    db_name = uuid.uuid4().hex
    engine = create_engine(
        f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    MemSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    monkeypatch.setattr(db_mod, "engine", engine)
    monkeypatch.setattr(db_mod, "SessionLocal", MemSession)
    monkeypatch.setattr(main_mod, "SessionLocal", MemSession)

    d0 = date.today() - timedelta(days=5)
    d1 = date.today() - timedelta(days=1)
    f0 = date.today() + timedelta(days=10)
    f1 = date.today() + timedelta(days=15)

    db = MemSession()
    try:
        db.add_all(
            [
                # Composite ALL
                DailyPriceIndex(origin="ALL", destination="ALL", index_date=d0, booking_window_days=14, median_fare=100.0, mean_fare=8000.0, min_fare=100.0, max_fare=100.0, num_observations=2),
                DailyPriceIndex(origin="ALL", destination="ALL", index_date=d1, booking_window_days=14, median_fare=110.0, mean_fare=8800.0, min_fare=110.0, max_fare=110.0, num_observations=2),
                # Basket route MAA-DEL
                DailyPriceIndex(origin="MAA", destination="DEL", index_date=d0, booking_window_days=14, median_fare=10000.0, mean_fare=10000.0, min_fare=9000.0, max_fare=11000.0, num_observations=10),
                DailyPriceIndex(origin="MAA", destination="DEL", index_date=d1, booking_window_days=14, median_fare=11500.0, mean_fare=11500.0, min_fare=10000.0, max_fare=12500.0, num_observations=10),
                # Unrelated route DEL-BOM (must NEVER leak into MAA-DEL or MAA-BOM!)
                DailyPriceIndex(origin="DEL", destination="BOM", index_date=d0, booking_window_days=14, median_fare=5000.0, mean_fare=5000.0, min_fare=4500.0, max_fare=5500.0, num_observations=10),
                # Stored live rows on MAA-DEL (must stay separate from sample series)
                FareObservation(airline="IndiGo", flight_number="6E-801", source="Google Flights (SerpApi)", origin="MAA", destination="DEL", departure_date=f0, price=12000.0, currency="INR", collected_at=datetime(2026, 12, 19), stops=0, booking_window_days=10),
                FareObservation(airline="IndiGo", flight_number="6E-802", source="Google Flights (SerpApi)", origin="MAA", destination="DEL", departure_date=f1, price=15000.0, currency="INR", collected_at=datetime(2026, 12, 19), stops=0, booking_window_days=15),
                # Non-basket route MAA-BOM (multi-date sample with cross-source duplicate!)
                FareObservation(airline="IndiGo", flight_number="6E-301", source="Ixigo", origin="MAA", destination="BOM", departure_date=f0, price=5000.0, currency="INR", collected_at=datetime(2026, 12, 19), stops=0, booking_window_days=10),
                FareObservation(airline="IndiGo", flight_number="6E-301", source="MakeMyTrip", origin="MAA", destination="BOM", departure_date=f0, price=7000.0, currency="INR", collected_at=datetime(2026, 12, 19), stops=0, booking_window_days=10),
                FareObservation(airline="IndiGo", flight_number="6E-302", source="Cleartrip", origin="MAA", destination="BOM", departure_date=f1, price=6000.0, currency="INR", collected_at=datetime(2026, 12, 19), stops=0, booking_window_days=15),
                # Single-date route DEL-HYD (insufficient for trend chart)
                FareObservation(airline="Air India", flight_number="AI-401", source="Ixigo", origin="DEL", destination="HYD", departure_date=f0, price=7500.0, currency="INR", collected_at=datetime(2026, 12, 19), stops=0, booking_window_days=10),
            ]
        )
        db.commit()
    finally:
        db.close()

    yield TestClient(main_mod.app), d0, d1, f0, f1
    engine.dispose()


class TestAllRoutesHistoryEndpoint:

    def test_composite_all_remains_separate(self, env):
        client, d0, d1, *_ = env
        r = client.get("/api/index/history", params={"route": "ALL", "days": 30})
        assert r.status_code == 200
        d = r.json()
        assert d["route"] == "ALL"
        assert d["data_source"] == "daily_price_index"
        assert d["data_mode"] == "simulated"
        assert d["sufficient_for_trend"] is True
        assert d["current_index"] == pytest.approx(110.0)

    def test_basket_route_strictly_isolated_and_reports_live_separately(self, env):
        client, d0, d1, *_ = env
        r = client.get("/api/index/history", params={"route": "MAA-DEL", "days": 30, "source_mode": "auto"})
        assert r.status_code == 200
        d = r.json()
        assert d["data_source"] == "daily_price_index"
        assert d["data_mode"] == "simulated"
        assert d["sample_observations"] == 0
        assert d["live_observations"] == 2
        assert d["data_points"][0]["index_value"] == pytest.approx(100.0)
        assert d["data_points"][1]["index_value"] == pytest.approx(115.0)
        assert d["data_points"][1]["avg_fare"] == pytest.approx(11500.0)

    def test_basket_route_live_only_mode_uses_stored_live_rows_only(self, env):
        client, _, _, f0, f1 = env
        r = client.get(
            "/api/index/history",
            params={
                "route": "MAA-DEL",
                "days": 30,
                "source_mode": "live",
                "group_by": "departure_date",
            },
        )
        assert r.status_code == 200
        d = r.json()
        assert d["data_source"] == "fare_observations_live"
        assert d["data_mode"] == "live_history"
        assert d["base_period_date"] == f0.isoformat()
        assert d["data_points"][0]["avg_fare"] == pytest.approx(12000.0)
        assert d["data_points"][0]["index_value"] == pytest.approx(100.0)
        assert d["data_points"][1]["avg_fare"] == pytest.approx(15000.0)
        assert d["data_points"][1]["index_value"] == pytest.approx(125.0)

    def test_non_basket_route_deduplicates_and_computes_own_base_100(self, env):
        client, _, _, f0, f1 = env
        r = client.get("/api/index/history", params={"route": "MAA-BOM", "days": 30})
        assert r.status_code == 200
        d = r.json()
        assert d["data_source"] == "fare_observations_sample"
        assert d["data_mode"] == "simulated"
        assert d["num_observations"] == 2  # 6E-301 deduped keeping 5000
        assert d["sufficient_for_trend"] is True
        assert d["base_period_date"] == f0.isoformat()
        assert d["data_points"][0]["avg_fare"] == pytest.approx(5000.0)
        assert d["data_points"][0]["index_value"] == pytest.approx(100.0)
        assert d["data_points"][1]["avg_fare"] == pytest.approx(6000.0)
        assert d["data_points"][1]["index_value"] == pytest.approx(120.0)
        assert d["data_points"][1]["pct_change_from_base"] == pytest.approx(20.0)

    def test_single_date_route_flags_insufficient_for_trend(self, env):
        client, *_ = env
        r = client.get("/api/index/history", params={"route": "DEL-HYD", "days": 30})
        assert r.status_code == 200
        d = r.json()
        assert d["sufficient_for_trend"] is False
        assert len(d["data_points"]) == 1
        assert d["data_points"][0]["avg_fare"] == pytest.approx(7500.0)

    def test_uncollected_route_returns_404_and_same_route_returns_400(self, env):
        client, *_ = env
        assert client.get("/api/index/history", params={"route": "GAU-IXB", "days": 30}).status_code == 404
        assert client.get("/api/index/history", params={"route": "DEL-DEL", "days": 30}).status_code == 400
        assert client.get("/api/index/history", params={"route": "MAA-BOM", "days": 30, "source_mode": "live"}).status_code == 404
