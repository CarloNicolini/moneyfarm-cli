import logging
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
import yfinance as yf
import elemental
import time
from urllib.parse import urlparse
from typing import Optional, Tuple
import typer
from .database import DatabaseManager
from datetime import datetime
import investpy
from thefuzz import fuzz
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
        self.driver = None
        # Cache the ETF dataframe
        try:
            self._etf_df = investpy.etfs.etfs_as_df()
        except Exception as e:
            logger.warning(f"Could not load investpy ETF database: {e}")
            self._etf_df = pd.DataFrame()

    def _init_scraper(self):
        """Initialize web scraper if needed."""
        if self.driver is None:
            options = webdriver.ChromeOptions()
            options.binary_location = self.browser_path
            self.driver = webdriver.Chrome(options=options, keep_alive=True)

    def get_ticker_from_isin(self, isin: str) -> Optional[str]:
        """Get ticker symbol from ISIN code using Yahoo Finance."""
        self._init_scraper()
        typer.echo(f"🔍 Searching Yahoo Finance for ISIN: {isin}")
        try:
            browser = elemental.Browser(selenium_webdriver=self.driver, headless=False)
            browser.visit("https://finance.yahoo.com/lookup")

            RejectAll = self.driver.find_element(
                By.XPATH, '//button[@class="btn secondary reject-all"]'
            )
            action = ActionChains(self.driver)
            action.click(on_element=RejectAll)
            action.perform()
            time.sleep(5)

            browser.get_input(id="ybar-sbq").fill(isin)
            browser.get_button(type="submit").click()
            time.sleep(4)

            url = browser.url
            if not url:
                return None

            parsed_url = urlparse(url)
            path_parts = parsed_url.path.split("/")
            if len(path_parts) >= 3:
                ticker = path_parts[-2]
                typer.echo(f"✅ Found ticker: {ticker}")
                if ticker != "lookup":
                    return ticker
            return None

        except Exception as e:
            typer.echo(f"❌ Error finding ticker for ISIN {isin}: {str(e)}", err=True)
            return None

    def validate_isin_ticker_pair(self, isin: str, ticker: str) -> tuple[bool, str]:
        """
        Validates whether the given ISIN matches the ticker using multiple sources:
        1. Yahoo Finance ISIN check
        2. Investpy ETF database name similarity check
        
        Parameters:
            isin (str): The ISIN to validate
            ticker (str): The ticker to validate
        
        Returns:
            bool: True if validation passes
            str: Validation message
        """
        try:
            # First check: Yahoo Finance ISIN validation
            yf_ticker = yf.Ticker(ticker)
            yf_info = yf_ticker.info
            
            ticker_isin = yf_info.get('isin', None)
            ticker_name = yf_info.get('shortName', None)
            
            if ticker_isin is None:
                # If YF doesn't provide ISIN, try investpy validation
                return self._validate_with_investpy(isin, ticker, ticker_name)
            
            # If YF provides ISIN, check both sources
            yf_valid = ticker_isin == isin
            
            # Also check investpy for additional validation
            investpy_valid, investpy_msg = self._validate_with_investpy(isin, ticker, ticker_name)
            
            if yf_valid and investpy_valid:
                return True, f"Validation successful: Both Yahoo Finance and Investpy confirm ISIN '{isin}' for ticker '{ticker}'."
            elif yf_valid:
                return True, f"Validation partially successful: Yahoo Finance confirms ISIN, but {investpy_msg}"
            else:
                return False, f"Validation failed: YF ISIN '{ticker_isin}' does not match '{isin}'. {investpy_msg}"
            
        except Exception as e:
            return False, f"Error during validation: {str(e)}"

    def _validate_with_investpy(self, isin: str, ticker: str, ticker_name: Optional[str]) -> Tuple[bool, str]:
        """
        Validates ISIN-ticker pair using investpy ETF database and name similarity.
        
        Returns:
            Tuple[bool, str]: (is_valid, message)
        """
        if self._etf_df.empty:
            return False, "Investpy ETF database not available."
        
        # Find ETF in investpy database
        etf_match = self._etf_df[self._etf_df['isin'] == isin]
        
        if etf_match.empty:
            return False, "ISIN not found in Investpy ETF database."
        
        if not ticker_name:
            return False, "No ticker name available for comparison."
        
        # Get the best name match from potential matches
        best_ratio = 0
        best_match = None
        
        for _, row in etf_match.iterrows():
            # Compare with both name and full_name
            name_ratio = fuzz.ratio(ticker_name.lower(), row['name'].lower())
            full_name_ratio = fuzz.ratio(ticker_name.lower(), row['full_name'].lower())
            
            max_ratio = max(name_ratio, full_name_ratio)
            if max_ratio > best_ratio:
                best_ratio = max_ratio
                best_match = row
        
        # Define threshold for name similarity
        SIMILARITY_THRESHOLD = 80
        
        if best_ratio >= SIMILARITY_THRESHOLD:
            return True, (f"Name similarity: {best_ratio}% match with "
                        f"Investpy entry '{best_match['name']}'")
        else:
            return False, (f"Low name similarity ({best_ratio}%) with "
                         f"Investpy entry '{best_match['name'] if best_match else 'N/A'}'")

    def update_isin_data(self, isin: str, start_date: Optional[datetime] = None, end_date: Optional[datetime] = None):
        """
        Update all data for a given ISIN.
        
        Args:
            isin: ISIN code to update
            start_date: Optional start date for history
            end_date: Optional end date for history
        """
        typer.echo(f"\n📊 Processing ISIN: {isin}")

        ticker = self.db_manager.get_cached_ticker(isin)
        if ticker:
            typer.echo(f"📎 Found cached ticker: {ticker}")
        else:
            typer.echo("🔍 No cached ticker found, searching Yahoo Finance...")
            ticker = self.get_ticker_from_isin(isin)
            if ticker:
                # Validate using both YF and Investpy
                is_valid, message = self.validate_isin_ticker_pair(isin, ticker)
                self.db_manager.update_isin_validation(isin, ticker, is_valid, message)
                
                if not is_valid:
                    typer.echo(f"⚠️ Warning: {message}", err=True)
                    if not typer.confirm("Do you want to continue with this ticker?"):
                        return
                
                self.db_manager.cache_ticker(isin, ticker)
            else:
                typer.echo(f"❌ Could not find ticker for ISIN: {isin}", err=True)
                return

        try:
            typer.echo(f"📥 Fetching data from Yahoo Finance for {ticker}...")
            yf_ticker = yf.Ticker(ticker)
            info = yf_ticker.info

            # Update asset info
            self.db_manager.update_asset_info(ticker, info)

            # Get the last available date in the database
            last_date = self.db_manager.get_last_history_date(ticker)
            
            # Determine the date range for history download
            effective_start = start_date
            if last_date and not start_date:
                effective_start = last_date
                typer.echo(f"📅 Found existing data up to {last_date.date()}, updating from there")
            
            effective_end = end_date or datetime.now()
            
            if effective_start and effective_start >= effective_end:
                typer.echo("✅ Data is already up to date!")
                return

            # Download history for the specified period
            period_str = "max" if not effective_start else None
            typer.echo(f"📈 Downloading history from {effective_start.date() if effective_start else 'beginning'} to {effective_end.date()}")
            
            history = yf_ticker.history(
                period=period_str,
                start=effective_start,
                end=effective_end
            ).reindex(columns=[
                "Open", "High", "Low", "Close", "Adj Close",
                "Volume", "Dividends", "Stock Splits", "Capital Gains"
            ])

            if history.empty:
                typer.echo("⚠️ No new data available for the specified period")
                return

            ticker_data = {
                "ticker": ticker,
                "name": info.get("longName"),
                "exchange": info.get("exchange"),
                "currency": info.get("currency"),
                "sector": info.get("sector"),
                "country": info.get("country"),
            }

            typer.echo("💾 Updating database...")
            self.db_manager.update_ticker(isin=isin, ticker_data=ticker_data)
            self.db_manager.update_sector(ticker_data=ticker_data)
            self.db_manager.update_history(ticker=ticker, history_df=history)

            typer.echo(f"✅ Successfully updated all data for {info.get('longName', ticker)}")

        except Exception as e:
            typer.echo(f"❌ Error updating data for ISIN {isin}: {str(e)}", err=True)

    def __del__(self):
        """Cleanup resources."""
        if self.driver:
            self.driver.quit()
