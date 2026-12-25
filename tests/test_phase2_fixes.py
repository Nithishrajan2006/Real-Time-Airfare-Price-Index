"""
tests/test_phase2_fixes.py
==========================
Automated tests for all Phase 2 fixes:
1. Textbook Laspeyres formula: RAPI_t = (Σ p_it * q_i0) / (Σ p_i0 * q_i0) * 100.
2. Missing-route handling in both composite index and composite_mean.
3. Cross-source deduplication in `compute_booking_window_summary()` and live/sample separation.
4. `save_daily_index()` writes true `median_price` into `median_fare` (not `min_price`).
5. SQLite WAL mode pragma enabled on file-backed SQLite engines.
6. Base-100 route sub-indices and true `pct_change` / `spread_pct` / `base_period_date` in APIs.
7. CORS uses `settings.ALLOWED_ORIGINS` (not wildcard `*`).
8. Exception scrubbing prevents leaking secrets.
9. Quota-capped live scheduler stops immediately on HTTP 429 and never falls back to synthetic data.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from database.db import _make_engine, save_daily_index
from database.models import Base, DailyPriceIndex, FareObservation
from index_calculation.calculator import (
    ROUTE_WEIGHTS,
    compute_booking_window_summary,
    compute_laspeyres_index,
    get_base_period_info,
    save_index_results,
)
from scraper.collectors.aggregator_adapter import ProviderAPIError
from scraper.scheduler.job import _parse_routes_arg, run_live_collection_once


class TestLaspeyresFormulaAndMissingRoutes:

    def test_exact_laspeyres_expenditure_formula(self):
        # Unequal base fares prove classic Laspeyres differs from unweighted volume-share relatives
        base = {
            ("DEL", "BOM"): 6000.0,
            ("DEL", "BLR"): 9000.0,
            ("BOM", "BLR"): 5000.0,
            ("MAA", "DEL"): 12000.0,
            ("BLR", "HYD"): 4000.0,
            ("CJB", "MAA"): 3000.0,
        }
        current = dict(base)
        current[("MAA", "DEL")] = 15000.0  # +25% on expensive route
        current[("CJB", "MAA")] = 2250.0   # -25% on cheap route

        expected_num = sum(current[r] * w for r, w in ROUTE_WEIGHTS.items())
        expected_den = sum(base[r] * w for r, w in ROUTE_WEIGHTS.items())
        expected_rapi = round((expected_num / expected_den) * 100.0, 4)

        composite, route_idx = compute_laspeyres_index(current, base)
        assert composite == pytest.approx(expected_rapi, abs=1e-4)
        assert route_idx[("MAA", "DEL")] == pytest.approx(125.0, abs=1e-4)
        assert route_idx[("CJB", "MAA")] == pytest.approx(75.0, abs=1e-4)

    def test_missing_route_excluded_from_both_numerator_and_denominator(self):
        base = {r: 5000.0 + i * 1000.0 for i, r in enumerate(ROUTE_WEIGHTS)}
        # Omit the last route from current fares; remaining routes up 20%
        routes = list(ROUTE_WEIGHTS.keys())
        current = {r: base[r] * 1.2 for r in routes[:-1]}

        composite, route_idx = compute_laspeyres_index(current, base)
        assert composite == pytest.approx(120.0, abs=1e-4)
        assert routes[-1] not in route_idx

    def test_save_index_results_renormalises_composite_mean(self, monkeypatch):
        import database.db as db_mod

        db_name = uuid.uuid4().hex
        engine = create_engine(
            f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=engine)
        MemSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)
        monkeypatch.setattr(db_mod, "SessionLocal", MemSession)

        # Only half the basket present, all at ₹8,000 → renormalised mean MUST be ₹8,000 (not ₹4,000!)
        subset_routes = list(ROUTE_WEIGHTS.keys())[:3]
        current_fares = {r: 8000.0 for r in subset_routes}
        df = pd.DataFrame(
            [
                {"origin": o, "destination": d, "price": 8000.0}
                for (o, d) in subset_routes
            ]
        )
        save_index_results(
            index_date=date(2026, 12, 1),
            current_fares=current_fares,
            deduped_df=df,
            route_indices={r: 100.0 for r in subset_routes},
            composite_index=100.0,
        )
        db = MemSession()
        try:
            comp = db.query(DailyPriceIndex).filter_by(origin="ALL", destination="ALL").one()
            assert comp.mean_fare == pytest.approx(8000.0, abs=0.01)
        finally:
            db.close()
            engine.dispose()


class TestDBMedianAndWALAndBookingWindowDedup:

    def test_save_daily_index_stores_median_not_min(self):
        engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            df = pd.DataFrame(
                [
                    {
                        "origin": "DEL",
                        "destination": "BOM",
                        "booking_window_days": 14,
                        "min_price": 4500.0,
                        "median_price": 6200.0,
                        "avg_price": 6500.0,
                        "max_price": 9000.0,
                        "num_observations": 5,
                    }
                ]
            )
            res = save_daily_index(df, index_date=date(2026, 12, 1), session=db)
            assert res["inserted"] == 1
            row = db.query(DailyPriceIndex).one()
            assert row.median_fare == pytest.approx(6200.0)
            assert row.min_fare == pytest.approx(4500.0)
        finally:
            db.close()
            engine.dispose()

    def test_sqlite_file_engine_enables_wal(self, tmp_path):
        db_file = tmp_path / "wal_test.db"
        eng = _make_engine(f"sqlite:///{db_file}")
        try:
            with eng.connect() as conn:
                mode = conn.execute(text("PRAGMA journal_mode")).scalar()
                assert str(mode).lower() == "wal"
        finally:
            eng.dispose()

    def test_booking_window_summary_deduplicates_and_separates_live(self, monkeypatch):
        import database.db as db_mod

        db_name = uuid.uuid4().hex
        engine = create_engine(
            f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=engine)
        MemSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)
        monkeypatch.setattr(db_mod, "SessionLocal", MemSession)

        dep = date.today() + timedelta(days=14)
        db = MemSession()
        try:
            db.add_all(
                [
                    # Same physical flight 6E-100 listed on 2 OTAs (5000 & 9000) → dedup keeps 5000!
                    FareObservation(airline="IndiGo", flight_number="6E-100", source="Ixigo", origin="DEL", destination="BOM", departure_date=dep, price=5000.0, currency="INR", collected_at=datetime(2026, 12, 1), stops=0, booking_window_days=14),
                    FareObservation(airline="IndiGo", flight_number="6E-100", source="MakeMyTrip", origin="DEL", destination="BOM", departure_date=dep, price=9000.0, currency="INR", collected_at=datetime(2026, 12, 1), stops=0, booking_window_days=14),
                    # Different flight
                    FareObservation(airline="Air India", flight_number="AI-200", source="Cleartrip", origin="DEL", destination="BOM", departure_date=dep, price=7000.0, currency="INR", collected_at=datetime(2026, 12, 1), stops=0, booking_window_days=14),
                    # Live row must NOT mix into sample booking-window summary
                    FareObservation(airline="IndiGo", flight_number="6E-999", source="Google Flights (SerpApi)", origin="DEL", destination="BOM", departure_date=dep, price=25000.0, currency="INR", collected_at=datetime(2026, 12, 1), stops=0, booking_window_days=14),
                ]
            )
            db.commit()
        finally:
            db.close()

        pts = compute_booking_window_summary(origin="DEL", destination="BOM", source_mode="sample")
        assert len(pts) == 1
        assert pts[0]["num_observations"] == 2
        assert pts[0]["avg_fare"] == pytest.approx(6000.0)
        engine.dispose()


class TestAPIIndicesCORSAndSecrets:

    @pytest.fixture
    def api_env(self, monkeypatch):
        import backend.main as main_mod
        import database.db as db_mod

        db_name = uuid.uuid4().hex
        engine = create_engine(
            f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=engine)
        MemSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)
        monkeypatch.setattr(db_mod, "SessionLocal", MemSession)
        monkeypatch.setattr(main_mod, "SessionLocal", MemSession)

        base_d = date.today() - timedelta(days=20)
        curr_d = date.today() - timedelta(days=1)
        db = MemSession()
        try:
            db.add_all(
                [
                    DailyPriceIndex(origin="DEL", destination="BOM", index_date=base_d, booking_window_days=14, median_fare=5000.0, mean_fare=5000.0, min_fare=4500.0, max_fare=5500.0, num_observations=10),
                    DailyPriceIndex(origin="DEL", destination="BOM", index_date=curr_d, booking_window_days=14, median_fare=6000.0, mean_fare=6000.0, min_fare=5400.0, max_fare=6600.0, num_observations=10),
                    DailyPriceIndex(origin="ALL", destination="ALL", index_date=base_d, booking_window_days=14, median_fare=100.0, mean_fare=5000.0, min_fare=100.0, max_fare=100.0, num_observations=1),
                    DailyPriceIndex(origin="ALL", destination="ALL", index_date=curr_d, booking_window_days=14, median_fare=120.0, mean_fare=6000.0, min_fare=120.0, max_fare=120.0, num_observations=1),
                ]
            )
            db.commit()
        finally:
            db.close()

        yield TestClient(main_mod.app), base_d, curr_d
        engine.dispose()

    def test_route_index_history_returns_base_100_not_rupees(self, api_env):
        client, base_d, _curr_d = api_env
        # Query only last 7 days so base_d is OUTSIDE the requested window
        r = client.get("/api/index/history", params={"route": "DEL-BOM", "days": 7})
        assert r.status_code == 200
        d = r.json()
        assert d["base_period_date"] == base_d.isoformat()
        assert d["data_points"][0]["avg_fare"] == pytest.approx(6000.0)
        assert d["data_points"][0]["index_value"] == pytest.approx(120.0)
        assert d["data_points"][0]["pct_change_from_base"] == pytest.approx(20.0)

    def test_analytics_summary_returns_base_100_and_true_pct_change_and_spread(self, api_env):
        client, base_d, _curr_d = api_env
        r = client.get("/api/analytics/summary")
        assert r.status_code == 200
        d = r.json()
        assert d["base_period_date"] == base_d.isoformat()
        rb = {x["route"]: x for x in d["route_breakdown"]}
        assert rb["DEL-BOM"]["avg_fare"] == pytest.approx(6000.0)
        assert rb["DEL-BOM"]["index_value"] == pytest.approx(120.0)
        assert rb["DEL-BOM"]["pct_change"] == pytest.approx(20.0)
        # (6600 - 5400) / 6000 * 100 = 20.0%
        assert rb["DEL-BOM"]["spread_pct"] == pytest.approx(20.0)

    def test_cors_does_not_allow_wildcard_origin(self):
        import backend.main as main_mod
        cors_mw = [m for m in main_mod.app.user_middleware if "CORS" in str(m.cls)]
        assert cors_mw
        assert "*" not in cors_mw[0].kwargs.get("allow_origins", [])

    def test_secret_scrubber_redacts_configured_key(self, monkeypatch):
        import backend.main as main_mod
        from backend.config import settings

        monkeypatch.setattr(settings, "SERPAPI_KEY", "SECRET_SERP_TOKEN_XYZ")
        scrubbed = main_mod._scrub_any_secret("upstream leaked SECRET_SERP_TOKEN_XYZ here")
        assert "SECRET_SERP_TOKEN_XYZ" not in scrubbed
        assert "[REDACTED]" in scrubbed


class TestQuotaCappedLiveScheduler:

    def test_parse_routes_arg(self):
        assert _parse_routes_arg("del-bom, maa-del") == [("DEL", "BOM"), ("MAA", "DEL")]
        with pytest.raises(ValueError):
            _parse_routes_arg("DEL-DEL")

    def test_live_scheduler_stops_immediately_on_429_and_respects_cap(self, monkeypatch):
        import scraper.collectors.provider_registry as reg_mod
        import database.db as db_mod

        db_name = uuid.uuid4().hex
        engine = create_engine(
            f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=engine)
        monkeypatch.setattr(db_mod, "engine", engine)
        monkeypatch.setattr(db_mod, "SessionLocal", sessionmaker(bind=engine))

        calls = []

        class _FakeProvider:
            provider_id = "serpapi"
            label = "Google Flights (SerpApi Live)"
            def is_configured(self):
                return True

        def fake_fetch(origin, destination, departure_date, **kw):
            calls.append((origin, destination))
            raise ProviderAPIError("Rate limit exceeded", status_code=429)

        monkeypatch.setattr(reg_mod, "get_active_live_provider", lambda: _FakeProvider())
        monkeypatch.setattr(reg_mod, "fetch_live_flights", fake_fetch)

        res = run_live_collection_once(
            routes=[("DEL", "BOM"), ("MAA", "DEL"), ("BOM", "BLR")],
            max_live_calls=2,
        )
        assert res["status"] == "error"
        assert res["calls_made"] == 1
        assert len(calls) == 1
        engine.dispose()
