"""
tests/test_live_analytics.py
============================
Tests for strict live-data-only analytics:
- `index_calculation/calculator.py` live-only helpers grouped by `DATE(collected_at)`.
- Empty DB never falls back to synthetic/collector base fares.
- `GET /api/analytics/summary` live-only KPIs, route breakdown, source comparison.
- `GET /api/index/history` composite `ALL` and per-route collection-date trends.
- Insufficient history (single collection date, even with multiple departure dates)
  is honestly marked `sufficient_for_trend=False` / `has_trend_history=False`.
- `GET /api/index/booking-windows` returns actual observed live windows.
- Strict exclusion of sample/synthetic sources and invalid rows.
- Collection dates with zero route overlap against base date are skipped (not estimated).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, DailyPriceIndex, FareObservation
from index_calculation.calculator import (
    ROUTE_WEIGHTS,
    compute_booking_window_summary,
    compute_live_analytics_summary,
    compute_live_index_series,
    run_index_calculation,
)


def _make_mem_env(monkeypatch):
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
    return engine, MemSession, TestClient(main_mod.app)


@pytest.fixture
def empty_env(monkeypatch):
    engine, MemSession, client = _make_mem_env(monkeypatch)
    yield client, MemSession
    engine.dispose()


@pytest.fixture
def live_only_env(monkeypatch):
    """Mirrors Neon production shape: 0 daily_price_index rows, live rows only."""
    engine, MemSession, client = _make_mem_env(monkeypatch)
    db = MemSession()
    try:
        db.add_all(
            [
                # Collection day 1: 2026-12-19 (base = 100.0)
                FareObservation(
                    airline="IndiGo", flight_number="6E-101", source="Google Flights (SerpApi)",
                    origin="DEL", destination="BOM", departure_date=date(2027, 1, 2),
                    price=10000.0, currency="INR", collected_at=datetime(2026, 12, 19, 10, 0),
                    stops=0, booking_window_days=14, is_valid=True,
                ),
                FareObservation(
                    airline="Air India", flight_number="AI-201", source="Google Flights (SerpApi)",
                    origin="MAA", destination="DEL", departure_date=date(2027, 1, 2),
                    price=20000.0, currency="INR", collected_at=datetime(2026, 12, 19, 10, 0),
                    stops=1, booking_window_days=14, is_valid=True,
                ),
                # CJB-MAA: 1 collection date (2026-12-19), 2 different departure dates
                FareObservation(
                    airline="IndiGo", flight_number="6E-301", source="Google Flights (SerpApi)",
                    origin="CJB", destination="MAA", departure_date=date(2027, 1, 2),
                    price=5000.0, currency="INR", collected_at=datetime(2026, 12, 19, 11, 0),
                    stops=0, booking_window_days=14, is_valid=True,
                ),
                FareObservation(
                    airline="IndiGo", flight_number="6E-302", source="Google Flights (SerpApi)",
                    origin="CJB", destination="MAA", departure_date=date(2027, 1, 6),
                    price=5500.0, currency="INR", collected_at=datetime(2026, 12, 19, 11, 5),
                    stops=0, booking_window_days=18, is_valid=True,
                ),
                # Collection day 2: 2026-12-21 (DEL-BOM + MAA-DEL overlap with base)
                FareObservation(
                    airline="IndiGo", flight_number="6E-102", source="Google Flights (SerpApi)",
                    origin="DEL", destination="BOM", departure_date=date(2027, 1, 4),
                    price=8000.0, currency="INR", collected_at=datetime(2026, 12, 21, 10, 0),
                    stops=0, booking_window_days=14, is_valid=True,
                ),
                FareObservation(
                    airline="Air India", flight_number="AI-202", source="Google Flights (SerpApi)",
                    origin="MAA", destination="DEL", departure_date=date(2027, 1, 4),
                    price=16000.0, currency="INR", collected_at=datetime(2026, 12, 21, 10, 0),
                    stops=1, booking_window_days=14, is_valid=True,
                ),
                # Collection day 3: 2026-12-25 (non-overlapping route only -> omitted from composite ratio)
                FareObservation(
                    airline="Akasa Air", flight_number="QP-401", source="Google Flights (SerpApi)",
                    origin="PNQ", destination="BLR", departure_date=date(2027, 1, 1),
                    price=7000.0, currency="INR", collected_at=datetime(2026, 12, 25, 10, 0),
                    stops=0, booking_window_days=7, is_valid=True,
                ),
                # Invalid live row (must be excluded everywhere!)
                FareObservation(
                    airline="IndiGo", flight_number="6E-BAD", source="Google Flights (SerpApi)",
                    origin="DEL", destination="BOM", departure_date=date(2027, 1, 9),
                    price=999999.0, currency="INR", collected_at=datetime(2026, 12, 26, 10, 0),
                    stops=0, booking_window_days=14, is_valid=False,
                ),
                # Synthetic/sample row (must NEVER mix into live-only analytics!)
                FareObservation(
                    airline="IndiGo", flight_number="6E-SYN", source="Ixigo",
                    origin="DEL", destination="BOM", departure_date=date(2027, 1, 10),
                    price=1111.0, currency="INR", collected_at=datetime(2026, 12, 26, 10, 0),
                    stops=0, booking_window_days=14, is_valid=True,
                ),
                # Second live provider cross-source duplicate for same physical flight (keeps cheaper 7500)
                FareObservation(
                    airline="IndiGo", flight_number="6E-102", source="Amadeus Live API",
                    origin="DEL", destination="BOM", departure_date=date(2027, 1, 4),
                    price=7500.0, currency="INR", collected_at=datetime(2026, 12, 21, 12, 0),
                    stops=0, booking_window_days=14, is_valid=True,
                ),
            ]
        )
        db.commit()
    finally:
        db.close()
    yield client, MemSession
    engine.dispose()


class TestEmptyLiveAnalytics:

    def test_empty_db_never_fabricates_data_or_fallback(self, empty_env, monkeypatch):
        import index_calculation.calculator as calc_mod

        def fail_fallback():
            raise AssertionError("Synthetic _fallback_base_fares must NEVER be called in live mode!")

        monkeypatch.setattr(calc_mod, "_fallback_base_fares", fail_fallback)
        client, _ = empty_env

        summary = compute_live_analytics_summary()
        assert summary["data_mode"] == "none"
        assert summary["composite_index"] is None
        assert summary["index_trend_7d_pct"] is None
        assert summary["base_period_date"] is None
        assert summary["route_breakdown"] == []
        assert summary["source_comparison"] == []
        assert summary["total_observations"] == 0

        r_sum = client.get("/api/analytics/summary")
        assert r_sum.status_code == 200
        d = r_sum.json()
        assert d["data_mode"] == "none"
        assert d["composite_index"] is None
        assert d["route_breakdown"] == []

        assert client.get("/api/index/history", params={"route": "ALL", "days": 30}).status_code == 404
        assert client.get("/api/index/history", params={"route": "ALL", "days": 30, "source_mode": "live"}).status_code == 404
        assert client.get("/api/index/booking-windows", params={"route": "ALL", "source_mode": "live"}).status_code == 404

        res = run_index_calculation(index_date=date(2026, 12, 26), source_mode="live", verbose=False)
        assert res["composite_index"] is None
        assert res["records_used"] == 0

    def test_run_index_calculation_live_never_calls_fallback_with_no_base(self, empty_env, monkeypatch):
        import index_calculation.calculator as calc_mod

        def fail_fallback():
            raise AssertionError("Synthetic _fallback_base_fares must NEVER be called in live mode!")

        monkeypatch.setattr(calc_mod, "_fallback_base_fares", fail_fallback)
        _, MemSession = empty_env
        db = MemSession()
        try:
            db.add(
                FareObservation(
                    airline="IndiGo", flight_number="6E-900", source="Google Flights (SerpApi)",
                    origin="DEL", destination="BOM", departure_date=date(2027, 1, 9),
                    price=6000.0, currency="INR", collected_at=datetime(2026, 12, 26, 9, 0),
                    stops=0, booking_window_days=14, is_valid=True,
                )
            )
            db.commit()
        finally:
            db.close()

        res = run_index_calculation(index_date=date(2026, 12, 26), source_mode="live", verbose=False)
        assert res["composite_index"] == pytest.approx(100.0)


class TestLiveOnlyCompositeAndSummary:

    def test_composite_matched_route_laspeyres_and_dedup_and_skips_unmatched(self, live_only_env):
        series = compute_live_index_series(days=365)
        assert series["data_mode"] == "live_history"
        assert series["base_period_date"] == date(2026, 12, 19)
        assert series["sufficient_for_trend"] is True
        # 2026-12-25 only has PNQ-BLR (no overlap with base 2026-12-19) -> skipped
        dates = [p["date"] for p in series["data_points"]]
        assert dates == [date(2026, 12, 19), date(2026, 12, 21)]
        assert "1 collection date(s) had no route overlap" in series["period_series_note"]
        assert series["data_points"][0]["index_value"] == pytest.approx(100.0)

        # On 2026-12-21: 6E-102 deduped keeping 7500 (Amadeus), AI-202 = 16000
        w_db = ROUTE_WEIGHTS[("DEL", "BOM")]
        w_md = ROUTE_WEIGHTS[("MAA", "DEL")]
        expected = ((7500.0 * w_db + 16000.0 * w_md) / (10000.0 * w_db + 20000.0 * w_md)) * 100.0
        assert series["data_points"][1]["index_value"] == pytest.approx(expected, abs=1e-3)
        assert series["trend_7d_pct"] == pytest.approx(expected - 100.0, abs=1e-3)

    def test_summary_endpoint_live_only_and_excludes_sample_and_invalid(self, live_only_env):
        client, _ = live_only_env
        r = client.get("/api/analytics/summary")
        assert r.status_code == 200
        d = r.json()
        assert d["data_mode"] == "live_history"
        assert d["base_period_date"] == "2026-12-19"
        # 8 valid live rows, deduped to 7 (6E-102 deduped across SerpApi + Amadeus); Ixigo & is_valid=False excluded
        assert d["total_observations"] == 7
        assert d["total_routes"] == 4
        assert d["total_airlines"] == 3
        assert d["collection_dates_count"] == 3
        assert d["routes_with_trend_history"] == 2  # DEL-BOM & MAA-DEL only

        sources = {s["source"] for s in d["source_comparison"]}
        assert "Ixigo" not in sources
        assert "Google Flights (SerpApi)" in sources
        assert "Amadeus Live API" in sources

        rb = {x["route"]: x for x in d["route_breakdown"]}
        assert rb["DEL-BOM"]["has_trend_history"] is True
        assert rb["DEL-BOM"]["collection_dates_count"] == 2
        assert rb["DEL-BOM"]["pct_change"] == pytest.approx(-25.0)  # 7500 vs 10000

        # CJB-MAA has 2 departure dates, 1 collection date -> MUST flag insufficient history
        assert rb["CJB-MAA"]["has_trend_history"] is False
        assert rb["CJB-MAA"]["collection_dates_count"] == 1
        assert rb["CJB-MAA"]["pct_change"] == 0.0
        assert rb["CJB-MAA"]["index_value"] == 100.0

        # Invalid 999,999 fare and synthetic 1,111 fare must not distort extremes
        assert d["cheapest_route"]["route"] == "CJB-MAA"
        assert d["most_expensive_route"]["route"] == "MAA-DEL"

    def test_index_history_all_and_routes_default_to_collection_date(self, live_only_env):
        client, _ = live_only_env

        r_all = client.get("/api/index/history", params={"route": "ALL", "days": 30})
        assert r_all.status_code == 200
        d_all = r_all.json()
        assert d_all["data_mode"] == "live_history"
        assert d_all["data_source"] == "fare_observations_live"
        assert d_all["sufficient_for_trend"] is True
        assert [p["date"] for p in d_all["data_points"]] == ["2026-12-19", "2026-12-21"]

        # MAA-DEL has 2 collection dates
        r_md = client.get("/api/index/history", params={"route": "MAA-DEL", "days": 30, "source_mode": "live"})
        assert r_md.status_code == 200
        d_md = r_md.json()
        assert d_md["data_mode"] == "live_history"
        assert d_md["sufficient_for_trend"] is True
        assert [p["date"] for p in d_md["data_points"]] == ["2026-12-19", "2026-12-21"]
        assert d_md["trend_7d_pct"] == pytest.approx(-20.0)

        # CJB-MAA has 2 departure dates on 1 collection date -> insufficient_for_trend by collection_date!
        r_cm = client.get("/api/index/history", params={"route": "CJB-MAA", "days": 30, "source_mode": "live"})
        assert r_cm.status_code == 200
        d_cm = r_cm.json()
        assert d_cm["sufficient_for_trend"] is False
        assert d_cm["trend_7d_pct"] is None
        assert len(d_cm["data_points"]) == 1
        assert "collection date" in d_cm["period_series_note"].lower()

        # Sample rows must not bleed into live mode on DEL-BOM
        r_db_live = client.get("/api/index/history", params={"route": "DEL-BOM", "days": 30, "source_mode": "live"})
        assert r_db_live.status_code == 200
        assert [p["date"] for p in r_db_live.json()["data_points"]] == ["2026-12-19", "2026-12-21"]

    def test_booking_windows_live_includes_non_preset_windows(self, live_only_env):
        client, _ = live_only_env
        r = client.get("/api/index/booking-windows", params={"route": "ALL", "source_mode": "live"})
        assert r.status_code == 200
        d = r.json()
        assert d["data_mode"] == "live"
        windows = [w["booking_window_days"] for w in d["windows"]]
        # Window 18 is not in the synthetic [1,3,7,14,30,60,90] list, so live mode must include it
        assert windows == [7, 14, 18]
        w14 = next(w for w in d["windows"] if w["booking_window_days"] == 14)
        assert w14["index_vs_14d"] == pytest.approx(100.0)
        # Direct helper test: synthetic 1111 row excluded
        assert w14["min_fare"] >= 5000.0

        pts_direct = compute_booking_window_summary(source_mode="live")
        assert [p["booking_window_days"] for p in pts_direct] == [7, 14, 18]

    def test_sample_daily_price_index_still_overridden_by_explicit_live_mode(self, live_only_env):
        client, MemSession = live_only_env
        db = MemSession()
        try:
            db.add(
                DailyPriceIndex(
                    origin="ALL", destination="ALL", index_date=date(2026, 12, 20),
                    booking_window_days=14, median_fare=999.0, mean_fare=999.0,
                    min_fare=999.0, max_fare=999.0, num_observations=1,
                )
            )
            db.commit()
        finally:
            db.close()

        r_sum = client.get("/api/analytics/summary", params={"source_mode": "live"})
        assert r_sum.status_code == 200
        assert r_sum.json()["data_mode"] == "live_history"
        assert r_sum.json()["composite_index"] != 999.0

        r_hist = client.get("/api/index/history", params={"route": "ALL", "days": 30, "source_mode": "live"})
        assert r_hist.status_code == 200
        assert r_hist.json()["data_mode"] == "live_history"
        assert r_hist.json()["current_index"] != 999.0
