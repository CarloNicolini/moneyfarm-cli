"""History manager and data provider orchestration."""

from datetime import datetime
from typing import TYPE_CHECKING, Optional

from .database import DatabaseManager

if TYPE_CHECKING:
    from .data_providers.base import DataProvider


class HistoryManager:
    """Orchestrates fetching (via a DataProvider) and persisting history to the DB."""

    def __init__(self, db_manager: DatabaseManager, provider: "DataProvider"):
        self.db_manager = db_manager
        self.provider = provider

    def update_isin_data(
        self,
        isin: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> int:
        """
        Update history and optional metadata for an ISIN.
        Uses ISIN–RIC mapping from DB and the configured data provider.
        """
        ric = self.db_manager.get_ric_from_isin(isin)
        if not ric:
            raise ValueError(f"No RIC mapping found for ISIN: {isin}")

        meta = self.provider.get_metadata(ric)
        if meta is not None:
            existing = self.db_manager.get_history_metadata(isin)
            if not existing:
                sector = meta.get("_sector")
                meta_for_db = {k: v for k, v in meta.items() if k != "_sector"}
                self.db_manager.update_history_metadata(isin, meta_for_db, sector)

        history = self.provider.get_history(ric, start_date, end_date)
        if history.empty:
            return 0
        self.db_manager.update_history(isin, history)
        return len(history)


class YahooFinanceManager:
    """Backward-compatible wrapper: HistoryManager with YahooDataProvider."""

    def __init__(self, db_manager: DatabaseManager):
        from .data_providers import YahooDataProvider

        self._manager = HistoryManager(db_manager, YahooDataProvider())
        self.db_manager = db_manager

    def get_ric_from_isin(self, isin: str) -> Optional[str]:
        """Get RIC for ISIN from mapping table."""
        return self.db_manager.get_ric_from_isin(isin)

    def update_isin_data(
        self,
        isin: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> int:
        """Delegate to HistoryManager."""
        return self._manager.update_isin_data(isin, start_date, end_date)
