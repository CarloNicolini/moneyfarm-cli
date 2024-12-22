from datetime import datetime
import sqlite3
import pandas as pd
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Optional
import os


@dataclass
class DatabaseConfig:
    """Configuration for SQLite database."""

    db_path: str = "moneyfarm.sqlite"


class DatabaseManager:
    """Manages database operations for Yahoo Finance data."""

    def __init__(self, db_path: str):
        """Initialize database manager with path to SQLite database."""
        self.db_path = db_path
        self._init_db()

    @classmethod
    def from_existing(cls, db_path: str) -> "DatabaseManager":
        """
        Create a DatabaseManager instance from an existing database file.

        Args:
            db_path: Path to the existing SQLite database file

        Returns:
            DatabaseManager: Instance connected to the existing database

        Raises:
            FileNotFoundError: If the database file doesn't exist
            sqlite3.DatabaseError: If the file exists but is not a valid SQLite database
        """
        # Check if file exists
        if not os.path.exists(db_path):
            raise FileNotFoundError(f"Database file not found: {db_path}")

        # Verify it's a valid SQLite database
        try:
            conn = sqlite3.connect(db_path)
            conn.close()
        except sqlite3.DatabaseError as e:
            raise sqlite3.DatabaseError(
                f"Invalid SQLite database at {db_path}: {str(e)}"
            )

        return cls(db_path)

    @contextmanager
    def get_connection(self):
        """Context manager for database connections."""
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self):
        """Initialize database tables if they don't exist."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.executescript("""
                -- Main ISIN-Ticker mapping table
                CREATE TABLE IF NOT EXISTS isin_ticker_mapping (
                    isin TEXT PRIMARY KEY,
                    ticker TEXT NOT NULL,
                    name TEXT,
                    last_updated TIMESTAMP
                );

                -- Additional ISIN metadata
                CREATE TABLE IF NOT EXISTS isin_metadata (
                    isin TEXT PRIMARY KEY,
                    lipper_classification TEXT,
                    instrument_type TEXT,
                    domicile TEXT,
                    countries_registered TEXT,
                    currency TEXT,
                    exchange TEXT,
                    exchange_inav TEXT,
                    last_updated TIMESTAMP,
                    FOREIGN KEY (isin) REFERENCES isin_ticker_mapping(isin)
                );

                CREATE TABLE IF NOT EXISTS isin_ticker_map (
                    isin TEXT PRIMARY KEY,
                    ticker TEXT NOT NULL,
                    last_updated TIMESTAMP
                );
                
                CREATE TABLE IF NOT EXISTS tickers (
                    isin TEXT PRIMARY KEY,
                    ticker TEXT NOT NULL,
                    name TEXT,
                    exchange TEXT,
                    currency TEXT,
                    last_updated TIMESTAMP
                );
                
                CREATE TABLE IF NOT EXISTS sectors (
                    ticker TEXT PRIMARY KEY,
                    sector TEXT,
                    country TEXT,
                    last_updated TIMESTAMP,
                    FOREIGN KEY (ticker) REFERENCES tickers(ticker)
                );
                
                CREATE TABLE IF NOT EXISTS history (
                    ticker TEXT,
                    date DATE,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume INTEGER,
                    adjClose REAL,
                    dividends REAL,
                    stockSplits REAL,
                    capitalGains REAL,
                    PRIMARY KEY (ticker, date),
                    FOREIGN KEY (ticker) REFERENCES tickers(ticker)
                );
                
                CREATE TABLE IF NOT EXISTS asset_info (
                    ticker TEXT PRIMARY KEY,
                    quote_type TEXT,
                    short_name TEXT,
                    fund_family TEXT,
                    legal_type TEXT,
                    nav_price REAL,
                    total_assets REAL,
                    yield REAL,
                    ytd_return REAL,
                    three_year_return REAL,
                    five_year_return REAL,
                    trailing_pe REAL,
                    trailing_peg_ratio REAL,
                    fifty_two_week_low REAL,
                    fifty_two_week_high REAL,
                    fifty_day_average REAL,
                    two_hundred_day_average REAL,
                    avg_volume REAL,
                    avg_volume_10d REAL,
                    inception_date TIMESTAMP,
                    last_updated TIMESTAMP,
                    FOREIGN KEY (ticker) REFERENCES tickers(ticker)
                );
                
                CREATE TABLE IF NOT EXISTS isin_validations (
                    isin TEXT,
                    ticker TEXT,
                    is_valid BOOLEAN,
                    validation_message TEXT,
                    yf_short_name TEXT,
                    yf_long_name TEXT,
                    last_validated TIMESTAMP,
                    PRIMARY KEY (isin, ticker),
                    FOREIGN KEY (isin) REFERENCES tickers(isin),
                    FOREIGN KEY (ticker) REFERENCES tickers(ticker)
                );
            """)
            conn.commit()

    def update_ticker(self, isin: str, ticker_data: dict):
        """Update ticker information in database."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO tickers 
                (isin, ticker, name, exchange, currency, last_updated)
                VALUES (?, ?, ?, ?, ?, ?)
            """,
                (
                    isin,
                    ticker_data["ticker"],
                    ticker_data.get("name"),
                    ticker_data.get("exchange"),
                    ticker_data.get("currency"),
                    datetime.now(),
                ),
            )
            conn.commit()

    def update_sector(self, ticker_data: dict):
        """Update sector information in database."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO sectors
                (ticker, sector, country, last_updated)
                VALUES (?, ?, ?, ?)
            """,
                (
                    ticker_data["ticker"],
                    ticker_data.get("sector"),
                    ticker_data.get("country"),
                    datetime.now(),
                ),
            )
            conn.commit()

    def update_history(self, ticker: str, history_df: pd.DataFrame):
        """Update history in database."""
        if history_df.empty:
            return

        # Reset index to make date a column
        history_df = history_df.reset_index()

        with self.get_connection() as conn:
            # Convert DataFrame to records
            records = history_df.apply(
                lambda row: (
                    ticker,
                    row["Date"].strftime("%Y-%m-%d"),
                    row["Open"],
                    row["High"],
                    row["Low"],
                    row["Close"],
                    row["Volume"],
                    row["Adj Close"],
                    row["Dividends"],
                    row["Stock Splits"],
                    row["Capital Gains"],
                ),
                axis=1,
            ).tolist()

            cursor = conn.cursor()
            cursor.executemany(
                """
                INSERT OR REPLACE INTO history
                (ticker, date, open, high, low, close, volume, adjClose, dividends, stockSplits, capitalGains)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                records,
            )
            conn.commit()

    def get_cached_ticker(self, isin: str) -> Optional[str]:
        """Get ticker from cache if available."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT ticker 
                FROM isin_ticker_map 
                WHERE isin = ?
            """,
                (isin,),
            )
            result = cursor.fetchone()
            return result[0] if result else None

    def cache_ticker(self, isin: str, ticker: str):
        """Cache ISIN to ticker mapping."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO isin_ticker_map
                (isin, ticker, last_updated)
                VALUES (?, ?, ?)
            """,
                (isin, ticker, datetime.now()),
            )
            conn.commit()

    def get_prices_wide(self, columns: list[str] | str = "close") -> pd.DataFrame:
        """
        Retrieve price data for all tickers in a wide format DataFrame with multi-index columns.

        Args:
            columns: Single column name or list of column names to include
                    (e.g., 'close', ['open', 'close', 'volume'])
                    Valid columns: open, high, low, close, volume, adjClose,
                                 dividends, stockSplits, capitalGains

        Returns:
            pd.DataFrame: DataFrame with dates as index and multi-index columns where:
                         - First level is the ticker
                         - Second level contains the requested price columns
        """
        # Convert single column to list for consistent handling
        if isinstance(columns, str):
            columns = [columns.lower()]
        else:
            columns = [col.lower() for col in columns]

        with self.get_connection() as conn:
            # Build query dynamically based on requested columns
            columns_sql = ", ".join(columns)
            query = f"""
                SELECT date, ticker, {columns_sql}
                FROM history
                ORDER BY date
            """
            # Read directly into a DataFrame
            df = pd.read_sql_query(query, conn, parse_dates=["date"])

            # Pivot the DataFrame to wide format with multi-index columns
            wide_df = df.pivot(index="date", columns="ticker", values=columns)

            return wide_df

    def get_ticker_mapping(self) -> pd.DataFrame:
        """
        Get a mapping DataFrame containing ticker symbols with their corresponding ISIN,
        full name, sector, and country information.

        Returns:
            pd.DataFrame: DataFrame with columns:
                - ticker: The ticker symbol
                - isin: The ISIN code
                - name: Full name of the security
                - exchange: Exchange where the security is traded
                - currency: Trading currency
                - sector: Industry sector of the security
                - country: Country of domicile
        """
        with self.get_connection() as conn:
            query = """
                SELECT t.ticker, t.isin, t.name, t.exchange, t.currency,
                       s.sector, s.country
                FROM tickers t
                LEFT JOIN sectors s ON t.ticker = s.ticker
                ORDER BY t.ticker
            """
            df = pd.read_sql_query(query, conn)
            return df

    def update_asset_info(self, ticker: str, info: dict):
        """Update detailed asset information in database."""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # Convert epoch timestamp to datetime if present
            inception_date = None
            if "fundInceptionDate" in info:
                inception_date = datetime.fromtimestamp(info["fundInceptionDate"])

            cursor.execute(
                """
                INSERT OR REPLACE INTO asset_info (
                    ticker, quote_type, short_name, fund_family, legal_type,
                    nav_price, total_assets, yield, ytd_return,
                    three_year_return, five_year_return,
                    trailing_pe, trailing_peg_ratio,
                    fifty_two_week_low, fifty_two_week_high,
                    fifty_day_average, two_hundred_day_average,
                    avg_volume, avg_volume_10d, inception_date, last_updated
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticker,
                    info.get("quoteType"),
                    info.get("shortName"),
                    info.get("fundFamily"),
                    info.get("legalType"),
                    info.get("navPrice"),
                    info.get("totalAssets"),
                    info.get("yield"),
                    info.get("ytdReturn"),
                    info.get("threeYearAverageReturn"),
                    info.get("fiveYearAverageReturn"),
                    info.get("trailingPE"),
                    info.get("trailingPegRatio"),
                    info.get("fiftyTwoWeekLow"),
                    info.get("fiftyTwoWeekHigh"),
                    info.get("fiftyDayAverage"),
                    info.get("twoHundredDayAverage"),
                    info.get("averageVolume"),
                    info.get("averageVolume10days"),
                    inception_date,
                    datetime.now(),
                ),
            )
            conn.commit()

    def delete_asset(self, identifier: str, is_isin: bool = True) -> dict:
        """
        Delete an asset and all its related data from all tables.

        Args:
            identifier: ISIN or ticker to delete
            is_isin: If True, identifier is an ISIN code; if False, it's a ticker

        Returns:
            dict: Count of rows deleted from each table

        Raises:
            ValueError: If the asset is not found in the database
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # Get the ticker if ISIN provided
            if is_isin:
                cursor.execute(
                    "SELECT ticker FROM tickers WHERE isin = ?", (identifier,)
                )
                result = cursor.fetchone()
                if not result:
                    raise ValueError(f"No asset found with ISIN: {identifier}")
                ticker = result[0]
            else:
                ticker = identifier
                cursor.execute("SELECT isin FROM tickers WHERE ticker = ?", (ticker,))
                result = cursor.fetchone()
                if not result:
                    raise ValueError(f"No asset found with ticker: {identifier}")

            # Delete from all tables
            deletion_counts = {}

            # Delete from history
            cursor.execute("DELETE FROM history WHERE ticker = ?", (ticker,))
            deletion_counts["history"] = cursor.rowcount

            # Delete from asset_info
            cursor.execute("DELETE FROM asset_info WHERE ticker = ?", (ticker,))
            deletion_counts["asset_info"] = cursor.rowcount

            # Delete from sectors
            cursor.execute("DELETE FROM sectors WHERE ticker = ?", (ticker,))
            deletion_counts["sectors"] = cursor.rowcount

            # Delete from isin_ticker_map
            if is_isin:
                cursor.execute(
                    "DELETE FROM isin_ticker_map WHERE isin = ?", (identifier,)
                )
            else:
                cursor.execute(
                    "DELETE FROM isin_ticker_map WHERE ticker = ?", (ticker,)
                )
            deletion_counts["isin_ticker_map"] = cursor.rowcount

            # Delete from tickers
            if is_isin:
                cursor.execute("DELETE FROM tickers WHERE isin = ?", (identifier,))
            else:
                cursor.execute("DELETE FROM tickers WHERE ticker = ?", (ticker,))
            deletion_counts["tickers"] = cursor.rowcount

            conn.commit()
            return deletion_counts

    def get_last_history_date(self, ticker: str) -> Optional[datetime]:
        """
        Get the most recent date in history for a given ticker.
        
        Args:
            ticker: The ticker symbol to check
            
        Returns:
            datetime: The most recent date in history, or None if no history exists
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT MAX(date) 
                FROM history 
                WHERE ticker = ?
                """, 
                (ticker,)
            )
            result = cursor.fetchone()
            if result and result[0]:
                return datetime.strptime(result[0], '%Y-%m-%d')
            return None

    def update_isin_validation(
        self, 
        isin: str, 
        ticker: str, 
        is_valid: bool, 
        message: str,
        yf_short_name: str = None,
        yf_long_name: str = None
    ):
        """Update the validation status for an ISIN-ticker pair."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO isin_validations 
                (isin, ticker, is_valid, validation_message, yf_short_name, yf_long_name, last_validated)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (isin, ticker, is_valid, message, yf_short_name, yf_long_name, datetime.now())
            )
            conn.commit()

    def get_validation_status(self, isin: str = None, ticker: str = None) -> pd.DataFrame:
        """Get validation status for all or specific ISIN-ticker pairs."""
        with self.get_connection() as conn:
            query = """
                SELECT 
                    v.isin,
                    v.ticker,
                    v.is_valid,
                    v.validation_message,
                    v.yf_short_name,
                    v.yf_long_name,
                    v.last_validated,
                    t.name as asset_name
                FROM isin_validations v
                JOIN tickers t ON v.isin = t.isin
            """
            params = []
            
            if isin:
                query += " WHERE v.isin = ?"
                params.append(isin)
            elif ticker:
                query += " WHERE v.ticker = ?"
                params.append(ticker)
                
            query += " ORDER BY v.last_validated DESC"
            
            return pd.read_sql_query(query, conn, params=params)

    def load_isin_mapping(self, mapping_df: pd.DataFrame):
        """
        Load ISIN-Ticker mapping from DataFrame into database.
        
        Args:
            mapping_df: DataFrame with columns [Name, ISIN, RIC, ...other metadata]
        """
        with self.get_connection() as conn:
            # Prepare main mapping data
            main_mapping = mapping_df[['Name', 'ISIN', 'RIC']].copy()
            main_mapping.columns = ['name', 'isin', 'ticker']
            main_mapping['last_updated'] = datetime.now()

            # Prepare metadata
            metadata = mapping_df[[
                'ISIN', 'Lipper Classification Scheme', 'Instrument Type',
                'Domicile', 'Country Registered for Sale', 'Currency',
                'Exchange', 'Exchange iNAV'
            ]].copy()
            metadata.columns = [
                'isin', 'lipper_classification', 'instrument_type',
                'domicile', 'countries_registered', 'currency',
                'exchange', 'exchange_inav'
            ]
            metadata['last_updated'] = datetime.now()

            # Insert data
            main_mapping.to_sql('isin_ticker_mapping', conn, if_exists='replace', index=False)
            metadata.to_sql('isin_metadata', conn, if_exists='replace', index=False)

    def get_isin_mapping_stats(self) -> dict:
        """Get statistics about the ISIN mapping tables."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Get counts
            cursor.execute("SELECT COUNT(*) FROM isin_ticker_mapping")
            mapping_count = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM isin_metadata")
            metadata_count = cursor.fetchone()[0]
            
            # Get last update time
            cursor.execute("SELECT MAX(last_updated) FROM isin_ticker_mapping")
            last_updated = cursor.fetchone()[0]
            
            return {
                'mapping_count': mapping_count,
                'metadata_count': metadata_count,
                'last_updated': last_updated
            }
