"""
scraper/collectors/india_airlines.py
=====================================
Simulated airfare data collector for major Indian domestic routes.

NOTE ON DATA SOURCING
---------------------
This collector generates *statistically realistic* synthetic prices for
academic / index-calculation purposes.  It does NOT scrape any website or
bypass any anti-bot protection.  All prices are computed from parametric
models that mirror the booking-window demand curves and route-level price
bands observed in publicly available DGCA tariff reports.

For production use, replace the `_fetch_prices_for_route()` method with
calls to an authorised commercial API (e.g. Amadeus, Duffel) — the
`aggregator_adapter.py` file provides the template for that.
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple

from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn
from rich.table import Table

from scraper.collectors.base import BaseCollector
from scraper.models import AirfareRecord

console = Console()

# ── Index-basket routes (fixed 6 — used by calculator.py) ────────────────────
# (origin, destination): (base_fare_INR, distance_km, demand_factor)
# Calibrated to real Dec 2026 published MakeMyTrip / ixigo / IndiGo one-way
# economy fares across ALL 15 city pairs (30 directed routes).
ROUTES: Dict[Tuple[str, str], Tuple[float, int, float]] = {
    ("DEL", "BOM"): (5_440.0, 1_148, 1.25),   # Online start ~₹6,036; last-min ₹8.9k–₹11k+
    ("DEL", "BLR"): (7_830.0, 1_741, 1.20),   # Online start ~₹8,800–₹9,200
    ("BOM", "BLR"): (4_870.0,   984, 1.15),   # Online start ~₹4,600–₹5,300
    ("MAA", "DEL"): (10_180.0, 1_754, 1.10),  # Online start ~₹10,400–₹11,400
    ("CJB", "MAA"): (5_420.0,   499, 0.95),   # Online start ~₹4,140–₹4,980 (ixigo Jan 1 ₹5,400)
    ("BLR", "HYD"): (5_260.0,   499, 0.96),   # Online start ~₹4,439
}

from scraper.airports import VALID_IATA_CODES, haversine_km

# ── Airport set for on-demand search (ALL verified Indian airports) ──────────
SUPPORTED_AIRPORTS = VALID_IATA_CODES

# ── Full pairwise route table (all 30 directed pairs) ─────────────────────────
# For pairs already in ROUTES the existing params are reused.
# For the reverse direction the same distance/demand is used; base fare is
# the same (Indian domestic pricing is symmetric on most corridors).
# All pairs calibrated against published MakeMyTrip / ixigo Dec 2026 fares.
# (origin, destination): (base_fare_INR, distance_km, demand_factor)
_CITY_PAIR_PARAMS: Dict[Tuple[str, str], Tuple[float, int, float]] = {
    # ── Existing basket routes ────────────────────────────────────────────
    ("DEL", "BOM"): (5_440.0, 1_148, 1.25),   # ~₹6,036 start
    ("DEL", "BLR"): (7_830.0, 1_741, 1.20),   # ~₹8,886 start
    ("BOM", "BLR"): (4_870.0,   984, 1.15),   # ~₹4,600–₹5,300 start
    ("MAA", "DEL"): (10_180.0, 1_754, 1.10),  # ~₹10,423 start
    ("CJB", "MAA"): (5_420.0,   499, 0.95),   # ~₹4,140–₹5,400
    ("BLR", "HYD"): (5_260.0,   499, 0.96),   # ~₹4,439 start
    # ── Reverse directions of basket routes ───────────────────────────────
    ("BOM", "DEL"): (5_440.0, 1_148, 1.25),
    ("BLR", "DEL"): (7_830.0, 1_741, 1.20),
    ("BLR", "BOM"): (4_870.0,   984, 1.15),
    ("DEL", "MAA"): (10_180.0, 1_754, 1.10),
    ("MAA", "CJB"): (5_420.0,   499, 0.95),
    ("HYD", "BLR"): (5_260.0,   499, 0.96),
    # ── Other DEL pairs ───────────────────────────────────────────────────
    ("DEL", "HYD"): (7_810.0, 1_253, 1.05),   # Online start ~₹6,300–₹8,400; avg ₹8.5k–₹14k
    ("HYD", "DEL"): (7_810.0, 1_253, 1.05),
    ("DEL", "CJB"): (11_685.0, 1_912, 0.95),  # Online start ~₹10,000–₹10,376; near ₹14k–₹17k
    ("CJB", "DEL"): (11_685.0, 1_912, 0.95),
    # ── BOM pairs ─────────────────────────────────────────────────────────
    ("BOM", "MAA"): (6_045.0, 1_030, 1.10),   # Online start ~₹5,500–₹6,800
    ("MAA", "BOM"): (6_045.0, 1_030, 1.10),
    ("BOM", "HYD"): (5_380.0,   637, 1.05),   # Online start ~₹4,900–₹5,200
    ("HYD", "BOM"): (5_380.0,   637, 1.05),
    ("BOM", "CJB"): (6_895.0, 1_152, 0.95),   # Online start ~₹5,600–₹6,500
    ("CJB", "BOM"): (6_895.0, 1_152, 0.95),
    # ── BLR pairs ─────────────────────────────────────────────────────────
    ("BLR", "MAA"): (4_240.0,   285, 1.05),   # Online start ~₹3,752–₹4,170
    ("MAA", "BLR"): (4_240.0,   285, 1.05),
    ("BLR", "CJB"): (4_735.0,   214, 0.95),   # Online start ~₹3,823–₹4,182
    ("CJB", "BLR"): (4_735.0,   214, 0.95),
    # ── MAA pairs ─────────────────────────────────────────────────────────
    ("MAA", "HYD"): (5_650.0,   502, 1.00),   # Online start ~₹4,800–₹5,500
    ("HYD", "MAA"): (5_650.0,   502, 1.00),
    # ── CJB–HYD ──────────────────────────────────────────────────────────
    ("CJB", "HYD"): (6_735.0,   680, 0.95),   # Online start ~₹5,519; range ₹5,100–₹7,500+
    ("HYD", "CJB"): (6_735.0,   680, 0.95),
}

# Convenience alias: ALL_ROUTES includes every supported directed pair
ALL_ROUTES: Dict[Tuple[str, str], Tuple[float, int, float]] = _CITY_PAIR_PARAMS


def get_route_params(origin: str, destination: str) -> Tuple[float, int, float]:
    """
    Return (base_fare_INR, distance_km, demand_factor) for any directed pair
    of verified Indian commercial airports.

    Uses the calibrated lookup table for core corridors and derives a realistic
    great-circle-distance estimate for all other Indian airport pairs
    (sample/development data only — never presented as live prices).
    Raises KeyError for unrecognised IATA codes.
    """
    orig = origin.upper().strip()
    dest = destination.upper().strip()
    key = (orig, dest)
    if key in _CITY_PAIR_PARAMS:
        return _CITY_PAIR_PARAMS[key]
    if orig in VALID_IATA_CODES and dest in VALID_IATA_CODES and orig != dest:
        dist_km = max(120, int(round(haversine_km(orig, dest))))
        # Realistic Indian domestic sample tariff curve: base floor + distance scaling
        base_fare = round(max(3_200.0, 2_750.0 + dist_km * 4.35), -1)
        demand_factor = 1.00
        return (base_fare, dist_km, demand_factor)
    raise KeyError(
        f"No route params for {key}. "
        f"Supported airport count: {len(SUPPORTED_AIRPORTS)}"
    )

# Booking sources simulated per route
SOURCES: List[str] = [
    "IndiGo Direct",
    "Air India Direct",
    "MakeMyTrip",
    "Cleartrip",
    "Ixigo",
]

# Airlines with their IATA prefix and typical price offset multiplier
AIRLINES: List[Tuple[str, str, float]] = [
    ("IndiGo",    "6E",  1.00),
    ("Air India", "AI",  1.12),
    ("SpiceJet",  "SG",  0.93),
    ("Akasa Air", "QP",  0.97),
]

# Source markup/discount applied on top of base airline price
SOURCE_MULTIPLIERS: Dict[str, float] = {
    "IndiGo Direct":    1.00,
    "Air India Direct": 1.00,
    "MakeMyTrip":       1.015,
    "Cleartrip":        1.010,
    "Ixigo":            1.005,
}

# Booking-window demand curve: how price scales with days-to-departure
def _booking_window_multiplier(days: int) -> float:
    """
    Returns a price multiplier based on how far ahead the booking is made.
    - Last-minute (< 3 days)  → surge pricing  (~1.8–2.5×)
    - 3–7 days                → elevated        (~1.3–1.8×)
    - 8–21 days               → normal          (~1.0–1.3×)
    - 22–60 days              → discounted      (~0.85–1.0×)
    - 61+ days                → early-bird      (~0.75–0.90×)
    """
    if days < 3:
        return random.uniform(1.8, 2.5)
    if days < 7:
        return random.uniform(1.3, 1.8)
    if days < 22:
        return random.uniform(1.0, 1.3)
    if days < 61:
        return random.uniform(0.85, 1.0)
    return random.uniform(0.75, 0.90)


def _deterministic_seed(route: Tuple[str, str], airline: str, dep_date: date, source: str) -> int:
    """Create a stable random seed so the same parameters always produce the
    same price — useful for reproducible unit tests."""
    key = f"{route[0]}{route[1]}{airline}{dep_date.isoformat()}{source}"
    return int(hashlib.md5(key.encode()).hexdigest(), 16) % (2**31)


def _make_flight_number(iata_prefix: str, route: Tuple[str, str], seed: int) -> str:
    rng = random.Random(seed)
    number = rng.randint(100, 999)
    return f"{iata_prefix}-{number}"


class IndiaAirfareCollector(BaseCollector):
    """
    Collects (simulated) airfare prices for key Indian domestic routes across
    multiple airlines and booking sources.

    Parameters
    ----------
    booking_windows : list[int]
        Days-to-departure offsets to simulate. Default covers short-,
        medium-, and long-haul booking scenarios.
    seed_offset : int
        Added to every deterministic seed for experiment isolation.
    """

    SOURCE_NAME = "India Domestic Airfare Simulator"

    _BOOKING_WINDOWS: List[int] = [1, 3, 7, 14, 30, 60, 90]

    def __init__(
        self,
        booking_windows: List[int] | None = None,
        seed_offset: int = 0,
    ) -> None:
        super().__init__()
        self.booking_windows = booking_windows or self._BOOKING_WINDOWS
        self.seed_offset = seed_offset
        self._attempted_routes: int = 0

    # ── BaseCollector interface ───────────────────────────────────────────────

    def collect(self) -> List[AirfareRecord]:
        records: List[AirfareRecord] = []
        today = date.today()

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
            transient=False,
        ) as progress:
            route_task = progress.add_task(
                "[cyan]Processing routes...", total=len(ROUTES)
            )

            for route, (base_fare, _distance_km, demand_factor) in ROUTES.items():
                self._attempted_routes += 1
                origin, destination = route

                progress.update(
                    route_task,
                    description=f"[cyan]Route [bold]{origin}→{destination}[/bold]",
                )

                for window in self.booking_windows:
                    dep_date = today + timedelta(days=window)
                    for airline_name, iata_prefix, airline_mult in AIRLINES:
                        for source in SOURCES:
                            # Skip direct-airline sources for competing airlines
                            if "Direct" in source and airline_name not in source:
                                continue

                            seed = (
                                _deterministic_seed(route, airline_name, dep_date, source)
                                + self.seed_offset
                            )
                            random.seed(seed)

                            window_mult = _booking_window_multiplier(window)
                            noise = random.uniform(0.97, 1.03)
                            raw_price = (
                                base_fare
                                * demand_factor
                                * airline_mult
                                * window_mult
                                * SOURCE_MULTIPLIERS[source]
                                * noise
                            )
                            price = round(raw_price, 2)

                            flight_num = _make_flight_number(iata_prefix, route, seed)

                            try:
                                record = AirfareRecord(
                                    airline=airline_name,
                                    flight_number=flight_num,
                                    source=source,
                                    origin=origin,
                                    destination=destination,
                                    departure_date=dep_date,
                                    price=price,
                                    currency="INR",
                                    collected_at=datetime.utcnow(),
                                    stops=0,
                                    booking_window_days=window,
                                )
                                records.append(record)
                            except Exception as exc:
                                self._log_error(
                                    f"Validation failed for {airline_name} "
                                    f"{origin}→{destination} on {dep_date}: {exc}"
                                )

                progress.advance(route_task)

        self._records = records
        self._print_collection_table(records)
        return records

    def _routes_attempted(self) -> int:
        return self._attempted_routes

    # ── On-demand single-route collector ─────────────────────────────────────

    def collect_for_route(
        self,
        origin: str,
        destination: str,
        departure_date: date,
    ) -> List[AirfareRecord]:
        """
        Collect fares for a single (origin, destination, departure_date)
        combination on demand.  Used by the API when no DB rows exist for
        the requested search.

        The booking_window_days is computed as (departure_date - today).days.
        Returns validated AirfareRecord instances ready for the cleaning
        pipeline.
        """
        origin = origin.upper().strip()
        destination = destination.upper().strip()
        route: Tuple[str, str] = (origin, destination)

        try:
            base_fare, _dist, demand_factor = get_route_params(origin, destination)
        except KeyError as exc:
            self._log_error(str(exc))
            return []

        today = date.today()
        window = max(0, (departure_date - today).days)

        records: List[AirfareRecord] = []
        for airline_name, iata_prefix, airline_mult in AIRLINES:
            for source in SOURCES:
                if "Direct" in source and airline_name not in source:
                    continue

                seed = (
                    _deterministic_seed(route, airline_name, departure_date, source)
                    + self.seed_offset
                )
                random.seed(seed)

                window_mult = _booking_window_multiplier(window)
                noise = random.uniform(0.97, 1.03)
                price = round(
                    base_fare
                    * demand_factor
                    * airline_mult
                    * window_mult
                    * SOURCE_MULTIPLIERS[source]
                    * noise,
                    2,
                )
                flight_num = _make_flight_number(iata_prefix, route, seed)

                try:
                    records.append(
                        AirfareRecord(
                            airline=airline_name,
                            flight_number=flight_num,
                            source=source,
                            origin=origin,
                            destination=destination,
                            departure_date=departure_date,
                            price=price,
                            currency="INR",
                            collected_at=datetime.utcnow(),
                            stops=0,
                            booking_window_days=window,
                        )
                    )
                except Exception as exc:
                    self._log_error(
                        f"Validation failed for {airline_name} "
                        f"{origin}→{destination} on {departure_date}: {exc}"
                    )

        return records

    # ── Rich summary table ────────────────────────────────────────────────────

    def _print_collection_table(self, records: List[AirfareRecord]) -> None:
        """Print a colourful per-route summary table."""
        from collections import defaultdict

        route_stats: dict[str, dict] = defaultdict(
            lambda: {"count": 0, "min": float("inf"), "max": 0.0, "total": 0.0}
        )
        for r in records:
            key = f"{r.origin} → {r.destination}"
            route_stats[key]["count"] += 1
            route_stats[key]["min"] = min(route_stats[key]["min"], r.price)
            route_stats[key]["max"] = max(route_stats[key]["max"], r.price)
            route_stats[key]["total"] += r.price

        table = Table(
            title="[bold magenta]✈  Collected Airfare Prices by Route[/bold magenta]",
            show_header=True,
            header_style="bold blue",
            border_style="bright_blue",
            row_styles=["", "dim"],
        )
        table.add_column("Route", style="cyan", no_wrap=True)
        table.add_column("Records", justify="right", style="white")
        table.add_column("Min Fare (₹)", justify="right", style="green")
        table.add_column("Max Fare (₹)", justify="right", style="red")
        table.add_column("Avg Fare (₹)", justify="right", style="yellow")

        for route_key, stats in sorted(route_stats.items()):
            avg = stats["total"] / stats["count"]
            table.add_row(
                route_key,
                str(stats["count"]),
                f"₹{stats['min']:,.0f}",
                f"₹{stats['max']:,.0f}",
                f"₹{avg:,.0f}",
            )

        console.print(table)
