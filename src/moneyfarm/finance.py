import logging
import yfinance as yf
from typing import Optional
import typer
from .database import DatabaseManager
from datetime import datetime
import investpy

import pandas as pd

logger = logging.getLogger(__name__)


class YahooFinanceManager:
    """Manages Yahoo Finance data collection and database updates."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        browser_path: str = "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    ):
        """Initialize manager with database connection."""
        self.db_manager = db_manager
        self.browser_path = browser_path
        # Cache the ETF dataframe
        try:
            self._etf_df = investpy.etfs.etfs_as_df()
        except Exception as e:
            logger.warning(f"Could not load investpy ETF database: {e}")
            self._etf_df = pd.DataFrame()

    def get_ric_from_isin(self, isin: str) -> Optional[str]:
        """
        Get ticker for ISIN from the mapping table.
        
        Args:
            isin: ISIN code to look up
            
        Returns:
            str: Corresponding ticker/RIC if found, None otherwise
        """
        with self.db_manager.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT ric FROM isin_ric_mapping WHERE isin = ?",
                (isin,)
            )
            result = cursor.fetchone()
            
            if result:
                return result[0]
            else:
                raise ValueError(f"No RIC mapping found for ISIN: {isin}")

    def update_isin_data(self, isin: str, start_date: Optional[datetime] = None, end_date: Optional[datetime] = None):
        """
        Update data for a given ISIN.
        If no dates are specified, fetches the complete history ("max" period).
        """
        try:
            # Get RIC from mapping
            ric = self.db_manager.get_ric_from_isin(isin)
            if not ric:
                raise ValueError(f"No RIC mapping found for ISIN: {isin}")

            # Get ticker data
            ticker = yf.Ticker(ric)
            
            # Get history metadata and update if not exists
            existing_metadata = self.db_manager.get_history_metadata(isin)
            if not existing_metadata:
                history_metadata = ticker.history_metadata
                if history_metadata:
                    # Get sector information from ticker.info
                    try:
                        ticker_info = ticker.info
                        sector = ticker_info.get('sector')
                    except Exception as e:
                        logger.warning(f"Could not fetch sector info for {isin}: {e}")
                        sector = None
                    
                    self.db_manager.update_history_metadata(isin, history_metadata, sector)
            
            # Get and update price history
            if start_date is None and end_date is None:
                history = ticker.history(period='max', auto_adjust=False)
            else:
                history = ticker.history(
                    start=start_date,
                    end=end_date,
                    auto_adjust=False
                )
            
            if not history.empty:
                self.db_manager.update_history(isin, history)
                return len(history)
            return 0
                
        except Exception as e:
            raise Exception(f"Error updating data for ISIN {isin}: {str(e)}")

    def __del__(self):
        """Cleanup resources."""
        pass  # No need for cleanup as we're not using Selenium anymore
