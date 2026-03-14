import uuid
from datetime import datetime

import pandas as pd
import typer
from rich import box
from rich.console import Console
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeRemainingColumn,
)
from rich.table import Table

from .cli_utils import parse_isin_input, validate_isins
from .database import DatabaseManager
from .finance import HistoryManager
from .data_providers import YahooDataProvider, LSEGDataProvider
from .portfolio import PortfolioAnalyzer
from .combinatorial import allocate_cash

# Create the app instance
app = typer.Typer(no_args_is_help=True)

# the default mapping file is obtained exporting from LSEG Workspace
# the data for each Exchange into Excel format, then concatenating them
# and finally saving them in JSON format with orient="records"
DEFAULT_MAPPING_FILE = "data/moneyfarm_etfs_isin_to_ric.json"


@app.command()
def init_database(
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
    mapping_file: str = typer.Option(
        DEFAULT_MAPPING_FILE, help="Path to ISIN-RIC mapping CSV file"
    ),
    force: bool = typer.Option(
        False, "--force", "-f", help="Force reinitialization of mapping tables"
    ),
):
    """Initialize or update the database with ISIN-RIC mapping."""
    console = Console()

    try:
        db_manager = DatabaseManager(db_path)

        # Check if tables already have data
        stats = db_manager.get_mapping_stats()
        if stats["mapping_count"] > 0 and not force:
            console.print(
                "⚠️ Mapping tables already contain data. Use --force to reinitialize.",
                style="yellow",
            )
            return

        # Validate and load mapping file
        console.print(f"🔍 Validating mapping file: {mapping_file}")
        is_valid, message = DatabaseManager.validate_mapping_file(mapping_file)

        if not is_valid:
            console.print(f"❌ {message}", style="red")
            raise typer.Exit(1)

        console.print("✅ Mapping file is valid", style="green")

        # Load mapping
        success, message = db_manager.load_isin_mapping(mapping_file)

        if not success:
            console.print(f"❌ {message}", style="red")
            raise typer.Exit(1)

        console.print(f"✅ {message}", style="green")

        # Show statistics
        stats = db_manager.get_mapping_stats()
        table = Table(title="📊 Database Statistics", box=box.ROUNDED)
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")

        table.add_row("Total Mappings", str(stats["mapping_count"]))
        table.add_row("Metadata Entries", str(stats["metadata_count"]))
        table.add_row("Last Updated", str(stats["last_updated"]))

        console.print(table)

    except Exception as e:
        console.print(f"❌ Error: {str(e)}", style="red")
        raise typer.Exit(1)


def _default_provider() -> str:
    """Default data source: LSEG if available, else Yahoo."""
    return "lseg" if LSEGDataProvider is not None else "yahoo"


def _get_provider(name: str):
    """Return DataProvider for 'yahoo' or 'lseg'."""
    if name == "yahoo":
        return YahooDataProvider()
    if name == "lseg":
        if LSEGDataProvider is None:
            raise ValueError(
                "LSEG provider requires the lseg-data package. "
                "Install with: uv sync -G lseg (or pip install lseg-data)"
            )
        return LSEGDataProvider()
    raise ValueError(f"Unknown provider: {name}. Use 'yahoo' or 'lseg'.")


@app.command()
def update_history(
    isin_input: str | None = typer.Option(
        default=None,
        help="ISIN code(s) to update. Can be a single ISIN, comma-separated ISINs, or path to CSV/Excel file. If None, existing isins in the DB are used",
    ),
    start_date: datetime = typer.Option(
        None,
        help="Start date for history (YYYY-MM-DD). If not specified, fetches complete history.",
    ),
    end_date: datetime = typer.Option(
        None,
        help="End date for history (YYYY-MM-DD). If not specified, fetches complete history.",
    ),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
    mapping_file: str = typer.Option(
        DEFAULT_MAPPING_FILE, help="Path to ISIN-RIC mapping CSV file"
    ),
    provider: str | None = typer.Option(
        None,
        "--provider",
        help="Data source: lseg | yahoo (default: lseg if available, else yahoo)",
    ),
):
    """
    Update data for one or more ISINs. Input can be:
    - Single ISIN: IE00B4L5Y983
    - Comma-separated ISINs: IE00B4L5Y983,IE00B4L5Y984
    - Path to CSV/Excel file containing ISIN column

    If no date range is specified, fetches the complete history for each ISIN.
    """
    console = Console()

    # Initialize database and load mapping if needed
    db_manager = DatabaseManager(db_path)

    try:
        # Parse ISIN input
        try:
            if isin_input:
                isins, source = parse_isin_input(isin_input)
            else:
                isins, source = db_manager.get_existing_isin()
        except ValueError as e:
            console.print(f"❌ {str(e)}", style="red")
            raise typer.Exit(1)

        # Validate ISINs
        valid_isins = validate_isins(isins)
        if not valid_isins:
            console.print("❌ No valid ISINs found", style="red")
            raise typer.Exit(1)

        console.print(f"📋 Found {len(valid_isins)} valid ISINs from {source}")

        # Check if mapping exists
        stats = db_manager.get_mapping_stats()
        if stats["mapping_count"] == 0:
            console.print("📥 Loading ISIN-RIC mapping...", style="cyan")
            is_valid, message = DatabaseManager.validate_mapping_file(mapping_file)

            if not is_valid:
                console.print(f"❌ {message}", style="red")
                raise typer.Exit(1)

            success, message = db_manager.load_isin_mapping(mapping_file)
            if not success:
                console.print(f"❌ {message}", style="red")
                raise typer.Exit(1)

            console.print("✅ Mapping loaded successfully", style="green")

        # Resolve provider: default is LSEG when available, else Yahoo
        resolved = (provider or _default_provider()).strip().lower()
        try:
            data_provider = _get_provider(resolved)
        except ValueError as e:
            console.print(f"❌ {e}", style="red")
            raise typer.Exit(1)
        manager = HistoryManager(db_manager, data_provider)
        console.print(f"📡 Data source: {resolved}", style="dim")

        # Create progress display
        total_isins = len(valid_isins)
        if start_date is None and end_date is None:
            console.print("📥 Fetching complete history for all ISINs...")
        else:
            console.print(f"📅 Fetching history from {start_date} to {end_date}")

        with Progress(
            "{task.description}",
            SpinnerColumn(),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TimeRemainingColumn(),
            console=console,
            transient=True,
        ) as progress:
            overall_task = progress.add_task("Overall Progress", total=total_isins)

            successful = 0
            failed = 0
            total_periods = 0

            for isin in valid_isins:
                try:
                    # Get metadata if available
                    metadata = db_manager.get_history_metadata(isin)
                    isin_name = (
                        f"({metadata['short_name']})"
                        if metadata and metadata.get("short_name")
                        else ""
                    )

                    # Update progress description
                    progress.update(
                        overall_task, description=f"Processing ISIN: {isin} {isin_name}"
                    )

                    # Update the data (fallback to Yahoo if LSEG fails)
                    try:
                        periods_updated = manager.update_isin_data(
                            isin, start_date, end_date
                        )
                    except Exception as e:
                        if resolved == "lseg":
                            progress.console.print(
                                f"⚠️  LSEG failed for {isin}, falling back to Yahoo: {e}",
                                style="yellow",
                            )
                            fallback_manager = HistoryManager(
                                db_manager, YahooDataProvider()
                            )
                            periods_updated = fallback_manager.update_isin_data(
                                isin, start_date, end_date
                            )
                        else:
                            raise
                    total_periods += periods_updated
                    successful += 1

                except Exception as e:
                    failed += 1
                    progress.console.print(
                        f"⚠️  Error processing {isin}: {str(e)}", style="yellow"
                    )
                finally:
                    progress.advance(overall_task)

        # Show final summary
        console.print("\n📊 Update Summary:", style="bold cyan")
        table = Table(show_header=False, box=box.ROUNDED)
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")
        table.add_row("Total ISINs Processed", str(total_isins))
        table.add_row("Successful Updates", str(successful))
        table.add_row("Failed Updates", str(failed))
        table.add_row("Total Periods Updated", str(total_periods))
        console.print(table)

    except Exception as e:
        console.print(f"❌ Error: {str(e)}", style="red")
        raise typer.Exit(1)


@app.command()
def show_performance(
    isin: str = typer.Argument(..., help="ISIN code to analyze"),
    start_date: datetime = typer.Option(
        None, help="Start date for analysis (YYYY-MM-DD)"
    ),
    end_date: datetime = typer.Option(None, help="End date for analysis (YYYY-MM-DD)"),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
):
    """
    Show performance metrics for a given ISIN using skfolio.
    """
    console = Console()

    try:
        # Initialize database and analyzer
        db_manager = DatabaseManager(db_path)
        analyzer = PortfolioAnalyzer(db_manager)

        # Get analysis panels
        info_panel, date_panel, metrics_panel = analyzer.analyze_asset(
            isin, start_date, end_date
        )

        # Display results
        console.print("\n📊 Performance Analysis", style="bold cyan")
        console.print(info_panel)
        console.print(date_panel)
        console.print(metrics_panel)

    except Exception as e:
        console.print(f"❌ Error: {str(e)}", style="red")
        raise typer.Exit(1)


@app.command()
def show_isins(
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
    show_all: bool = typer.Option(
        False, "--all", "-a", help="Show all available metadata columns"
    ),
):
    """
    Show information about all ISINs in the database with non-null names and history.
    """
    console = Console()

    try:
        # Initialize database
        db_manager = DatabaseManager(db_path)

        # Get mapping with metadata
        df = db_manager.get_isin_mapping_with_metadata()

        if df.empty:
            console.print("❌ No ISINs found in database", style="red")
            raise typer.Exit(1)

        # Filter ISINs with non-null names
        df = df[df["short_name"].notna()]

        # Filter ISINs with non-null history
        with db_manager.get_connection() as conn:
            history_query = """
            SELECT DISTINCT isin
            FROM history
            """
            history_isins = pd.read_sql_query(history_query, conn)["isin"].tolist()

        df = df[df.index.isin(history_isins)]

        if df.empty:
            console.print("❌ No ISINs with valid names and history found", style="red")
            raise typer.Exit(1)

        # Calculate performance metrics and date ranges
        performance_data = []
        for isin in df.index:
            with db_manager.get_connection() as conn:
                history_query = """
                SELECT date, close
                FROM history
                WHERE isin = ?
                ORDER BY date
                """
                history_df = pd.read_sql_query(
                    history_query,
                    conn,
                    params=(isin,),
                    parse_dates=["date"],
                    index_col="date",
                )

            if history_df.empty:
                continue

            # Calculate returns
            returns = history_df["close"].pct_change(fill_method=None).dropna()
            # Calculate performance metrics
            annual_return = returns.mean() * 252
            annual_volatility = returns.std() * (252**0.5)
            sharpe_ratio = (
                annual_return / annual_volatility
                if annual_volatility != 0
                else float("nan")
            )

            # Get date range
            min_date = history_df.index.min().strftime("%Y-%m-%d")
            max_date = history_df.index.max().strftime("%Y-%m-%d")

            performance_data.append(
                {
                    "isin": isin,
                    "annual_return": annual_return,
                    "annual_volatility": annual_volatility,
                    "sharpe_ratio": sharpe_ratio,
                    "min_date": min_date,
                    "max_date": max_date,
                }
            )

        performance_df = pd.DataFrame(performance_data).set_index("isin")

        # Merge performance data with metadata
        df = df.join(performance_df)
        # df.sort_values(by="Sharpe ratio", ascending=False)

        # Create table
        if show_all:
            # Show all columns
            table = Table(
                title="📊 All ISINs and Metadata", box=box.ROUNDED, show_lines=True
            )

            # Add all columns except timestamps
            columns = [col for col in df.columns if not col.endswith("_updated")]
            for col in columns:
                header = col.replace("_", " ").title()
                table.add_column(header, style="cyan", no_wrap=True)

            # Add rows
            for idx, row in df.iterrows():
                table.add_row(
                    *[str(row[col]) if pd.notna(row[col]) else "-" for col in columns]
                )

        else:
            # Show essential columns only
            table = Table(title="📊 ISINs Summary", box=box.ROUNDED, show_lines=True)

            # Essential columns
            columns = [
                ("isin", "ISIN"),
                ("ric", "RIC"),
                ("short_name", "Name"),
                ("exchange_name", "Exchange"),
                ("currency", "Currency"),
                ("instrument_type", "Type"),
                ("sector", "Sector"),
                ("annual_return", "Annual Return"),
                ("annual_volatility", "Annual Volatility"),
                ("sharpe_ratio", "Sharpe Ratio"),
                ("min_date", "Min Date"),
                ("max_date", "Max Date"),
            ]

            for col, header in columns:
                table.add_column(header, style="cyan", no_wrap=True)

            # Add rows
            for idx, row in df.iterrows():
                table.add_row(
                    idx,  # ISIN is the index
                    str(row["ric"]),
                    str(row["short_name"]) if pd.notna(row["short_name"]) else "-",
                    str(row["exchange_name"])
                    if pd.notna(row["exchange_name"])
                    else "-",
                    str(row["currency"]) if pd.notna(row["currency"]) else "-",
                    str(row["instrument_type"])
                    if pd.notna(row["instrument_type"])
                    else "-",
                    str(row["sector"]) if pd.notna(row["sector"]) else "-",
                    f"{row['annual_return']:.2%}"
                    if pd.notna(row["annual_return"])
                    else "-",
                    f"{row['annual_volatility']:.2%}"
                    if pd.notna(row["annual_volatility"])
                    else "-",
                    f"{row['sharpe_ratio']:.2f}"
                    if pd.notna(row["sharpe_ratio"])
                    else "-",
                    str(row["min_date"]),
                    str(row["max_date"]),
                )

        # Display results
        console.print("\n")
        console.print(table)

    except Exception as e:
        console.print(f"❌ Error: {str(e)}", style="red")
        raise typer.Exit(1)


@app.command()
def init_portfolio(
    file_path: str = typer.Argument(
        ..., help="Path to the file containing ISINs and shares."
    ),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
):
    """
    Initialize a portfolio from a file containing ISINs and number of shares.
    """
    console = Console()

    try:
        # Determine file type and read into a DataFrame
        if file_path.endswith(".csv"):
            portfolio_df = pd.read_csv(file_path)
        elif file_path.endswith((".xls", ".xlsx")):
            portfolio_df = pd.read_excel(file_path)
        elif file_path.endswith(".json"):
            portfolio_df = pd.read_json(file_path)
        else:
            console.print(
                "❌ Unsupported file format. Please provide a CSV, Excel, or JSON file.",
                style="red",
            )
            raise typer.Exit(1)

        # Assign a unique ID to the portfolio
        portfolio_id = str(uuid.uuid4())
        portfolio_df["portfolio_id"] = portfolio_id

        # Validate the DataFrame
        if "isin" not in portfolio_df.columns or "shares" not in portfolio_df.columns:
            console.print(
                "❌ The file must contain 'isin' and 'shares' columns.", style="red"
            )
            raise typer.Exit(1)

        # Initialize the database manager
        db_manager = DatabaseManager(db_path)

        # Check if the portfolio table exists and has data
        with db_manager.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='portfolios';"
            )
            table_exists = cursor.fetchone() is not None

            if table_exists:
                cursor.execute("SELECT COUNT(*) FROM portfolios;")
                portfolio_count = cursor.fetchone()[0]

                if portfolio_count > 0:
                    console.print(
                        "⚠️ Existing portfolio data will be replaced.", style="yellow"
                    )

        # Insert the portfolio into the database
        with db_manager.get_connection() as conn:
            portfolio_df.to_sql("portfolios", conn, if_exists="replace", index=False)

        console.print(
            f"✅ Portfolio initialized successfully: {portfolio_id} ", style="green"
        )

    except Exception as e:
        console.print(f"❌ Error: {str(e)}", style="red")
        raise typer.Exit(1)


@app.command()
def allocate(
    portfolio_id: str = typer.Argument(..., help="Portfolio ID to allocate cash for"),
    amount: float = typer.Argument(..., help="Amount of cash to allocate"),
    max_assets: int = typer.Option(
        10, help="Maximum number of assets to include in allocation"
    ),
    start_date: datetime = typer.Option(
        None,
        help="Start date for history (YYYY-MM-DD). If not specified, fetches complete history.",
    ),
    end_date: datetime = typer.Option(
        None,
        help="End date for history (YYYY-MM-DD). If not specified, fetches complete history.",
    ),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
):
    """
    Allocate the amount of cash into an existing portfolio, proposing how much of the amount
    to include in order to obtain the best possible amount of improved metrics.
    """
    console = Console()

    try:
        # Initialize database manager and portfolio analyzer
        db_manager = DatabaseManager(db_path)
        analyzer = PortfolioAnalyzer(db_manager)

        # Prepare allocation data
        shares, prices = analyzer.prepare_allocation_data(
            portfolio_id=portfolio_id, start_date=start_date, end_date=end_date
        )

        # Call the allocate_cash function

        allocation_result = allocate_cash(
            prices=prices,
            base_shares=shares,
            base_weights=None,
            investment_amount=amount,
            risk_measure=None,
            objective=None,
            max_assets=max_assets,
        )

        # Display allocation result
        console.print("\n📊 Allocation Result", style="bold cyan")
        console.print(allocation_result)

    except Exception as e:
        console.print(f"❌ Error: {str(e)}", style="red")
        raise typer.Exit(1)


@app.command()
def update_mapping(
    isin: str = typer.Option(..., "--isin", help="ISIN code to update"),
    ric: str = typer.Option(..., "--ric", help="RIC code to map to the ISIN"),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
):
    """
    Update the database with a new ISIN-RIC mapping.
    If the ISIN already exists, the RIC will be updated.
    """
    console = Console()

    try:
        # Validate ISIN format
        valid_isins = validate_isins([isin])
        if not valid_isins:
            console.print(f"❌ Invalid ISIN format: {isin}", style="red")
            console.print("ISIN must be 12 characters and alphanumeric", style="yellow")
            raise typer.Exit(1)

        # Validate RIC is not empty
        if not ric or not ric.strip():
            console.print("❌ RIC cannot be empty", style="red")
            raise typer.Exit(1)

        # Initialize database manager
        db_manager = DatabaseManager(db_path)

        # Check if mapping already exists
        existing_ric = db_manager.get_ric_from_isin(isin)
        if existing_ric:
            console.print(
                f"⚠️  ISIN {isin} already mapped to RIC {existing_ric}", style="yellow"
            )
            console.print(f"🔄 Updating to RIC {ric}...", style="cyan")
        else:
            console.print(f"➕ Adding new mapping: {isin} -> {ric}", style="cyan")

        # Update the mapping
        db_manager.cache_ric(isin, ric.strip())

        console.print(
            f"✅ Successfully updated mapping: {isin} -> {ric}", style="green"
        )

        # Show updated mapping
        updated_ric = db_manager.get_ric_from_isin(isin)
        table = Table(title="📊 Updated Mapping", box=box.ROUNDED)
        table.add_column("ISIN", style="cyan")
        table.add_column("RIC", style="green")
        table.add_row(isin, updated_ric)
        console.print(table)

    except Exception as e:
        console.print(f"❌ Error: {str(e)}", style="red")
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
