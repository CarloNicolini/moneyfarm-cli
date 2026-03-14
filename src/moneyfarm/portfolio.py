from typing import Optional
from datetime import datetime
import pandas as pd
from skfolio import Portfolio
from rich.console import Console
from rich.table import Table
from rich import box
from rich.panel import Panel

from .database import DatabaseManager

class PortfolioAnalyzer:
    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        
    def get_asset_prices(
        self, 
        isin: str, 
        start_date: Optional[datetime] = None, 
        end_date: Optional[datetime] = None
    ) -> pd.DataFrame:
        """
        Get asset returns for a given ISIN and date range.
        """
        if isinstance(isin,str):
            isin = tuple([isin])
        if isinstance(isin,list):
            isin = tuple(set(isin))

        with self.db_manager.get_connection() as conn:
            date_filter = ""
            if start_date is not None:
                date_filter += "AND date >= {start_date}"
            if end_date is not None:
                date_filter += "AND date <= {end_date}"

            query = f"""
            SELECT date, isin, close
            FROM history
            WHERE isin IN {isin}
            {date_filter}
            ORDER BY date
            """
            df_close_prices = pd.read_sql_query(
                query,
                conn,
                parse_dates=['date'],
                index_col='date'
            )
            df_close_prices = df_close_prices.pivot_table(values="close",index="date",columns="isin")
            
        if df_close_prices.empty:
            raise ValueError("No price history found for these ISINs")
            
        if df_close_prices.empty:
            raise ValueError("No data available for the specified date range")
            
        # Calculate returns
        return df_close_prices
        

    def get_asset_returns(
            self, 
            isin: str, 
            start_date: Optional[datetime] = None, 
            end_date: Optional[datetime] = None
        ) -> pd.DataFrame:
            return self.get_asset_prices(isin,start_date,end_date).pct_change(fill_method=None).dropna()

    def create_asset_info_panel(self, metadata: dict) -> Panel:
        """Create panel with asset information."""
        info_table = Table(show_header=False, box=box.ROUNDED)
        info_table.add_column("Field", style="cyan")
        info_table.add_column("Value", style="white")
        
        info_table.add_row("Name", metadata.get('short_name', 'N/A'))
        info_table.add_row("Exchange", metadata.get('exchange_name', 'N/A'))
        info_table.add_row("Currency", metadata.get('currency', 'N/A'))
        if metadata.get('sector'):
            info_table.add_row("Sector", metadata['sector'])
        
        return Panel(info_table, title="Asset Information", border_style="cyan")

    def create_date_range_panel(self, returns: pd.DataFrame) -> Panel:
        """Create panel with date range information."""
        date_table = Table(show_header=False, box=box.ROUNDED)
        date_table.add_column("Field", style="cyan")
        date_table.add_column("Value", style="white")
        date_table.add_row("Start Date", returns.index[0].strftime('%Y-%m-%d'))
        date_table.add_row("End Date", returns.index[-1].strftime('%Y-%m-%d'))
        date_table.add_row("Trading Days", str(len(returns)))
        
        return Panel(date_table, title="Analysis Period", border_style="cyan")

    def create_metrics_panel(self, portfolio: Portfolio) -> Panel:
        """Create panel with performance metrics."""
        summary = portfolio.summary()
        
        stats_table = Table(show_header=False, box=box.ROUNDED)
        stats_table.add_column("Metric", style="cyan")
        stats_table.add_column("Value", style="green")
        
        
        for metric, format_str in summary.to_dict().items():
            value = summary.loc[metric]
            formatted_value = format_str.format(value)
            stats_table.add_row(metric, formatted_value)
                
        return Panel(stats_table, title="Performance Metrics", border_style="cyan")

    def analyze_asset(
        self, 
        isin: str, 
        start_date: Optional[datetime] = None, 
        end_date: Optional[datetime] = None
    ) -> tuple[Panel, Panel, Panel]:
        """
        Analyze a single asset's performance.
        
        Returns:
            tuple[Panel, Panel, Panel]: Asset info, date range, and metrics panels
        """
        # Get metadata
        metadata = self.db_manager.get_history_metadata(isin)
        if not metadata:
            raise ValueError(f"No metadata found for ISIN: {isin}")
            
        # Get returns
        returns = self.get_asset_prices(isin, start_date, end_date)
        
        # Create portfolio
        portfolio = Portfolio(X=returns, weights=[1.0])
        
        # Create panels
        info_panel = self.create_asset_info_panel(metadata)
        date_panel = self.create_date_range_panel(returns)
        metrics_panel = self.create_metrics_panel(portfolio)
        
        return info_panel, date_panel, metrics_panel 
    
    def get_current_shares_series(self, portfolio_id: str) -> pd.Series:
        """
        Retrieve current number of shares for each ISIN in the portfolio.
        """
        with self.db_manager.get_connection() as conn:
            query = """
            SELECT isin, shares
            FROM portfolios
            WHERE portfolio_id = ?
            """
            shares_series = pd.read_sql_query(query, conn, params=(portfolio_id,))
            shares_series = shares_series.groupby("isin")["shares"].sum()
        
        if shares_series.empty:
            raise ValueError("No shares found for this portfolio ID")
        
        return shares_series
    
    def get_latest_prices(self, isins: list) -> pd.DataFrame:
        """Fetch the latest available prices for the given ISINs."""
        with self.db_manager.get_connection() as conn:
            query = """
            SELECT isin, close
            FROM history
            WHERE isin IN ({})
            AND date = (SELECT MAX(date) FROM history WHERE isin = history.isin)
            """.format(','.join('?' for _ in isins))
            df = pd.read_sql_query(query, conn, params=isins)
        
        if df.empty:
            raise ValueError("No latest prices found for the given ISINs")
        return df


    def prepare_allocation_data(self, portfolio_id: str, start_date=None, end_date=None) -> pd.DataFrame:
        """
        Prepare data for cash allocation
        """
        shares_series = self.get_current_shares_series(portfolio_id)
        prices_df = self.get_asset_prices(isin=shares_series.index.to_list(),start_date=start_date,end_date=end_date)
        if shares_series.shape[0] != prices_df.shape[1]:
            raise ValueError("Inconsistent data")
        return shares_series, prices_df