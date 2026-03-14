from datetime import datetime
import re
import sqlite3
import pandas as pd
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Optional
import os
import logging

logger = logging.getLogger(__name__)


@dataclass
class DatabaseConfig:
    """Configuration for SQLite database."""

    db_path: str = "moneyfarm.sqlite"


class DatabaseManager:
    """Manages database operations for Yahoo Finance data."""

    def __init__(self, db_path: str):
        """Initialize database manager."""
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
                -- Main ISIN-RIC mapping table
                CREATE TABLE IF NOT EXISTS isin_ric_mapping (
                    isin TEXT PRIMARY KEY,
                    ric TEXT NOT NULL UNIQUE,
                    last_updated TIMESTAMP
                );

                -- History metadata table
                CREATE TABLE IF NOT EXISTS history_metadata (
                    isin TEXT PRIMARY KEY,
                    currency TEXT,
                    symbol TEXT,
                    exchange_name TEXT,
                    full_exchange_name TEXT,
                    instrument_type TEXT,
                    gmt_offset INTEGER,
                    timezone TEXT,
                    exchange_timezone_name TEXT,
                    long_name TEXT,
                    short_name TEXT,
                    sector TEXT,
                    last_updated TIMESTAMP,
                    FOREIGN KEY (isin) REFERENCES isin_ric_mapping(isin)
                        ON DELETE CASCADE
                        ON UPDATE CASCADE
                );

                -- ISIN metadata table
                CREATE TABLE IF NOT EXISTS isin_metadata (
                    isin TEXT PRIMARY KEY,
                    name TEXT,
                    lipper_classification TEXT,
                    instrument_type TEXT,
                    domicile TEXT,
                    countries_registered TEXT,
                    currency TEXT,
                    exchange TEXT,
                    exchange_inav TEXT,
                    last_updated TIMESTAMP,
                    FOREIGN KEY (isin) REFERENCES isin_ric_mapping(isin)
                        ON DELETE CASCADE
                        ON UPDATE CASCADE
                );

                -- Price history table
                CREATE TABLE IF NOT EXISTS history (
                    isin TEXT,
                    date DATE,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume INTEGER,
                    adj_close REAL,
                    dividends REAL,
                    stock_splits REAL,
                    capital_gains REAL,
                    PRIMARY KEY (isin, date),
                    FOREIGN KEY (isin) REFERENCES isin_ric_mapping(isin)
                        ON DELETE CASCADE
                        ON UPDATE CASCADE
                );

                -- Create indexes for better query performance
                CREATE INDEX IF NOT EXISTS idx_history_date ON history(date);
                CREATE INDEX IF NOT EXISTS idx_history_isin_date ON history(isin, date);
                CREATE INDEX IF NOT EXISTS idx_metadata_last_updated ON isin_metadata(last_updated);
            """)
            conn.commit()

    @staticmethod
    def validate_mapping_file(file_path: str) -> tuple[bool, str]:
        """
        Validate the mapping file format.
        
        Args:
            file_path: Path to the CSV file
            
        Returns:
            tuple[bool, str]: (is_valid, message)
        """
        try:
            if not os.path.exists(file_path):
                return False, f"File not found: {file_path}"
                
            # More robust CSV reading
            df = pd.read_json(file_path)
            
            # Check required columns
            required_columns = {'ISIN', 'RIC'}
            missing_columns = required_columns - set(df.columns)
            
            if missing_columns:
                return False, f"Missing required columns: {missing_columns}"
                
            # Check for empty values in required columns
            for col in required_columns:
                if df[col].isna().any():
                    return False, f"Column {col} contains empty values"
                    
            # Check for duplicates in ISIN (primary key)
            if df['ISIN'].duplicated().any():
                return False, f"Duplicate ISIN values found: {df['ISIN'].value_counts().head(20)}"
                
            return True, f"Valid mapping file with {len(df)} entries"
            
        except Exception as e:
            return False, f"Error validating file: {str(e)}\nTry checking the CSV file for inconsistent delimiters or unescaped commas"

    def load_isin_mapping(self, file_path: str) -> tuple[bool, str]:
        """
        Load ISIN-RIC mapping from CSV file.
        
        Args:
            file_path: Path to the CSV file
            
        Returns:
            tuple[bool, str]: (success, message)
        """
        try:
            # Validate file first
            is_valid, message = self.validate_mapping_file(file_path)
            if not is_valid:
                return False, message
            
            # Read and process the file
            df = pd.read_json(file_path)
            
            with self.get_connection() as conn:
                # Create simple ISIN-RIC mapping
                mapping_df = df[['ISIN', 'RIC']].copy()
                mapping_df.columns = ['isin', 'ric']
                
                # Create metadata DataFrame with all other columns
                metadata_cols = [col for col in df.columns if col not in ['RIC']]
                metadata_df = df[metadata_cols].copy()
                metadata_df.columns = [col.lower().replace(' ', '_') for col in metadata_df.columns]
                metadata_df['last_updated'] = datetime.now()
                
                # Insert data using pandas to_sql
                mapping_df.to_sql('isin_ric_mapping', conn, if_exists='replace', index=False)
                metadata_df.to_sql('isin_metadata', conn, if_exists='replace', index=False)
                
                conn.commit()
                
            return True, f"Successfully loaded {len(df)} mappings"
            
        except Exception as e:
            raise e
            return False, f"Error loading mapping: {str(e)}"

    def get_ric_from_isin(self, isin: str) -> Optional[str]:
        """Get RIC for a given ISIN."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT ric FROM isin_ric_mapping WHERE isin = ?",
                (isin,)
            )
            result = cursor.fetchone()
            return result[0] if result else None

    def get_metadata_for_isin(self, isin: str) -> Optional[dict]:
        """Get all metadata for a given ISIN."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT m.*, r.ric 
                FROM isin_metadata m 
                JOIN isin_ric_mapping r ON m.isin = r.isin 
                WHERE m.isin = ?
                """,
                (isin,)
            )
            columns = [description[0] for description in cursor.description]
            result = cursor.fetchone()
            
            if result:
                return dict(zip(columns, result))
            return None

    def get_mapping_stats(self) -> dict:
        """Get statistics about the mapping tables."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM isin_ric_mapping")
            mapping_count = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM isin_metadata")
            metadata_count = cursor.fetchone()[0]
            
            cursor.execute("SELECT MAX(last_updated) FROM isin_metadata")
            last_updated = cursor.fetchone()[0]
            
            return {
                'mapping_count': mapping_count,
                'metadata_count': metadata_count,
                'last_updated': last_updated
            }


    def update_history(self, isin: str, history_df: pd.DataFrame):
        """Update price history in database."""
        if history_df.empty:
            return

        # Reset index to make date a column
        history_df = history_df.reset_index()

        with self.get_connection() as conn:
            # Convert DataFrame to records
            records = history_df.apply(
                lambda row: (
                    isin,
                    row["Date"].strftime("%Y-%m-%d"),
                    row["Open"],
                    row["High"],
                    row["Low"],
                    row["Close"],
                    row["Volume"],
                    row["Adj Close"],
                    row["Dividends"],
                    row["Stock Splits"],
                    row.get("Capital Gains", 0),  # Default to 0 if not present
                ),
                axis=1,
            ).tolist()

            cursor = conn.cursor()
            cursor.executemany(
                """
                INSERT OR REPLACE INTO history
                (isin, date, open, high, low, close, volume, adj_close, 
                 dividends, stock_splits, capital_gains)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                records,
            )
            conn.commit()

    def get_cached_ric(self, isin: str) -> Optional[str]:
        """Get ric from cache if available."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT ric 
                FROM isin_ric_mapping 
                WHERE isin = ?
            """,
                (isin,),
            )
            result = cursor.fetchone()
            return result[0] if result else None

    def cache_ric(self, isin: str, ric: str):
        """Cache ISIN to ric mapping."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            # Table may have only (isin, ric) if created via load_isin_mapping
            cursor.execute(
                "INSERT OR REPLACE INTO isin_ric_mapping (isin, ric) VALUES (?, ?)",
                (isin, ric),
            )
            conn.commit()

    def get_prices_wide(self, columns: list[str] | str = "close") -> pd.DataFrame:
        """
        Retrieve price data for all RIC in a wide format DataFrame with multi-index columns.

        Args:
            columns: Single column name or list of column names to include
                    (e.g., 'close', ['open', 'close', 'volume'])
                    Valid columns: open, high, low, close, volume, adjClose,
                                 dividends, stockSplits, capitalGains

        Returns:
            pd.DataFrame: DataFrame with dates as index and multi-index columns where:
                         - First level is the RIC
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
                SELECT date, isin, {columns_sql}
                FROM history
                ORDER BY date
            """
            # Read directly into a DataFrame
            df = pd.read_sql_query(query, conn, parse_dates=["date"])

            # Pivot the DataFrame to wide format with multi-index columns
            wide_df = df.pivot(index="date", columns="isin", values=columns)

            return wide_df

    def get_existing_isin(self) -> tuple[list[str],str]:
        with self.get_connection() as conn:
            query = f"""
            SELECT DISTINCT(isin) as isin FROM history
            """
            df = pd.read_sql_query(query, conn)
            return df["isin"].tolist(), "existing isins"


    def get_last_history_date(self, isin: str) -> Optional[datetime]:
        """
        Get the most recent date in history for a given isin.
        
        Args:
            isin: The isin symbol to check
            
        Returns:
            datetime: The most recent date in history, or None if no history exists
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT MAX(date) 
                FROM history 
                WHERE isin = ?
                """, 
                (isin,)
            )
            result = cursor.fetchone()
            if result and result[0]:
                return datetime.strptime(result[0], '%Y-%m-%d')
            return None

    def update_isin_validation(
        self, 
        isin: str, 
        ric: str, 
        is_valid: bool, 
        message: str,
        yf_short_name: str = None,
        yf_long_name: str = None
    ):
        """Update the validation status for an ISIN-ric pair."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO isin_validations 
                (isin, ric, is_valid, validation_message, yf_short_name, yf_long_name, last_validated)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (isin, ric, is_valid, message, yf_short_name, yf_long_name, datetime.now())
            )
            conn.commit()

    def update_history_metadata(self, isin: str, metadata: dict, sector: Optional[str] = None):
        """
        Update history metadata for a given ISIN.
        
        Args:
            isin: ISIN code
            metadata: Dictionary containing history metadata from yfinance
            sector: Optional sector information from ticker.info
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO history_metadata (
                    isin,
                    currency,
                    symbol,
                    exchange_name,
                    full_exchange_name,
                    instrument_type,
                    gmt_offset,
                    timezone,
                    exchange_timezone_name,
                    long_name,
                    short_name,
                    sector,
                    last_updated
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                isin,
                metadata.get('currency'),
                metadata.get('symbol'),
                metadata.get('exchangeName'),
                metadata.get('fullExchangeName'),
                metadata.get('instrumentType'),
                metadata.get('gmtoffset'),
                metadata.get('timezone'),
                metadata.get('exchangeTimezoneName'),
                metadata.get('longName'),
                metadata.get('shortName'),
                sector,
                datetime.now()
            ))
            conn.commit()

    def get_history_metadata(self, isin: str) -> Optional[dict]:
        """
        Get history metadata for a given ISIN.
        
        Args:
            isin: ISIN code
        
        Returns:
            dict: History metadata if found, None otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM history_metadata WHERE isin = ?",
                (isin,)
            )
            columns = [description[0] for description in cursor.description]
            result = cursor.fetchone()
            
            if result:
                return dict(zip(columns, result))
            return None

    def get_isin_mapping_with_metadata(self) -> pd.DataFrame:
        """
        Get a DataFrame containing ISIN-RIC mapping joined with metadata.
        
        Returns:
            pd.DataFrame: Combined mapping and metadata information, indexed by ISIN
        """
        with self.get_connection() as conn:
            query = """
            SELECT 
                m.isin,
                m.ric,
                meta.currency,
                meta.symbol,
                meta.exchange_name,
                meta.full_exchange_name,
                meta.instrument_type,
                meta.gmt_offset,
                meta.timezone,
                meta.exchange_timezone_name,
                meta.long_name,
                meta.short_name,
                meta.sector,
                meta.last_updated as metadata_updated
            FROM isin_ric_mapping m
            LEFT JOIN history_metadata meta ON m.isin = meta.isin
            """
            
            try:
                df = pd.read_sql_query(
                    query, 
                    conn,
                    index_col='isin',
                    parse_dates=['mapping_updated', 'metadata_updated']
                )
                
                return df.sort_index()
                
            except Exception as e:
                logger.error(f"Error getting mapping with metadata: {e}")
                raise ValueError(f"Failed to retrieve mapping data: {str(e)}")

    def _get_assets_df(self, isins: list[str] | None = None) -> pd.DataFrame:
        """Base DataFrame: isin_ric_mapping joined with history_metadata."""
        with self.get_connection() as conn:
            query = """
            SELECT
                m.isin,
                m.ric,
                hm.currency,
                hm.symbol,
                hm.exchange_name,
                hm.full_exchange_name,
                hm.instrument_type,
                hm.long_name,
                hm.short_name,
                hm.sector
            FROM isin_ric_mapping m
            LEFT JOIN history_metadata hm ON m.isin = hm.isin
            """
            if isins:
                placeholders = ",".join("?" * len(isins))
                query += f" WHERE m.isin IN ({placeholders})"
                df = pd.read_sql_query(query, conn, params=isins, index_col="isin")
            else:
                df = pd.read_sql_query(query, conn, index_col="isin")
        return df.sort_index()

    @staticmethod
    def _searchable_string(row: pd.Series) -> str:
        """Concatenate isin, ric and all metadata into one searchable string."""
        parts = [str(row.name), str(row.get("ric", ""))]
        for v in row:
            if pd.notna(v) and str(v).strip():
                parts.append(str(v))
        return " ".join(parts)

    def filter_assets(
        self,
        *,
        pattern: str | None = None,
        sector: str | None = None,
        currency: str | None = None,
        exchange: str | None = None,
        instrument_type: str | None = None,
    ) -> pd.DataFrame:
        """
        Filter assets by one or more criteria (AND logic).
        All arguments are optional; omit to skip that filter.

        Args:
            pattern: Regex on isin + ric + all metadata (case-insensitive).
            sector: Exact match on sector (case-insensitive).
            currency: Exact match on currency (case-insensitive).
            exchange: Substring/regex on exchange_name or full_exchange_name.
            instrument_type: Exact match on instrument_type (case-insensitive).

        Returns:
            pd.DataFrame: Matching rows, indexed by ISIN.
        """
        df = self._get_assets_df()
        if df.empty:
            return df

        if pattern is not None:
            try:
                compiled = re.compile(pattern, re.IGNORECASE)
            except re.error as e:
                raise ValueError(f"Invalid regex pattern: {e}") from e
            mask = df.apply(
                lambda row: bool(compiled.search(self._searchable_string(row))),
                axis=1,
            )
            df = df.loc[mask]

        if sector is not None and not df.empty:
            df = df[df["sector"].fillna("").str.lower() == sector.lower()]

        if currency is not None and not df.empty:
            df = df[df["currency"].fillna("").str.lower() == currency.lower()]

        if exchange is not None and not df.empty:
            try:
                compiled = re.compile(exchange, re.IGNORECASE)
            except re.error as e:
                raise ValueError(f"Invalid exchange regex: {e}") from e
            ex_cols = ["exchange_name", "full_exchange_name"]
            match = pd.Series(False, index=df.index)
            for col in ex_cols:
                if col in df.columns:
                    match |= df[col].fillna("").str.contains(compiled, regex=True)
            df = df.loc[match]

        if instrument_type is not None and not df.empty:
            df = df[
                df["instrument_type"].fillna("").str.lower()
                == instrument_type.lower()
            ]

        return df.sort_index()

    def filter_assets_by_pattern(self, pattern: str) -> pd.DataFrame:
        """
        Filter ISINs and metadata by a regex pattern applied to isin, ric,
        and all metadata (concatenated into a single string).

        Args:
            pattern: Regex pattern to match (e.g. r"semiconductors", r"tech").

        Returns:
            pd.DataFrame: Rows that match. Same as filter_assets(pattern=pattern).
        """
        return self.filter_assets(pattern=pattern)

    def list_sectors(self) -> list[str]:
        """Distinct sector values (sorted), for discovery/autocomplete."""
        with self.get_connection() as conn:
            df = pd.read_sql_query(
                "SELECT DISTINCT sector FROM history_metadata WHERE sector IS NOT NULL AND sector != '' ORDER BY sector",
                conn,
            )
        return df["sector"].tolist()

    def list_currencies(self) -> list[str]:
        """Distinct currency values (sorted), for discovery/autocomplete."""
        with self.get_connection() as conn:
            df = pd.read_sql_query(
                "SELECT DISTINCT currency FROM history_metadata WHERE currency IS NOT NULL AND currency != '' ORDER BY currency",
                conn,
            )
        return df["currency"].tolist()

    def list_exchanges(self) -> list[str]:
        """Distinct full_exchange_name values (sorted), for discovery/autocomplete."""
        with self.get_connection() as conn:
            df = pd.read_sql_query(
                """SELECT DISTINCT full_exchange_name FROM history_metadata
                   WHERE full_exchange_name IS NOT NULL AND full_exchange_name != ''
                   ORDER BY full_exchange_name""",
                conn,
            )
        return df["full_exchange_name"].tolist()

    def list_instrument_types(self) -> list[str]:
        """Distinct instrument_type values (sorted), for discovery/autocomplete."""
        with self.get_connection() as conn:
            df = pd.read_sql_query(
                """SELECT DISTINCT instrument_type FROM history_metadata
                   WHERE instrument_type IS NOT NULL AND instrument_type != ''
                   ORDER BY instrument_type""",
                conn,
            )
        return df["instrument_type"].tolist()

    def get_assets_by_isins(self, isins: list[str]) -> pd.DataFrame:
        """Return metadata DataFrame for the given ISINs only."""
        if not isins:
            return pd.DataFrame()
        return self._get_assets_df(isins=isins)

    def filter_assets_with_history(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """
        Return assets that have at least one history row in the given date range.
        Dates in YYYY-MM-DD format. Omit both to include all assets with any history.
        """
        with self.get_connection() as conn:
            conditions = []
            params: list[str] = []
            if start_date:
                conditions.append("date >= ?")
                params.append(start_date)
            if end_date:
                conditions.append("date <= ?")
                params.append(end_date)
            where = " WHERE " + " AND ".join(conditions) if conditions else ""
            query = f"SELECT DISTINCT isin FROM history{where}"
            df_isins = pd.read_sql_query(
                query, conn, params=params if params else None
            )
        isins = df_isins["isin"].tolist()
        if not isins:
            return pd.DataFrame()
        return self._get_assets_df(isins=isins)
