"""
database/models.py
==================
SQLAlchemy ORM models for the Airfare Price Index database.

Tables
------
FareObservation  — one row per price collected from one source
DailyPriceIndex  — one row per route per calendar day (computed aggregate)
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
    pass


class FareObservation(Base):
    """
    Stores every individual airfare price observation collected from any source.

    A single flight (flight_number + departure_date) may appear multiple times
    here if it was observed from multiple aggregator sources — deduplication
    happens during index calculation, not at the storage layer.
    """

    __tablename__ = "fare_observations"
    __table_args__ = (
        # Fast lookups for the cleaning / deduplication query
        Index("ix_fare_obs_route_date", "origin", "destination", "departure_date"),
        Index("ix_fare_obs_collected_at", "collected_at"),
        # Unique constraint: same flight from same source on same day is a duplicate
        UniqueConstraint(
            "flight_number", "departure_date", "source", name="uq_fare_obs_flight_source"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    airline: Mapped[str] = mapped_column(String(64), nullable=False)
    flight_number: Mapped[str] = mapped_column(String(16), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    origin: Mapped[str] = mapped_column(String(3), nullable=False)
    destination: Mapped[str] = mapped_column(String(3), nullable=False)
    departure_date: Mapped[date] = mapped_column(Date, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    collected_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    stops: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    booking_window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    def __repr__(self) -> str:
        return (
            f"<FareObservation {self.flight_number} "
            f"{self.origin}→{self.destination} "
            f"{self.departure_date} ₹{self.price:,.0f} [{self.source}]>"
        )


class DailyPriceIndex(Base):
    """
    Pre-computed daily price index for each route.

    Populated by the index_calculation module after cleaning.
    Stores the median, mean, min, and max fares for a given
    (origin, destination, index_date, booking_window_days) combination
    along with the number of observations used.
    """

    __tablename__ = "daily_price_index"
    __table_args__ = (
        UniqueConstraint(
            "origin", "destination", "index_date", "booking_window_days",
            name="uq_daily_index_route_date_window",
        ),
        Index("ix_daily_index_date", "index_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    origin: Mapped[str] = mapped_column(String(3), nullable=False)
    destination: Mapped[str] = mapped_column(String(3), nullable=False)
    index_date: Mapped[date] = mapped_column(Date, nullable=False)
    booking_window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Fare statistics
    median_fare: Mapped[float] = mapped_column(Float, nullable=False)
    mean_fare: Mapped[float] = mapped_column(Float, nullable=False)
    min_fare: Mapped[float] = mapped_column(Float, nullable=False)
    max_fare: Mapped[float] = mapped_column(Float, nullable=False)
    num_observations: Mapped[int] = mapped_column(Integer, nullable=False)

    # Computed at
    computed_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:
        return (
            f"<DailyPriceIndex {self.origin}→{self.destination} "
            f"{self.index_date} median=₹{self.median_fare:,.0f} "
            f"n={self.num_observations}>"
        )
