"""Tests for DatabaseManager, including filter_assets_by_pattern, schema, and round-trip."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from moneyfarm.database import DatabaseManager
from moneyfarm.data_providers.base import normalize_history_df


@pytest.fixture
def db(tmp_path: Path):
    """Temporary database with sample mapping and metadata."""
    db_path = str(tmp_path / "test.sqlite")
    manager = DatabaseManager(db_path)
    with manager.get_connection() as conn:
        cur = conn.cursor()
        cur.executemany(
            "INSERT INTO isin_ric_mapping (isin, ric) VALUES (?, ?)",
            [("IE00B4L5Y983", "SMH.AS"), ("IE00B3VVMM84", "VWCE.AS")],
        )
        cur.execute(
            """
            INSERT INTO history_metadata (
                isin, currency, symbol, exchange_name, full_exchange_name,
                instrument_type, gmt_offset, timezone, exchange_timezone_name,
                long_name, short_name, sector, last_updated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "IE00B4L5Y983",
                "EUR",
                "SMH",
                "AMS",
                "Euronext Amsterdam",
                "ETF",
                3600,
                "CET",
                "Europe/Amsterdam",
                "iShares MSCI USA Semiconductors UCITS ETF",
                "iShares Semiconductors",
                "Technology",
                datetime.now().isoformat(),
            ),
        )
        cur.execute(
            """
            INSERT INTO history_metadata (
                isin, currency, symbol, exchange_name, full_exchange_name,
                instrument_type, gmt_offset, timezone, exchange_timezone_name,
                long_name, short_name, sector, last_updated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "IE00B3VVMM84",
                "EUR",
                "VWCE",
                "AMS",
                "Euronext Amsterdam",
                "ETF",
                3600,
                "CET",
                "Europe/Amsterdam",
                "Vanguard FTSE All-World UCITS ETF",
                "Vanguard All-World",
                "Mixed",
                datetime.now().isoformat(),
            ),
        )
        conn.commit()
    return manager


def test_filter_assets_by_pattern_semiconductors(db: DatabaseManager) -> None:
    """Filter returns only assets whose metadata contains 'semiconductors'."""
    result = db.filter_assets_by_pattern("semiconductors")
    assert len(result) == 1
    assert result.index[0] == "IE00B4L5Y983"
    row_text = " ".join(str(x) for x in result.iloc[0] if pd.notna(x)).lower()
    assert "semiconductors" in row_text


def test_filter_assets_by_pattern_no_match(db: DatabaseManager) -> None:
    """Filter with non-matching pattern returns empty DataFrame."""
    result = db.filter_assets_by_pattern("nonexistentkeyword123")
    assert len(result) == 0


def test_filter_assets_by_pattern_regex(db: DatabaseManager) -> None:
    """Filter accepts regex (e.g. tech|semiconductor)."""
    result = db.filter_assets_by_pattern(r"tech|semiconductor")
    assert len(result) >= 1
    assert "IE00B4L5Y983" in result.index


def test_filter_assets_by_pattern_invalid_regex(db: DatabaseManager) -> None:
    """Invalid regex raises ValueError."""
    with pytest.raises(ValueError, match="Invalid regex"):
        db.filter_assets_by_pattern(r"unclosed[pattern")


def test_filter_assets_by_sector(db: DatabaseManager) -> None:
    """filter_assets(sector=...) returns only that sector."""
    result = db.filter_assets(sector="Technology")
    assert len(result) == 1
    assert result.index[0] == "IE00B4L5Y983"
    result_mixed = db.filter_assets(sector="Mixed")
    assert len(result_mixed) == 1
    assert result_mixed.index[0] == "IE00B3VVMM84"


def test_filter_assets_by_currency(db: DatabaseManager) -> None:
    """filter_assets(currency=...) returns only that currency."""
    result = db.filter_assets(currency="EUR")
    assert len(result) == 2


def test_filter_assets_combined(db: DatabaseManager) -> None:
    """filter_assets ANDs criteria (pattern + sector)."""
    result = db.filter_assets(pattern="semiconductors", sector="Technology")
    assert len(result) == 1
    assert result.index[0] == "IE00B4L5Y983"
    result_none = db.filter_assets(pattern="semiconductors", sector="Mixed")
    assert len(result_none) == 0


def test_list_sectors(db: DatabaseManager) -> None:
    """list_sectors returns distinct sorted sectors."""
    sectors = db.list_sectors()
    assert "Technology" in sectors
    assert "Mixed" in sectors
    assert sectors == sorted(sectors)


def test_list_currencies(db: DatabaseManager) -> None:
    """list_currencies returns distinct sorted currencies."""
    currencies = db.list_currencies()
    assert "EUR" in currencies
    assert currencies == sorted(currencies)


def test_get_assets_by_isins(db: DatabaseManager) -> None:
    """get_assets_by_isins returns only requested ISINs."""
    result = db.get_assets_by_isins(["IE00B4L5Y983"])
    assert len(result) == 1
    assert result.index[0] == "IE00B4L5Y983"
    result_two = db.get_assets_by_isins(["IE00B4L5Y983", "IE00B3VVMM84"])
    assert len(result_two) == 2
    assert db.get_assets_by_isins([]).empty


def test_filter_assets_with_history(db: DatabaseManager, tmp_path: Path) -> None:
    """filter_assets_with_history returns only assets with history in date range."""
    # Fixture db has no history; add one row for IE00B4L5Y983
    with db.get_connection() as conn:
        conn.execute(
            "INSERT INTO history (isin, date, open, high, low, close, volume, adj_close, dividends, stock_splits, capital_gains) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("IE00B4L5Y983", "2024-06-01", 1.0, 1.0, 1.0, 1.0, 0, 1.0, 0.0, 0.0, 0.0),
        )
        conn.commit()
    result = db.filter_assets_with_history()
    assert len(result) == 1
    assert result.index[0] == "IE00B4L5Y983"
    result_range = db.filter_assets_with_history(start_date="2024-05-01", end_date="2024-06-30")
    assert len(result_range) == 1
    result_empty = db.filter_assets_with_history(start_date="2020-01-01", end_date="2020-12-31")
    assert len(result_empty) == 0


def test_sqlite_schema_tables_exist(tmp_path: Path) -> None:
    """Fresh DatabaseManager creates isin_ric_mapping, history_metadata, history tables."""
    db_path = str(tmp_path / "schema_test.sqlite")
    db = DatabaseManager(db_path)
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('isin_ric_mapping', 'history_metadata', 'history')"
        )
        tables = {row[0] for row in cur.fetchall()}
    assert "isin_ric_mapping" in tables
    assert "history_metadata" in tables
    assert "history" in tables


def test_sqlite_history_columns(tmp_path: Path) -> None:
    """history table has expected columns for normalized schema."""
    db_path = str(tmp_path / "cols_test.sqlite")
    db = DatabaseManager(db_path)
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(history)")
        columns = {row[1] for row in cur.fetchall()}
    expected = {"isin", "date", "open", "high", "low", "close", "volume", "adj_close", "dividends", "stock_splits", "capital_gains"}
    assert expected.issubset(columns), f"missing columns: {expected - columns}"


def test_update_history_roundtrip(tmp_path: Path) -> None:
    """DataFrame in normalized schema written by update_history is read back correctly."""
    db_path = str(tmp_path / "roundtrip.sqlite")
    db = DatabaseManager(db_path)
    db.cache_ric("IE00B4L5Y983", "SPY")
    rows = [
        {
            "Date": datetime(2024, 6, 1),
            "Open": 100.0,
            "High": 102.0,
            "Low": 99.0,
            "Close": 101.0,
            "Volume": 1_000_000,
            "Adj Close": 101.0,
            "Dividends": 0.0,
            "Stock Splits": 0.0,
            "Capital Gains": 0.5,
        }
    ]
    df = pd.DataFrame(rows)
    df = normalize_history_df(df)
    db.update_history("IE00B4L5Y983", df)
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT date, open, high, low, close, volume, adj_close, dividends, stock_splits, capital_gains FROM history WHERE isin = ?",
            ("IE00B4L5Y983",),
        )
        row = cur.fetchone()
    assert row is not None
    assert row[0] == "2024-06-01"
    assert row[1] == 100.0 and row[2] == 102.0 and row[3] == 99.0 and row[4] == 101.0
    assert row[5] == 1_000_000 and row[6] == 101.0
    assert row[7] == 0.0 and row[8] == 0.0 and row[9] == 0.5


def test_update_history_metadata_roundtrip(tmp_path: Path) -> None:
    """update_history_metadata then get_history_metadata returns matching data."""
    db_path = str(tmp_path / "meta_roundtrip.sqlite")
    db = DatabaseManager(db_path)
    db.cache_ric("IE00B4L5Y983", "SPY")
    meta = {
        "currency": "USD",
        "symbol": "SPY",
        "exchangeName": "NYQ",
        "fullExchangeName": "NYSE",
        "instrumentType": "ETF",
        "longName": "SPDR S&P 500",
        "shortName": "SPDR S&P 500",
    }
    db.update_history_metadata("IE00B4L5Y983", meta, sector="Technology")
    out = db.get_history_metadata("IE00B4L5Y983")
    assert out is not None
    assert out["currency"] == "USD"
    assert out["symbol"] == "SPY"
    assert out["short_name"] == "SPDR S&P 500"
    assert out["sector"] == "Technology"
