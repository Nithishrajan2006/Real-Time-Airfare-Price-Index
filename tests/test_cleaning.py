"""
tests/test_cleaning.py
======================
Unit tests for Module 2: data_processing/cleaning.py.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import List

import pandas as pd
import pytest

from data_processing.cleaning import clean_records, get_route_summary, CleaningResult
from scraper.models import AirfareRecord


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_record(**overrides) -> AirfareRecord:
    """Build a valid AirfareRecord with sensible defaults."""
    defaults = {
        "airline": "IndiGo",
        "flight_number": "6E-204",
        "source": "MakeMyTrip",
        "origin": "DEL",
        "destination": "BOM",
        "departure_date": date.today() + timedelta(days=14),
        "price": 3500.0,
        "currency": "INR",
        "collected_at": datetime.utcnow(),
        "stops": 0,
        "booking_window_days": 14,
    }
    defaults.update(overrides)
    return AirfareRecord(**defaults)


def _make_records(n: int, base_price: float = 3000.0) -> List[AirfareRecord]:
    """Create n distinct valid records with unique flight numbers."""
    records = []
    for i in range(n):
        records.append(
            _make_record(
                flight_number=f"6E-{200 + i}",
                price=base_price + i * 50,
                departure_date=date.today() + timedelta(days=14 + i),
            )
        )
    return records


# ── clean_records() tests ─────────────────────────────────────────────────────

class TestCleanRecords:

    def test_returns_cleaning_result(self):
        records = _make_records(5)
        result = clean_records(records)
        assert isinstance(result, CleaningResult)

    def test_empty_input_returns_empty_dataframes(self):
        result = clean_records([])
        assert result.cleaned_df.empty
        assert result.route_view_df.empty
        assert result.raw_count == 0

    def test_all_valid_records_pass_through(self):
        records = _make_records(10)
        result = clean_records(records)
        assert result.clean_count == 10
        assert result.removed_invalid_price == 0
        assert result.removed_exact_duplicates == 0
        assert result.removed_wrong_currency == 0

    def test_raw_count_matches_input(self):
        records = _make_records(7)
        result = clean_records(records)
        assert result.raw_count == 7

    def test_duplicate_flight_removed(self):
        """Two records with identical flight_number + departure_date + source
        should produce only one clean record."""
        common_date = date.today() + timedelta(days=14)
        r1 = _make_record(flight_number="6E-204", departure_date=common_date)
        r2 = _make_record(flight_number="6E-204", departure_date=common_date)
        result = clean_records([r1, r2])
        assert result.removed_exact_duplicates == 1
        assert result.clean_count == 1

    def test_no_false_duplicate_removal(self):
        """Different flight numbers on the same day must NOT be treated as dupes."""
        common_date = date.today() + timedelta(days=14)
        r1 = _make_record(flight_number="6E-204", departure_date=common_date)
        r2 = _make_record(flight_number="6E-205", departure_date=common_date)
        result = clean_records([r1, r2])
        assert result.removed_exact_duplicates == 0
        assert result.clean_count == 2

    def test_different_sources_same_flight_are_different_rows(self):
        """The same flight observed on two aggregators must be kept separately
        at the observation level (dedup happens in route view)."""
        r1 = _make_record(flight_number="6E-204", source="MakeMyTrip")
        r2 = _make_record(flight_number="6E-204", source="Cleartrip")
        result = clean_records([r1, r2])
        # Both should survive the exact-dup removal (different source)
        assert result.clean_count == 2

    def test_iata_codes_standardised(self):
        """Test that the pipeline can handle already-valid IATA codes without
        corrupting them."""
        records = _make_records(3)
        result = clean_records(records)
        for _, row in result.cleaned_df.iterrows():
            assert row["origin"] == row["origin"].upper()
            assert row["destination"] == row["destination"].upper()

    def test_cleaned_df_has_expected_columns(self):
        records = _make_records(3)
        result = clean_records(records)
        expected_cols = {
            "airline", "flight_number", "source", "origin", "destination",
            "departure_date", "price", "currency",
        }
        assert expected_cols.issubset(set(result.cleaned_df.columns))

    def test_route_view_has_expected_columns(self):
        records = _make_records(5)
        result = clean_records(records)
        expected_cols = {
            "origin", "destination", "departure_date",
            "min_price", "max_price", "avg_price", "num_observations",
        }
        assert expected_cols.issubset(set(result.route_view_df.columns))

    def test_route_view_min_le_avg_le_max(self):
        records = _make_records(10)
        result = clean_records(records)
        df = result.route_view_df
        assert (df["min_price"] <= df["avg_price"]).all()
        assert (df["avg_price"] <= df["max_price"]).all()

    def test_route_view_aggregates_multiple_sources(self):
        """Two sources for same route/date/window should collapse to one route-view row."""
        common_date = date.today() + timedelta(days=7)
        r1 = _make_record(
            flight_number="6E-204", source="MakeMyTrip",
            origin="DEL", destination="BOM",
            departure_date=common_date, price=3000.0, booking_window_days=7,
        )
        r2 = _make_record(
            flight_number="6E-204", source="Cleartrip",
            origin="DEL", destination="BOM",
            departure_date=common_date, price=3100.0, booking_window_days=7,
        )
        result = clean_records([r1, r2])
        route_rows = result.route_view_df[
            (result.route_view_df["origin"] == "DEL")
            & (result.route_view_df["destination"] == "BOM")
        ]
        assert len(route_rows) == 1
        assert route_rows.iloc[0]["num_observations"] == 1
        assert route_rows.iloc[0]["min_price"] == pytest.approx(3000.0)
        assert route_rows.iloc[0]["max_price"] == pytest.approx(3000.0)
        assert route_rows.iloc[0]["avg_price"] == pytest.approx(3000.0)
        assert route_rows.iloc[0]["median_price"] == pytest.approx(3000.0)

    def test_clean_count_plus_removed_equals_raw(self):
        records = _make_records(10)
        # Inject a duplicate
        dup = _make_record(
            flight_number="6E-200",
            departure_date=date.today() + timedelta(days=14),
        )
        records.append(dup)
        result = clean_records(records)
        total_removed = (
            result.removed_invalid_price
            + result.removed_wrong_currency
            + result.removed_exact_duplicates
        )
        assert result.clean_count + total_removed == result.raw_count

    def test_multiple_routes_produce_multiple_route_view_rows(self):
        r1 = _make_record(origin="DEL", destination="BOM", flight_number="6E-204")
        r2 = AirfareRecord(
            airline="IndiGo",
            flight_number="6E-301",
            source="MakeMyTrip",
            origin="DEL",
            destination="BLR",
            departure_date=date.today() + timedelta(days=14),
            price=4000.0,
            currency="INR",
            collected_at=datetime.utcnow(),
            stops=0,
            booking_window_days=14,
        )
        result = clean_records([r1, r2])
        routes = {
            (row["origin"], row["destination"])
            for _, row in result.route_view_df.iterrows()
        }
        assert ("DEL", "BOM") in routes
        assert ("DEL", "BLR") in routes


# ── get_route_summary() tests ─────────────────────────────────────────────────

class TestGetRouteSummary:

    def test_returns_dataframe(self):
        records = _make_records(5)
        result = clean_records(records)
        summary = get_route_summary(result.cleaned_df)
        assert isinstance(summary, pd.DataFrame)

    def test_has_required_columns(self):
        records = _make_records(5)
        result = clean_records(records)
        summary = get_route_summary(result.cleaned_df)
        for col in ["origin", "destination", "total_records", "min_fare", "max_fare", "avg_fare"]:
            assert col in summary.columns

    def test_min_fare_lte_max_fare(self):
        records = _make_records(5)
        result = clean_records(records)
        summary = get_route_summary(result.cleaned_df)
        assert (summary["min_fare"] <= summary["max_fare"]).all()
