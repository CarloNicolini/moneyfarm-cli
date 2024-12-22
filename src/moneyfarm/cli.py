from datetime import datetime
import typer
from typing import List, Optional, Union
import pandas as pd
from pathlib import Path
import logging
from rich.console import Console
from rich.table import Table
from rich import box
from rich.progress import (
    Progress,
    TextColumn,
    BarColumn,
    TaskProgressColumn,
    TimeRemainingColumn,
    TimeElapsedColumn,
    SpinnerColumn,
)
from rich.live import Live
from rich.panel import Panel
from rich.text import Text
from rich.layout import Layout
from moneyfarm.database import DatabaseManager
from moneyfarm.finance import YahooFinanceManager
import yfinance as yf
import os

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Initialize Typer app
app = typer.Typer(
    help="Yahoo Finance data management application", no_args_is_help=True
)


class FileValidationError(Exception):
    """Custom exception for file validation errors."""

    pass


def load_and_validate_file(file_path: Path) -> List[str]:
    """
    Load and validate input file containing ISIN codes.

    Args:
        file_path: Path to the input file (.csv or .xlsx)

    Returns:
        List of ISIN codes

    Raises:
        FileValidationError: If file format or content is invalid
    """
    # Validate file extension
    if file_path.suffix.lower() not in [".csv", ".xlsx"]:
        raise FileValidationError(
            f"Unsupported file format: {file_path.suffix}. Only .csv and .xlsx files are supported."
        )

    try:
        # Load file based on extension
        if file_path.suffix.lower() == ".csv":
            df = pd.read_csv(file_path)
        else:  # .xlsx
            df = pd.read_excel(file_path)

        # Validate ISIN column exists
        if "ISIN" not in df.columns:
            raise FileValidationError(
                "File must contain a column named 'ISIN'. "
                f"Found columns: {', '.join(df.columns)}"
            )

        # Clean and validate ISIN values
        isin_codes = df["ISIN"].dropna().unique().tolist()

        if not isin_codes:
            raise FileValidationError("No valid ISIN codes found in the file")

        return isin_codes

    except pd.errors.EmptyDataError:
        raise FileValidationError("The file is empty")
    except pd.errors.ParserError as e:
        raise FileValidationError(f"Error parsing file: {str(e)}")
    except Exception as e:
        raise FileValidationError(f"Unexpected error reading file: {str(e)}")

# Update the app creation
app = typer.Typer(no_args_is_help=True)


# CLI Commands
@app.command()
def update_isin(
    isin: str = typer.Argument(..., help="ISIN code to update"),
    start_date: datetime = typer.Option(None, help="Start date for history (YYYY-MM-DD)"),
    end_date: datetime = typer.Option(None, help="End date for history (YYYY-MM-DD)"),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
    browser_path: str = typer.Option(
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        help="Path to browser executable",
    ),
):
    """Update data for a single ISIN code with optional date range."""
    db_manager = DatabaseManager(db_path)
    manager = YahooFinanceManager(db_manager, browser_path)
    manager.update_isin_data(isin, start_date, end_date)


@app.command()
def update_from_isin_file(
    file_path: Path = typer.Argument(
        ...,
        help="Path to file containing ISIN codes (.csv or .xlsx)",
        exists=True,
        file_okay=True,
        dir_okay=False,
    ),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
    browser_path: str = typer.Option(
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        help="Path to browser executable",
    ),
):
    """
    Update data for multiple ISIN codes from a CSV or Excel file.
    The file must contain a column named 'ISIN'.
    """
    console = Console()

    try:
        # Load and validate input file
        console.print(f"📂 Loading file: {file_path}", style="blue")
        isin_codes = load_and_validate_file(file_path)
        total_isins = len(isin_codes)

        console.print(f"✅ Found {total_isins} unique ISIN codes", style="green")

        # Initialize managers
        db_manager = DatabaseManager(db_path)
        manager = YahooFinanceManager(db_manager, browser_path)

        # Statistics
        stats = {
            "success": 0,
            "failed": 0,
            "cached": 0,
            "current_isin": None,
            "current_status": "Initializing...",
        }

        # Create progress bar
        progress = Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(bar_width=40),
            TaskProgressColumn(),
            TimeElapsedColumn(),
            TimeRemainingColumn(),
        )

        def make_layout() -> Layout:
            """Create the layout with progress bar and status panel"""
            layout = Layout()

            # Create status text
            status_text = Text()
            status_text.append(f"Current ISIN: ", style="bold")
            status_text.append(f"{stats['current_isin']}\n", style="cyan")
            status_text.append(f"Status: ", style="bold")
            status_text.append(f"{stats['current_status']}\n\n", style="yellow")
            status_text.append("Statistics:\n", style="bold")
            status_text.append(f"✅ Successful: {stats['success']}\n", style="green")
            status_text.append(f"❌ Failed: {stats['failed']}\n", style="red")
            status_text.append(f"📎 Cached: {stats['cached']}\n", style="blue")

            # Create status panel
            status_panel = Panel(
                status_text, title="Current Operation", border_style="blue"
            )

            # Add components to layout
            layout.split(Layout(progress, size=3), Layout(status_panel))
            return layout

        # Start the live display
        with Live(make_layout(), refresh_per_second=4, console=console) as live:
            task = progress.add_task("[cyan]Processing ISINs...", total=total_isins)

            for isin in isin_codes:
                stats["current_isin"] = isin
                stats["current_status"] = "Checking cache..."
                live.update(make_layout())

                # Check cache first
                cached_ticker = db_manager.get_cached_ticker(isin)
                if cached_ticker:
                    stats["cached"] += 1
                    stats["current_status"] = f"Found cached ticker: {cached_ticker}"
                else:
                    stats["current_status"] = "Searching Yahoo Finance..."
                live.update(make_layout())

                try:
                    manager.update_isin_data(isin.strip())
                    stats["success"] += 1
                    stats["current_status"] = "Successfully updated"
                except Exception as e:
                    stats["failed"] += 1
                    stats["current_status"] = f"Failed: {str(e)}"

                progress.update(task, advance=1)
                live.update(make_layout())

        # Final summary
        console.print("\n📊 Final Summary:", style="bold")
        console.print(f"✅ Successfully processed: {stats['success']}", style="green")
        console.print(f"❌ Failed: {stats['failed']}", style="red")
        console.print(f"📎 Retrieved from cache: {stats['cached']}", style="blue")
        console.print("\n✨ Data update completed!", style="green bold")

    except FileValidationError as e:
        console.print(f"❌ Validation Error: {str(e)}", style="red bold")
        raise typer.Exit(code=1)
    except Exception as e:
        console.print(f"❌ Error: {str(e)}", style="red bold")
        console.print_exception()
        raise typer.Exit(code=1)


@app.command()
def export_data(
    output_dir: Path = typer.Argument(..., help="Directory for export files"),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
):
    """Export data from database to CSV files."""
    db_manager = DatabaseManager(db_path)

    # Create output directory if it doesn't exist
    output_dir.mkdir(parents=True, exist_ok=True)
    typer.echo(f"📁 Exporting data to: {output_dir}")

    with db_manager.get_connection() as conn:
        # Export tickers
        typer.echo("📤 Exporting tickers...")
        pd.read_sql("SELECT * FROM tickers", conn).to_csv(
            output_dir / "tickers.csv", index=False
        )

        # Export sectors
        typer.echo("📤 Exporting sectors...")
        pd.read_sql("SELECT * FROM sectors", conn).to_csv(
            output_dir / "sectors.csv", index=False
        )

        # Export history
        typer.echo("📤 Exporting history...")
        pd.read_sql("SELECT * FROM history", conn).to_csv(
            output_dir / "history.csv", index=False
        )

    typer.echo("✅ Export completed successfully!")


@app.command()
def manage_ticker_cache(
    action: str = typer.Argument(
        ..., help="Action to perform: 'clear', 'list', or 'add'"
    ),
    isin: str = typer.Option(None, help="ISIN code for 'add' action"),
    ticker: str = typer.Option(None, help="Ticker symbol for 'add' action"),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
):
    """Manage the ISIN-ticker mapping cache."""
    db_manager = DatabaseManager(db_path)
    console = Console()

    if action == "clear":
        with db_manager.get_connection() as conn:
            conn.execute("DELETE FROM isin_ticker_map")
            conn.commit()
        console.print("✨ Cache cleared successfully!", style="green")

    elif action == "list":
        with db_manager.get_connection() as conn:
            df = pd.read_sql(
                """
                SELECT 
                    isin_ticker_map.isin,
                    isin_ticker_map.ticker,
                    tickers.name as company_name,
                    isin_ticker_map.last_updated AS isin_last_updated
                FROM isin_ticker_map
                LEFT JOIN tickers ON isin_ticker_map.isin = tickers.isin
                ORDER BY isin_last_updated DESC
            """,
                conn,
            )

            if df.empty:
                console.print("📭 Cache is empty", style="yellow")
            else:
                table = Table(
                    title="📋 ISIN-Ticker Mappings",
                    box=box.ROUNDED,
                    show_header=True,
                    header_style="bold cyan",
                )

                # Add columns
                table.add_column("ISIN", style="white")
                table.add_column("Ticker", style="green")
                table.add_column("Company Name", style="blue")
                table.add_column("Last Updated", style="magenta")

                # Add rows
                for _, row in df.iterrows():
                    table.add_row(
                        row["isin"],
                        row["ticker"],
                        str(row["company_name"] or "N/A"),
                        row["isin_last_updated"].split(".")[0],  # Remove microseconds
                    )

                console.print(table)
                console.print(f"\nTotal mappings: {len(df)}", style="bold green")

    elif action == "add":
        if not isin or not ticker:
            console.print(
                "❌ Both --isin and --ticker are required for 'add' action", style="red"
            )
            raise typer.Exit(1)
        db_manager.cache_ticker(isin, ticker)
        console.print(f"✅ Added mapping: {isin} -> {ticker}", style="green")

    else:
        console.print(f"❌ Unknown action: {action}", style="red")
        raise typer.Exit(1)


@app.command()
def show_asset_info(
    isin: str = typer.Option(None, "--isin", help="ISIN code to show details for"),
    ticker: str = typer.Option(None, "--ticker", help="Ticker symbol to show details for"),
    list_assets: bool = typer.Option(False, "--list", "-l", help="List all available assets"),
    show_isin: bool = typer.Option(False, "--show-isin", help="Show ISIN codes instead of tickers in list mode"),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
):
    """Show detailed asset information for a given ISIN/ticker or list all available assets."""
    db_manager = DatabaseManager(db_path)
    console = Console()

    if list_assets:
        with db_manager.get_connection() as conn:
            query = """
                SELECT 
                    t.ticker,
                    t.isin,
                    COALESCE(t.name, a.short_name) as name,
                    t.exchange,
                    t.currency,
                    a.quote_type,
                    a.legal_type,
                    s.sector
                FROM tickers t
                LEFT JOIN sectors s ON t.ticker = s.ticker
                LEFT JOIN asset_info a ON t.ticker = a.ticker
                ORDER BY t.ticker
            """
            df = pd.read_sql_query(query, conn)

            if df.empty:
                console.print("❌ No assets found in database", style="red")
                raise typer.Exit(1)

            # Create a rich table for display
            table = Table(
                title="📊 Available Assets",
                box=box.ROUNDED,
                show_header=True,
                header_style="bold cyan",
            )

            # Add columns
            id_col = "ISIN" if show_isin else "Ticker"
            table.add_column(id_col, style="green")
            table.add_column("Name", style="blue")
            table.add_column("Type", style="magenta")
            table.add_column("Exchange", style="yellow")
            table.add_column("Currency", style="cyan")
            table.add_column("Sector", style="white")

            # Add rows
            for _, row in df.iterrows():
                asset_id = row["isin"] if show_isin else row["ticker"]
                asset_type = row["legal_type"] or row["quote_type"] or "N/A"
                table.add_row(
                    asset_id,
                    str(row["name"] or "N/A"),
                    str(asset_type),
                    str(row["exchange"] or "N/A"),
                    str(row["currency"] or "N/A"),
                    str(row["sector"] or "N/A"),
                )

            console.print(table)
            console.print(f"\nTotal assets: {len(df)}", style="bold green")
            return

    # Validate input parameters
    if not any([isin, ticker, list_assets]):
        console.print("❌ Please provide either --isin or --ticker, or use --list to see all assets", style="red")
        raise typer.Exit(1)
    
    if isin and ticker:
        console.print("❌ Please provide either --isin or --ticker, not both", style="red")
        raise typer.Exit(1)

    with db_manager.get_connection() as conn:
        # Build query based on input type
        query = """
            SELECT t.*, s.sector, s.country, a.*
            FROM tickers t
            LEFT JOIN sectors s ON t.ticker = s.ticker
            LEFT JOIN asset_info a ON t.ticker = a.ticker
            WHERE t.{} = ?
        """
        
        if isin:
            query = query.format("isin")
            identifier = isin
        else:
            query = query.format("ticker")
            identifier = ticker

        df = pd.read_sql_query(query, conn, params=[identifier])

        if df.empty:
            id_type = "ISIN" if isin else "ticker"
            console.print(f"❌ No information found for {id_type}: {identifier}", style="red")
            raise typer.Exit(1)

        row = df.iloc[0]

        # Create a rich table for display
        table = Table(
            title=f"📊 Asset Information: {row['ticker']} ({row['isin']})", 
            box=box.ROUNDED
        )
        table.add_column("Property", style="cyan")
        table.add_column("Value", style="green")

        # Basic Info
        table.add_row("Name", str(row['name'] or row['short_name'] or 'N/A'))
        table.add_row("ISIN", str(row['isin']))
        table.add_row("Ticker", str(row['ticker']))
        table.add_row("Type", str(row['quote_type']))
        table.add_row("Exchange", str(row['exchange']))
        table.add_row("Currency", str(row['currency']))
        table.add_row("Sector", str(row['sector'] or 'N/A'))
        table.add_row("Country", str(row['country'] or 'N/A'))

        # Fund specific info if available
        if row['legal_type'] == 'Exchange Traded Fund':
            table.add_section()
            table.add_row("Fund Family", str(row['fund_family'] or 'N/A'))
            table.add_row("NAV", f"${row['nav_price']:.2f}" if row['nav_price'] else 'N/A')
            table.add_row("Total Assets", f"${row['total_assets']:,.0f}" if row['total_assets'] else 'N/A')
            table.add_row("Yield", f"{row['yield']*100:.2f}%" if row['yield'] else 'N/A')
            table.add_row("YTD Return", f"{row['ytd_return']*100:.2f}%" if row['ytd_return'] else 'N/A')
            table.add_row("3Y Avg Return", f"{row['three_year_return']*100:.2f}%" if row['three_year_return'] else 'N/A')
            table.add_row("5Y Avg Return", f"{row['five_year_return']*100:.2f}%" if row['five_year_return'] else 'N/A')

        # Technical indicators
        table.add_section()
        table.add_row("52 Week Low", f"${row['fifty_two_week_low']:.2f}" if row['fifty_two_week_low'] else 'N/A')
        table.add_row("52 Week High", f"${row['fifty_two_week_high']:.2f}" if row['fifty_two_week_high'] else 'N/A')
        table.add_row("50 Day Avg", f"${row['fifty_day_average']:.2f}" if row['fifty_day_average'] else 'N/A')
        table.add_row("200 Day Avg", f"${row['two_hundred_day_average']:.2f}" if row['two_hundred_day_average'] else 'N/A')
        table.add_row("Avg Volume", f"{row['avg_volume']:,.0f}" if row['avg_volume'] else 'N/A')
        table.add_row("Avg Volume (10d)", f"{row['avg_volume_10d']:,.0f}" if row['avg_volume_10d'] else 'N/A')

        # Stock specific metrics
        if row['quote_type'] == 'EQUITY':
            table.add_section()
            table.add_row("Trailing P/E", f"{row['trailing_pe']:.2f}" if row['trailing_pe'] else 'N/A')
            table.add_row("PEG Ratio", f"{row['trailing_peg_ratio']:.2f}" if row['trailing_peg_ratio'] else 'N/A')

        console.print(table)


@app.command()
def delete_asset(
    identifier: str = typer.Argument(..., help="ISIN or ticker to delete"),
    is_isin: bool = typer.Option(
        True,
        "--isin/--ticker",
        help="Specify if the identifier is an ISIN (default) or ticker",
    ),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
    force: bool = typer.Option(False, "--force", "-f", help="Skip confirmation prompt"),
):
    """Delete an asset and all its related data from the database."""
    db_manager = DatabaseManager(db_path)
    console = Console()

    try:
        # Get asset info before deletion for confirmation
        with db_manager.get_connection() as conn:
            if is_isin:
                query = "SELECT t.ticker, t.name, a.short_name FROM tickers t LEFT JOIN asset_info a ON t.ticker = a.ticker WHERE t.isin = ?"
            else:
                query = "SELECT t.isin, t.name, a.short_name FROM tickers t LEFT JOIN asset_info a ON t.ticker = a.ticker WHERE t.ticker = ?"

            cursor = conn.cursor()
            cursor.execute(query, (identifier,))
            result = cursor.fetchone()

            if not result:
                console.print(
                    f"❌ No asset found with {'ISIN' if is_isin else 'ticker'}: {identifier}",
                    style="red",
                )
                raise typer.Exit(1)

            related_id, name, short_name = result
            asset_name = name or short_name or "Unknown"

        # Confirmation prompt
        if not force:
            console.print(
                "\n⚠️  Warning: This will delete all data associated with this asset!",
                style="yellow bold",
            )
            console.print("\nAsset details:", style="cyan")
            console.print(f"{'ISIN' if is_isin else 'Ticker'}: {identifier}")
            console.print(f"{'Ticker' if is_isin else 'ISIN'}: {related_id}")
            console.print(f"Name: {asset_name}")

            if not typer.confirm("\nDo you want to continue?"):
                console.print("Operation cancelled.", style="yellow")
                raise typer.Exit()

        # Perform deletion
        deletion_counts = db_manager.delete_asset(identifier, is_isin)

        # Show results
        console.print("\n✅ Asset deleted successfully!", style="green")
        table = Table(title="Deletion Summary", box=box.ROUNDED)
        table.add_column("Table", style="cyan")
        table.add_column("Rows Deleted", style="green")

        for table_name, count in deletion_counts.items():
            table.add_row(table_name, str(count))

        console.print(table)

    except ValueError as e:
        console.print(f"❌ Error: {str(e)}", style="red")
        raise typer.Exit(1)
    except Exception as e:
        console.print(f"❌ Unexpected error: {str(e)}", style="red")
        console.print_exception()
        raise typer.Exit(1)


@app.command()
def show_commands():
    """Display all available commands with examples and descriptions."""
    console = Console()

    commands = {
        "update-isin": {
            "description": "Update data for a single ISIN code",
            "examples": [
                "moneyfarm update-isin IE00B4L5Y983",
                "moneyfarm update-isin IE00B4L5Y983 --db-path custom.sqlite",
            ],
        },
        "update-from-isin-file": {
            "description": "Update data for multiple ISIN codes from a file",
            "examples": [
                "moneyfarm update-from-isin-file isins.csv",
                "moneyfarm update-from-isin-file portfolio.xlsx",
            ],
        },
        "export-data": {
            "description": "Export database data to CSV files",
            "examples": [
                "moneyfarm export-data ./exports",
                "moneyfarm export-data ./exports --db-path custom.sqlite",
            ],
        },
        "manage-ticker-cache": {
            "description": "Manage the ISIN-ticker mapping cache",
            "examples": [
                "moneyfarm manage-ticker-cache list",
                "moneyfarm manage-ticker-cache clear",
                "moneyfarm manage-ticker-cache add --isin IE00B4L5Y983 --ticker VWRL.L",
            ],
        },
        "show-asset-info": {
            "description": "Show detailed asset information",
            "examples": [
                "moneyfarm show-asset-info --ticker VWRL.L",
                "moneyfarm show-asset-info --list",
                "moneyfarm show-asset-info --list --isin",
            ],
        },
        "delete-asset": {
            "description": "Delete an asset and all its related data",
            "examples": [
                "moneyfarm delete-asset IE00B4L5Y983",
                "moneyfarm delete-asset --ticker VWRL.L",
                "moneyfarm delete-asset IE00B4L5Y983 --force",
            ],
        },
    }

    # Create main title
    console.print("\n📚 MoneyFarm CLI Command Reference", style="bold cyan")
    console.print("A tool for managing financial data from Yahoo Finance\n")

    # Create command reference table
    for command, info in commands.items():
        # Command header
        console.print(f"\n[bold cyan]▶ {command}[/]")
        console.print(f"  {info['description']}\n")

        # Examples table
        table = Table(
            show_header=True, header_style="bold green", box=box.ROUNDED, padding=(0, 2)
        )
        table.add_column("Examples", style="yellow")

        for example in info["examples"]:
            table.add_row(example)

        console.print(table)

    # Add footer with general notes
    console.print("\n[bold]📝 Notes:[/]", style="cyan")
    console.print("• All commands accept --help for detailed usage information")
    console.print("• Default database path is 'moneyfarm.sqlite'")
    console.print("• Use --db-path to specify a different database file")
    console.print("\n[bold]🔍 For detailed help on any command:[/]", style="cyan")
    console.print("moneyfarm COMMAND --help")


@app.command()
def validate_database(
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
    isin: str = typer.Option(None, help="Specific ISIN to validate"),
    force: bool = typer.Option(False, "--force", "-f", help="Force revalidation of all entries"),
):
    """Validate ISIN-ticker mappings in the database."""
    db_manager = DatabaseManager(db_path)
    manager = YahooFinanceManager(db_manager)
    console = Console()

    # Get all ISIN-ticker pairs to validate
    with db_manager.get_connection() as conn:
        query = """
            SELECT t.isin, t.ticker, t.name as db_name, 
                   a.short_name, a.long_name
            FROM tickers t
            LEFT JOIN asset_info a ON t.ticker = a.ticker
        """
        if isin:
            query += " WHERE t.isin = ?"
            params = [isin]
        else:
            params = []
            
        pairs = pd.read_sql_query(query, conn, params=params)

    if pairs.empty:
        console.print("❌ No ISIN-ticker pairs found to validate", style="red")
        raise typer.Exit(1)

    # Create progress bar
    with Progress() as progress:
        task = progress.add_task(
            "[cyan]Validating ISIN-ticker pairs...", 
            total=len(pairs)
        )

        for _, row in pairs.iterrows():
            isin, ticker = row['isin'], row['ticker']
            
            # Get current YF info for comparison
            try:
                yf_ticker = yf.Ticker(ticker)
                yf_info = yf_ticker.info
                short_name = yf_info.get('shortName', 'N/A')
                long_name = yf_info.get('longName', 'N/A')
            except Exception as e:
                short_name = "Error fetching"
                long_name = f"Error: {str(e)}"
            
            # Validate the pair
            is_valid, message = manager.validate_isin_ticker_pair(isin, ticker)
            db_manager.update_isin_validation(
                isin=isin,
                ticker=ticker,
                is_valid=is_valid,
                message=message,
                yf_short_name=short_name,
                yf_long_name=long_name
            )
            
            progress.advance(task)

    # Show results
    results = db_manager.get_validation_status()
    
    # Create summary table
    table = Table(
        title="Validation Results", 
        box=box.ROUNDED,
        show_lines=True  # Add lines between rows for better readability
    )
    table.add_column("ISIN", style="cyan", no_wrap=True)
    table.add_column("Ticker", style="yellow", no_wrap=True)
    table.add_column("Status", style="green", no_wrap=True)
    table.add_column("YF Short Name", style="blue")
    table.add_column("YF Long Name", style="blue")
    table.add_column("Message", style="white")
    table.add_column("Last Validated", style="magenta", no_wrap=True)

    for _, row in results.iterrows():
        status_style = "green" if row['is_valid'] else "red"
        status = "✅ Valid" if row['is_valid'] else "❌ Invalid"
        
        table.add_row(
            row['isin'],
            row['ticker'],
            status,
            row['yf_short_name'] or 'N/A',
            row['yf_long_name'] or 'N/A',
            row['validation_message'],
            row['last_validated'].split('.')[0]  # Remove microseconds
        )

    console.print(table)
    
    # Print summary
    valid_count = results['is_valid'].sum()
    total_count = len(results)
    console.print("\nSummary:", style="bold")
    console.print(f"✅ Valid pairs: {valid_count}", style="green")
    console.print(f"❌ Invalid pairs: {total_count - valid_count}", style="red")
    console.print(f"📊 Total validated: {total_count}", style="blue")


#@app.command()
def load_isin_mapping(
    mapping_file: str = typer.Argument(..., help="Path to ISIN-ticker mapping CSV file"),
    db_path: str = typer.Option("moneyfarm.sqlite", help="Path to SQLite database"),
):
    """Load ISIN-Ticker mapping from CSV file into database."""
    db_manager = DatabaseManager(db_path)
    console = Console()

    try:
        # Load CSV file
        console.print(f"📂 Loading mapping file: {mapping_file}", style="cyan")
        mapping_df = pd.read_csv(mapping_file)

        # Validate columns
        required_columns = {
            'Name', 'ISIN', 'RIC', 'Lipper Classification Scheme',
            'Instrument Type', 'Domicile', 'Country Registered for Sale',
            'Currency', 'Exchange', 'Exchange iNAV'
        }
        missing_columns = required_columns - set(mapping_df.columns)
        
        if missing_columns:
            console.print(f"❌ Missing required columns: {missing_columns}", style="red")
            raise typer.Exit(1)

        # Load data into database
        console.print("💾 Loading data into database...", style="cyan")
        db_manager.load_isin_mapping(mapping_df)

        # Show statistics
        stats = db_manager.get_isin_mapping_stats()
        
        table = Table(title="📊 ISIN Mapping Statistics", box=box.ROUNDED)
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")
        
        table.add_row("Total Mappings", str(stats['mapping_count']))
        table.add_row("Metadata Entries", str(stats['metadata_count']))
        table.add_row("Last Updated", stats['last_updated'])

        console.print(table)
        console.print("\n✅ Mapping loaded successfully!", style="green")

    except Exception as e:
        console.print(f"❌ Error loading mapping: {str(e)}", style="red")
        console.print_exception()
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
