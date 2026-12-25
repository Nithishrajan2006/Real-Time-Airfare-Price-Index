"""
tests/test_scheduler_and_windows.py
===================================
Unit & API tests for:
  - Module 7 scheduler (`scraper/scheduler/job.py`), including the summary
    formatting bug fix (`RAPI = N/A` and numeric RAPI formatting).
  - Secondary Booking-Window Index (`compute_booking_window_summary` in
    `index_calculation/calculator.py` and `GET /api/index/booking-windows`).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, FareObservation
from index_calculation.calculator import compute_booking_window_summary
from scraper.models import AirfareRecord
from scraper.scheduler.job import _print_run_summary, run_pipeline_once


@pytest.fixture
def temp_db(monkeypatch):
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

    # Seed realistic sample observations across booking windows
    today = date.today()
    s = MemSession()
    s.begin()
    samples = [
        ("DEL", "BOM", 1, 11000.0),
        ("DEL", "BOM", 3, 8500.0),
        ("DEL", "BOM", 7, 7200.0),
        ("DEL", "BOM", 14, 6400.0),
        ("DEL", "BOM", 30, 5600.0),
        ("DEL", "BOM", 60, 5200.0),
        ("DEL", "BOM", 90, 4900.0),
        ("CJB", "MAA", 14, 5200.0),
        ("CJB", "MAA", 30, 4400.0),
    ]
    for i, (orig, dest, window, price) in enumerate(samples):
        s.add(
            FareObservation(
                airline="IndiGo",
                flight_number=f"6E-{500 + i}",
                source="Ixigo",
                origin=orig,
                destination=dest,
                departure_date=today + timedelta(days=window),
                price=price,
                currency="INR",
                collected_at=datetime.utcnow(),
                stops=0,
                booking_window_days=window,
                is_valid=True,
            )
        )
    s.commit()
    s.close()

    yield TestClient(main_mod.app), MemSession
    engine.dispose()


class TestBookingWindowIndex:

    def test_all_routes_returns_ordered_windows(self, temp_db):
        pts = compute_booking_window_summary()
        windows = [p["booking_window_days"] for p in pts]
        assert windows == sorted(windows)
        assert 14 in windows
        ref = next(p for p in pts if p["booking_window_days"] == 14)
        assert ref["index_vs_14d"] == pytest.approx(100.0, abs=0.01)

    def test_route_filter_scopes_correctly(self, temp_db):
        pts = compute_booking_window_summary(origin="CJB", destination="MAA")
        assert len(pts) == 2
        assert {p["booking_window_days"] for p in pts} == {14, 30}
        assert pts[0]["avg_fare"] == pytest.approx(5200.0)
        assert pts[1]["avg_fare"] == pytest.approx(4400.0)

    def test_empty_route_returns_empty_list(self, temp_db):
        pts = compute_booking_window_summary(origin="HYD", destination="CJB")
        assert pts == []

    def test_endpoint_all_routes_200(self, temp_db):
        client, _ = temp_db
        resp = client.get("/api/index/booking-windows", params={"route": "ALL"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["route"] == "ALL"
        assert data["reference_window_days"] == 14
        assert data["data_mode"] == "simulated"
        assert len(data["windows"]) == 7

    def test_endpoint_bad_route_400(self, temp_db):
        client, _ = temp_db
        resp = client.get("/api/index/booking-windows", params={"route": "BAD"})
        assert resp.status_code == 400

    def test_endpoint_missing_route_404(self, temp_db):
        client, _ = temp_db
        resp = client.get("/api/index/booking-windows", params={"route": "HYD-CJB"})
        assert resp.status_code == 404


class TestSchedulerJob:

    def test_run_pipeline_once_handles_valid_and_none_rapi(self, temp_db, monkeypatch):
        import scraper.collectors.india_airlines as ia_mod
        import index_calculation.calculator as calc_mod

        rec = AirfareRecord(
            airline="IndiGo",
            flight_number="6E-911",
            source="MakeMyTrip",
            origin="DEL",
            destination="BOM",
            departure_date=date.today() + timedelta(days=14),
            price=6500.0,
            currency="INR",
            stops=0,
            booking_window_days=14,
        )

        class FakeSummary:
            records_collected = 1
            routes_attempted = 1
            errors = 0

        class FakeCollector:
            def run(self):
                return [rec], FakeSummary()

        monkeypatch.setattr(ia_mod, "IndiaAirfareCollector", FakeCollector)
        # Exercise None RAPI branch (previously crashed with ValueError format specifier!)
        monkeypatch.setattr(
            calc_mod,
            "run_index_calculation",
            lambda **kw: {"composite_index": None, "records_used": 0},
        )
        res = run_pipeline_once()
        assert res["status"] == "success"
        assert res["records_collected"] == 1
        assert res["composite_index"] is None

        # Also exercise numeric RAPI branch
        monkeypatch.setattr(
            calc_mod,
            "run_index_calculation",
            lambda **kw: {"composite_index": 103.45, "records_used": 1},
        )
        res2 = run_pipeline_once()
        assert res2["status"] == "success"
        assert res2["composite_index"] == pytest.approx(103.45)

    def test_print_run_summary_does_not_crash_on_none(self):
        _print_run_summary(
            {
                "status": "partial",
                "run_at": "2026-12-19T00:00:00",
                "records_collected": 0,
                "records_cleaned": 0,
                "db_inserted": 0,
                "composite_index": None,
                "duration_seconds": 0.1,
                "errors": 1,
            }
        )
