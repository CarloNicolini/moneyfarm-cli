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
        
    def get_asset_returns(
        self, 
        isin: str, 
        start_date: Optional[datetime] = None, 
        end_date: Optional[datetime] = None
    ) -> pd.DataFrame:
        """Get asset returns for a given ISIN and date range."""
        with self.db_manager.get_connection() as conn:
            query = """
            SELECT date, close
            FROM history
            WHERE isin = ?
            ORDER BY date
            """
            
            df = pd.read_sql_query(
                query,
                conn,
                params=(isin,),
                parse_dates=['date'],
                index_col='date'
            )
            
        if df.empty:
            raise ValueError("No price history found for this ISIN")
            
        # Apply date filters if specified
        if start_date:
            df = df[df.index >= start_date]
        if end_date:
            df = df[df.index <= end_date]
            
        if df.empty:
            raise ValueError("No data available for the specified date range")
            
        # Calculate returns
        returns = df.pct_change().dropna()
        return returns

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
        returns = self.get_asset_returns(isin, start_date, end_date)
        
        # Create portfolio
        portfolio = Portfolio(X=returns, weights=[1.0])
        
        # Create panels
        info_panel = self.create_asset_info_panel(metadata)
        date_panel = self.create_date_range_panel(returns)
        metrics_panel = self.create_metrics_panel(portfolio)
        
        return info_panel, date_panel, metrics_panel 