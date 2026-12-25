-- =============================================================================
-- database/schema.sql
-- PostgreSQL-compatible DDL for the Airfare Price Index database.
-- For local development, SQLite is used automatically via SQLAlchemy.
-- Use this file for production deployment on PostgreSQL 14+.
-- =============================================================================

-- ── Extensions ────────────────────────────────────────────────────────────────
-- Enables gen_random_uuid() — available by default in PostgreSQL 13+
-- CREATE EXTENSION IF NOT EXISTS pgcrypto;


-- ── fare_observations ─────────────────────────────────────────────────────────
-- Stores every individual airfare price observation from every source.
-- Duplicates (same flight from two aggregators) are retained here and
-- removed during the index calculation step.

CREATE TABLE IF NOT EXISTS fare_observations (
    id                   BIGSERIAL PRIMARY KEY,
    airline              VARCHAR(64)     NOT NULL,
    flight_number        VARCHAR(16)     NOT NULL,
    source               VARCHAR(64)     NOT NULL,
    origin               CHAR(3)         NOT NULL,
    destination          CHAR(3)         NOT NULL,
    departure_date       DATE            NOT NULL,
    price                NUMERIC(12, 2)  NOT NULL CHECK (price > 0),
    currency             CHAR(3)         NOT NULL DEFAULT 'INR',
    collected_at         TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    stops                SMALLINT        NOT NULL DEFAULT 0 CHECK (stops >= 0),
    booking_window_days  SMALLINT        NOT NULL DEFAULT 0 CHECK (booking_window_days >= 0),
    is_valid             BOOLEAN         NOT NULL DEFAULT TRUE,

    CONSTRAINT uq_fare_obs_flight_source
        UNIQUE (flight_number, departure_date, source)
);

-- Indexes for common query patterns
CREATE INDEX IF NOT EXISTS ix_fare_obs_route_date
    ON fare_observations (origin, destination, departure_date);

CREATE INDEX IF NOT EXISTS ix_fare_obs_collected_at
    ON fare_observations (collected_at DESC);

CREATE INDEX IF NOT EXISTS ix_fare_obs_booking_window
    ON fare_observations (booking_window_days);

COMMENT ON TABLE fare_observations IS
    'Raw airfare price observations. One row per flight per source per day.';


-- ── daily_price_index ─────────────────────────────────────────────────────────
-- Pre-aggregated daily price index per route.
-- Populated by the index_calculation module after cleaning.

CREATE TABLE IF NOT EXISTS daily_price_index (
    id                   BIGSERIAL PRIMARY KEY,
    origin               CHAR(3)         NOT NULL,
    destination          CHAR(3)         NOT NULL,
    index_date           DATE            NOT NULL,
    booking_window_days  SMALLINT        NOT NULL DEFAULT 0,

    -- Fare statistics derived from cleaned observations
    median_fare          NUMERIC(12, 2)  NOT NULL,
    mean_fare            NUMERIC(12, 2)  NOT NULL,
    min_fare             NUMERIC(12, 2)  NOT NULL CHECK (min_fare > 0),
    max_fare             NUMERIC(12, 2)  NOT NULL CHECK (max_fare > 0),
    num_observations     INTEGER         NOT NULL CHECK (num_observations > 0),

    computed_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_daily_index_route_date_window
        UNIQUE (origin, destination, index_date, booking_window_days)
);

CREATE INDEX IF NOT EXISTS ix_daily_index_date
    ON daily_price_index (index_date DESC);

CREATE INDEX IF NOT EXISTS ix_daily_index_route
    ON daily_price_index (origin, destination, index_date DESC);

COMMENT ON TABLE daily_price_index IS
    'Aggregated daily price index per route and booking window.';


-- ── Useful views ──────────────────────────────────────────────────────────────

-- Latest price per route (most recent collection)
CREATE OR REPLACE VIEW vw_latest_fares AS
SELECT DISTINCT ON (origin, destination)
    origin,
    destination,
    airline,
    flight_number,
    departure_date,
    price,
    source,
    collected_at
FROM fare_observations
WHERE is_valid = TRUE
ORDER BY origin, destination, collected_at DESC;

-- Route-level cheapest observed fare per day
CREATE OR REPLACE VIEW vw_cheapest_fares AS
SELECT
    origin,
    destination,
    departure_date,
    booking_window_days,
    MIN(price)   AS cheapest_fare,
    AVG(price)   AS avg_fare,
    COUNT(*)     AS num_sources
FROM fare_observations
WHERE is_valid = TRUE
GROUP BY origin, destination, departure_date, booking_window_days;
