"""
tests/test_api.py
=================
FastAPI integration tests for Module 5: backend/main.py.
Uses FastAPI TestClient with an isolated in-memory SQLite database injected
via monkeypatching so no real airfare_index.db is touched.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, DailyPriceIndex, FareObservation
from index_calculation.calculator import ALL_DEST, ALL_ORIGIN


# ── Isolated test DB setup ────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def test_engine():
    # Use a named in-memory SQLite DB shared across all connections
    engine = create_engine(
        "sqlite:///file:testdb?mode=memory&cache=shared&uri=true",
        echo=False,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(scope="module")
def seeded_client(test_engine):
    """
    Creates a TestClient with the FastAPI app patched to use an in-memory DB
    seeded with just enough data for every endpoint test to pass.
    """
    from sqlalchemy.orm import sessionmaker as SM
    import database.db as db_mod
    import index_calculation.calculator as calc_mod
    import backend.main as main_mod

    MemSession = SM(bind=test_engine, autocommit=False, autoflush=False)

    # Patch the module-level singletons before the app is used
    db_mod.engine = test_engine
    db_mod.SessionLocal = MemSession
    calc_mod.SessionLocal = MemSession

    # Also patch the _db() helper inside main.py so endpoints use our engine
    main_mod.SessionLocal = MemSession

    # Create all tables on the in-memory engine
    Base.metadata.create_all(bind=test_engine)

    # Seed fare_observations
    today = date.today()
    s = MemSession()
    s.begin()

    dep_14 = today + timedelta(days=14)

    routes = [
        ("DEL", "BOM"), ("DEL", "BLR"), ("BOM", "BLR"),
        ("MAA", "DEL"), ("BLR", "HYD"), ("CJB", "MAA"),
    ]
    airlines = [
        ("IndiGo",    "6E",  3500.0),
        ("Air India", "AI",  4200.0),
        ("SpiceJet",  "SG",  3100.0),
    ]
    sources = ["MakeMyTrip", "Cleartrip", "Ixigo"]

    obs_id = 1
    for origin, dest in routes:
        for airline_name, prefix, base_p in airlines:
            for source in sources:
                s.add(FareObservation(
                    id=obs_id,
                    airline=airline_name,
                    flight_number=f"{prefix}-{obs_id % 900 + 100}",
                    source=source,
                    origin=origin,
                    destination=dest,
                    departure_date=dep_14,
                    price=base_p + obs_id * 3.7,
                    currency="INR",
                    collected_at=datetime.utcnow(),
                    stops=0,
                    booking_window_days=14,
                    is_valid=True,
                ))
                obs_id += 1

    # Seed daily_price_index — 30 days of composite + per-route rows
    idx_id = 1
    for d_offset in range(30, -1, -1):
        idx_date = today - timedelta(days=d_offset)
        rapi_val = 100.0 + (d_offset % 10) * 0.5

        # Composite ALL row
        s.add(DailyPriceIndex(
            id=idx_id,
            origin=ALL_ORIGIN,
            destination=ALL_DEST,
            index_date=idx_date,
            booking_window_days=14,
            median_fare=rapi_val,
            mean_fare=3600.0,
            min_fare=rapi_val,
            max_fare=rapi_val,
            num_observations=6,
            computed_at=datetime.utcnow(),
        ))
        idx_id += 1

        # Per-route rows
        for origin, dest in routes:
            s.add(DailyPriceIndex(
                id=idx_id,
                origin=origin,
                destination=dest,
                index_date=idx_date,
                booking_window_days=14,
                median_fare=3500.0 + d_offset * 5,
                mean_fare=3600.0 + d_offset * 5,
                min_fare=3000.0,
                max_fare=5000.0,
                num_observations=9,
                computed_at=datetime.utcnow(),
            ))
            idx_id += 1

    s.commit()
    s.close()

    from backend.main import app
    client = TestClient(app, raise_server_exceptions=True)
    yield client


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/health
# ═══════════════════════════════════════════════════════════════════════════════

class TestHealthEndpoint:

    def test_returns_200(self, seeded_client):
        resp = seeded_client.get("/api/health")
        assert resp.status_code == 200

    def test_status_is_ok(self, seeded_client):
        data = seeded_client.get("/api/health").json()
        assert data["status"] == "ok"

    def test_has_record_counts(self, seeded_client):
        data = seeded_client.get("/api/health").json()
        assert "record_counts" in data
        assert data["record_counts"]["fare_observations"] > 0
        assert data["record_counts"]["daily_index_rows"] > 0

    def test_db_reachable_true(self, seeded_client):
        data = seeded_client.get("/api/health").json()
        assert data["db_reachable"] is True

    def test_has_version(self, seeded_client):
        data = seeded_client.get("/api/health").json()
        assert "version" in data

    def test_has_timestamp(self, seeded_client):
        data = seeded_client.get("/api/health").json()
        assert "timestamp" in data


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/flights/search
# ═══════════════════════════════════════════════════════════════════════════════

class TestFlightSearchEndpoint:

    def _dep_date(self):
        return (date.today() + timedelta(days=14)).isoformat()

    def test_returns_200_for_seeded_route(self, seeded_client):
        resp = seeded_client.get(
            "/api/flights/search",
            params={"origin": "DEL", "destination": "BOM",
                    "departure_date": self._dep_date()},
        )
        assert resp.status_code == 200

    def test_offers_sorted_by_price_ascending(self, seeded_client):
        data = seeded_client.get(
            "/api/flights/search",
            params={"origin": "DEL", "destination": "BOM",
                    "departure_date": self._dep_date()},
        ).json()
        prices = [o["price"] for o in data["offers"]]
        assert prices == sorted(prices)

    def test_cheapest_offer_flagged(self, seeded_client):
        data = seeded_client.get(
            "/api/flights/search",
            params={"origin": "DEL", "destination": "BOM",
                    "departure_date": self._dep_date()},
        ).json()
        cheapest_offers = [o for o in data["offers"] if o["is_cheapest"]]
        assert len(cheapest_offers) >= 1
        assert cheapest_offers[0]["price"] == data["cheapest_fare"]

    def test_has_price_spread(self, seeded_client):
        data = seeded_client.get(
            "/api/flights/search",
            params={"origin": "DEL", "destination": "BOM",
                    "departure_date": self._dep_date()},
        ).json()
        assert "price_spread_pct" in data
        assert data["price_spread_pct"] >= 0.0

    def test_404_for_unknown_route(self, seeded_client):
        resp = seeded_client.get(
            "/api/flights/search",
            params={"origin": "ZZZ", "destination": "YYY",
                    "departure_date": self._dep_date()},
        )
        assert resp.status_code == 404

    def test_400_same_origin_destination(self, seeded_client):
        resp = seeded_client.get(
            "/api/flights/search",
            params={"origin": "DEL", "destination": "DEL",
                    "departure_date": self._dep_date()},
        )
        assert resp.status_code == 400

    def test_response_includes_all_expected_fields(self, seeded_client):
        data = seeded_client.get(
            "/api/flights/search",
            params={"origin": "DEL", "destination": "BOM",
                    "departure_date": self._dep_date()},
        ).json()
        for field in [
            "origin", "destination", "departure_date", "total_offers",
            "cheapest_fare", "most_expensive_fare", "price_spread_pct", "offers",
        ]:
            assert field in data, f"Missing field: {field}"

    def test_all_offers_have_inr_currency(self, seeded_client):
        data = seeded_client.get(
            "/api/flights/search",
            params={"origin": "DEL", "destination": "BOM",
                    "departure_date": self._dep_date()},
        ).json()
        for offer in data["offers"]:
            assert offer["currency"] == "INR"

    def test_lowercase_iata_codes_normalised(self, seeded_client):
        resp = seeded_client.get(
            "/api/flights/search",
            params={"origin": "del", "destination": "bom",
                    "departure_date": self._dep_date()},
        )
        assert resp.status_code == 200


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/index/history
# ═══════════════════════════════════════════════════════════════════════════════

class TestIndexHistoryEndpoint:

    def test_composite_all_returns_200(self, seeded_client):
        resp = seeded_client.get("/api/index/history", params={"route": "ALL", "days": 30})
        assert resp.status_code == 200

    def test_composite_has_data_points(self, seeded_client):
        data = seeded_client.get(
            "/api/index/history", params={"route": "ALL", "days": 30}
        ).json()
        assert len(data["data_points"]) > 0

    def test_data_points_have_expected_fields(self, seeded_client):
        data = seeded_client.get(
            "/api/index/history", params={"route": "ALL", "days": 7}
        ).json()
        for pt in data["data_points"]:
            for field in ["date", "index_value", "avg_fare", "pct_change_from_base"]:
                assert field in pt, f"Missing field: {field}"

    def test_route_specific_returns_200(self, seeded_client):
        resp = seeded_client.get(
            "/api/index/history", params={"route": "DEL-BOM", "days": 7}
        )
        assert resp.status_code == 200

    def test_has_current_index(self, seeded_client):
        data = seeded_client.get(
            "/api/index/history", params={"route": "ALL", "days": 30}
        ).json()
        assert data["current_index"] is not None

    def test_has_trend_7d(self, seeded_client):
        data = seeded_client.get(
            "/api/index/history", params={"route": "ALL", "days": 30}
        ).json()
        assert "trend_7d_pct" in data

    def test_base_value_is_100(self, seeded_client):
        data = seeded_client.get(
            "/api/index/history", params={"route": "ALL", "days": 7}
        ).json()
        assert data["base_value"] == 100.0

    def test_404_for_unseeded_route(self, seeded_client):
        resp = seeded_client.get(
            "/api/index/history", params={"route": "CCU-JAI", "days": 7}
        )
        assert resp.status_code == 404

    def test_400_for_malformed_route(self, seeded_client):
        resp = seeded_client.get(
            "/api/index/history", params={"route": "DELBOM", "days": 7}
        )
        assert resp.status_code == 400

    def test_data_points_dates_ascending(self, seeded_client):
        data = seeded_client.get(
            "/api/index/history", params={"route": "ALL", "days": 30}
        ).json()
        dates = [pt["date"] for pt in data["data_points"]]
        assert dates == sorted(dates)


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/analytics/summary
# ═══════════════════════════════════════════════════════════════════════════════

class TestAnalyticsSummaryEndpoint:

    def test_returns_200(self, seeded_client):
        resp = seeded_client.get("/api/analytics/summary")
        assert resp.status_code == 200

    def test_has_composite_index(self, seeded_client):
        data = seeded_client.get("/api/analytics/summary").json()
        assert data["composite_index"] is not None
        assert isinstance(data["composite_index"], float)

    def test_has_route_breakdown(self, seeded_client):
        data = seeded_client.get("/api/analytics/summary").json()
        assert "route_breakdown" in data
        assert len(data["route_breakdown"]) > 0

    def test_route_breakdown_has_fields(self, seeded_client):
        data = seeded_client.get("/api/analytics/summary").json()
        for item in data["route_breakdown"]:
            for field in ["route", "avg_fare", "index_value", "pct_change"]:
                assert field in item

    def test_cheapest_route_present(self, seeded_client):
        data = seeded_client.get("/api/analytics/summary").json()
        assert data["cheapest_route"] is not None

    def test_most_expensive_route_present(self, seeded_client):
        data = seeded_client.get("/api/analytics/summary").json()
        assert data["most_expensive_route"] is not None

    def test_cheapest_avg_fare_lte_most_expensive(self, seeded_client):
        data = seeded_client.get("/api/analytics/summary").json()
        assert (
            data["cheapest_route"]["avg_fare"]
            <= data["most_expensive_route"]["avg_fare"]
        )

    def test_has_computed_at_timestamp(self, seeded_client):
        data = seeded_client.get("/api/analytics/summary").json()
        assert "computed_at" in data

    def test_source_comparison_list(self, seeded_client):
        data = seeded_client.get("/api/analytics/summary").json()
        assert "source_comparison" in data
        # May be empty if no matching window=14 future observations, that's ok
        assert isinstance(data["source_comparison"], list)


# ═══════════════════════════════════════════════════════════════════════════════
# POST /api/pipeline/run
# ═══════════════════════════════════════════════════════════════════════════════

class TestPipelineRunEndpoint:

    def test_returns_200(self, seeded_client):
        resp = seeded_client.post("/api/pipeline/run")
        assert resp.status_code == 200

    def test_status_is_success(self, seeded_client):
        data = seeded_client.post("/api/pipeline/run").json()
        assert data["status"] == "success"

    def test_records_collected_positive(self, seeded_client):
        data = seeded_client.post("/api/pipeline/run").json()
        assert data["records_collected"] > 0

    def test_records_cleaned_lte_collected(self, seeded_client):
        data = seeded_client.post("/api/pipeline/run").json()
        assert data["records_cleaned"] <= data["records_collected"]

    def test_has_duration(self, seeded_client):
        data = seeded_client.post("/api/pipeline/run").json()
        assert data["duration_seconds"] > 0

    def test_response_has_all_fields(self, seeded_client):
        data = seeded_client.post("/api/pipeline/run").json()
        for field in [
            "status", "collection_date", "records_collected", "records_cleaned",
            "duplicates_removed", "db_observations_inserted", "composite_index",
            "index_rows_saved", "duration_seconds", "errors",
        ]:
            assert field in data, f"Missing field: {field}"

    def test_composite_index_returned(self, seeded_client):
        data = seeded_client.post("/api/pipeline/run").json()
        # May be None if dedup removes everything — just must exist
        assert "composite_index" in data


# ── Root endpoint ─────────────────────────────────────────────────────────────

class TestRootEndpoint:

    def test_root_returns_200(self, seeded_client):
        resp = seeded_client.get("/")
        assert resp.status_code == 200

    def test_root_has_docs_link(self, seeded_client):
        data = seeded_client.get("/").json()
        assert "docs" in data
