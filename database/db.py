"""
database/db.py
==============
Database engine, session factory, and helper functions for saving
cleaned airfare records to the SQLite (default) or PostgreSQL database.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional

import pandas as pd
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.config import settings
from database.models import Base, DailyPriceIndex, FareObservation

console = Console()

# ── Engine & session factory ──────────────────────────────────────────────────

def _make_engine(url: str | None = None):
    db_url = url or settings.DATABASE_URL
    # SQLite-specific: enable WAL mode for better concurrency
    is_sqlite = db_url.startswith("sqlite")
    is_memory = ":memory:" in db_url or "mode=memory" in db_url
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    eng = create_engine(
        db_url,
        connect_args=connect_args,
        echo=settings.DEBUG,
    )
    if is_sqlite and not is_memory:
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _connection_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()
    return eng


engine = _make_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _new_session() -> Session:
    """
    Always creates a session from the *current* module-level SessionLocal.
    Calling this (instead of SessionLocal() directly) ensures that test
    monkeypatching of `database.db.SessionLocal` takes effect.
    """
    import database.db as _self
    return _self.SessionLocal()


def get_session() -> Session:
    """Dependency / context-manager entry for a DB session."""
    return _new_session()


# ── Schema management ─────────────────────────────────────────────────────────

def init_db(url: str | None = None) -> None:
    """
    Create all tables if they don't already exist.
    Safe to call on every startup.
    """
    target_engine = _make_engine(url) if url else engine
    Base.metadata.create_all(bind=target_engine)
    console.print("[bold green]✅ Database initialised (tables created / verified).[/bold green]")


def drop_db(url: str | None = None) -> None:
    """Drop all tables — use only in tests or development resets."""
    target_engine = _make_engine(url) if url else engine
    Base.metadata.drop_all(bind=target_engine)
    console.print("[bold red]⚠  All database tables dropped.[/bold red]")


# ── Save cleaned records ──────────────────────────────────────────────────────

def save_fare_observations(
    df: pd.DataFrame,
    session: Optional[Session] = None,
) -> dict[str, int]:
    """
    Insert cleaned fare observations into `fare_observations`.

    Handles duplicate records (same flight_number + departure_date + source)
    gracefully by skipping them and counting them separately.

    Parameters
    ----------
    df : pd.DataFrame
        Cleaned DataFrame from `data_processing.cleaning.clean_records()`.
    session : Session, optional
        Provide an existing session (useful in tests). If None, a new one
        is created and committed automatically.

    Returns
    -------
    dict with keys: inserted, skipped_duplicates, errors
    """
    own_session = session is None
    db = session or _new_session()

    # Ensure there is an active transaction so begin_nested() (savepoints) work.
    if not db.in_transaction():
        db.begin()

    inserted = 0
    skipped = 0
    errors = 0

    records_list = df.to_dict(orient="records") if not df.empty else []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task(
            "[cyan]Saving fare observations…", total=len(records_list)
        )

        for row in records_list:
            # Use a savepoint so an IntegrityError on one row doesn't
            # invalidate the entire external session.
            try:
                with db.begin_nested():
                    obs = FareObservation(
                        airline=row["airline"],
                        flight_number=row["flight_number"],
                        source=row["source"],
                        origin=row["origin"],
                        destination=row["destination"],
                        departure_date=row["departure_date"],
                        price=float(row["price"]),
                        currency=row.get("currency", "INR"),
                        collected_at=row.get("collected_at", datetime.utcnow()),
                        stops=int(row.get("stops", 0)),
                        booking_window_days=int(row.get("booking_window_days", 0)),
                        is_valid=True,
                    )
                    db.add(obs)
                inserted += 1
            except IntegrityError:
                skipped += 1
            except Exception as exc:
                console.print(f"[red]DB error for row: {exc}[/red]")
                errors += 1

            progress.advance(task)

    if own_session:
        try:
            db.commit()
        finally:
            db.close()

    console.print(
        f"[bold green]✅ DB save complete:[/bold green] "
        f"[green]{inserted:,} inserted[/green], "
        f"[yellow]{skipped:,} duplicates skipped[/yellow], "
        f"[red]{errors:,} errors[/red]."
    )
    return {"inserted": inserted, "skipped_duplicates": skipped, "errors": errors}


def save_daily_index(
    route_view_df: pd.DataFrame,
    index_date: Optional[date] = None,
    session: Optional[Session] = None,
) -> dict[str, int]:
    """
    Upsert rows into `daily_price_index` from the route-level view DataFrame.

    Parameters
    ----------
    route_view_df : pd.DataFrame
        Route-level deduplicated DataFrame from the cleaning pipeline.
    index_date : date, optional
        The date to stamp on the index rows. Defaults to today.
    session : Session, optional
        Provide an existing session. If None, one is created and committed.

    Returns
    -------
    dict with keys: inserted, skipped_duplicates, errors
    """
    own_session = session is None
    db = session or _new_session()

    # Ensure there is an active transaction so begin_nested() (savepoints) work.
    if not db.in_transaction():
        db.begin()

    today = index_date or date.today()

    inserted = 0
    skipped = 0
    errors = 0

    rows = route_view_df.to_dict(orient="records")

    for row in rows:
        try:
            with db.begin_nested():
                idx = DailyPriceIndex(
                    origin=row["origin"],
                    destination=row["destination"],
                    index_date=today,
                    booking_window_days=int(row.get("booking_window_days", 0)),
                    median_fare=float(row.get("median_price", row.get("avg_price", 0))),
                    mean_fare=float(row.get("avg_price", 0)),
                    min_fare=float(row.get("min_price", 0)),
                    max_fare=float(row.get("max_price", 0)),
                    num_observations=int(row.get("num_observations", 1)),
                    computed_at=datetime.utcnow(),
                )
                db.add(idx)
            inserted += 1
        except IntegrityError:
            skipped += 1
        except Exception as exc:
            console.print(f"[red]Index DB error: {exc}[/red]")
            errors += 1

    if own_session:
        try:
            db.commit()
        finally:
            db.close()

    console.print(
        f"[bold green]✅ Index save complete:[/bold green] "
        f"[green]{inserted:,} inserted[/green], "
        f"[yellow]{skipped:,} duplicates skipped[/yellow], "
        f"[red]{errors:,} errors[/red]."
    )
    return {"inserted": inserted, "skipped_duplicates": skipped, "errors": errors}


# ── Quick health-check ────────────────────────────────────────────────────────

def db_health_check() -> bool:
    """Returns True if the DB is reachable."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        console.print(f"[red]DB health check failed: {exc}[/red]")
        return False
