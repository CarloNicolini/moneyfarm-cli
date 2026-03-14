# MoneyFarm CLI

A comprehensive command-line tool for ETF portfolio management, market data analysis, and portfolio optimization. Built with Python, featuring both a CLI interface and a Terminal User Interface (TUI).

## Features

- **Market Data Management**: Fetch and store historical price data from Yahoo Finance
- **ISIN-RIC Mapping**: Maintain ISIN to Reuters Instrument Code (RIC) mappings for accurate data retrieval
- **Portfolio Analysis**: Analyze individual assets and portfolios using modern portfolio theory metrics via [skfolio](https://skfolio.org/)
- **Cash Allocation**: Intelligent cash allocation suggestions based on combinatorial optimization
- **TUI Interface**: Interactive terminal interface with real-time market data via Alpha Vantage
- **SQLite Database**: Local storage for price history, metadata, and portfolio data

## Installation

### Prerequisites

- Python 3.12 or higher
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

### Setup

```bash
# Clone the repository
git clone <repository-url>
cd moneyfarm-cli

# Create virtual environment and install dependencies
uv sync

# Activate virtual environment
source .venv/bin/activate
```

### Environment Variables

For Alpha Vantage TUI features, set your API key:

```bash
export ALPHAVANTAGE_API_KEY="your-api-key"
```

Or create a `.env` file in the project root:

```
ALPHAVANTAGE_API_KEY=your-api-key
```

## Usage

### Command Line Interface

The CLI provides several commands for database management, data updates, and portfolio analysis.

#### Initialize Database

Load ISIN-RIC mappings into the SQLite database:

```bash
moneyfarm-cli init-database
```

Options:
- `--db-path`: Path to SQLite database (default: `moneyfarm.sqlite`)
- `--mapping-file`: Path to ISIN-RIC mapping JSON file (default: `data/moneyfarm_etfs_isin_to_ric.json`)
- `--force`: Force reinitialization of mapping tables

#### Update Price History

Fetch historical price data for one or more ISINs:

```bash
# Update all ISINs already in the database
moneyfarm-cli update-history

# Update specific ISINs
moneyfarm-cli update-history "IE00B4L5Y983"

# Update multiple ISINs (comma-separated)
moneyfarm-cli update-history "IE00B4L5Y983,IE00B4L5Y984"

# Update from file
moneyfarm-cli update-history "path/to/isins.csv"

# Update with date range
moneyfarm-cli update-history "IE00B4L5Y983" --start-date 2023-01-01 --end-date 2023-12-31
```

#### Show ISINs

Display information about all ISINs in the database with performance metrics:

```bash
moneyfarm-cli show-isins

# Show all metadata columns
moneyfarm-cli show-isins --all
```

#### Show Performance

Analyze a single asset's performance using skfolio metrics:

```bash
moneyfarm-cli show-performance IE00B4L5Y983

# Analyze with date range
moneyfarm-cli show-performance IE00B4L5Y983 --start-date 2023-01-01 --end-date 2023-12-31
```

#### Initialize Portfolio

Create a portfolio from a file containing ISINs and shares:

```bash
moneyfarm-cli init-portfolio path/to/portfolio.csv
```

The file must contain columns:
- `isin`: ISIN codes
- `shares`: Number of shares held

Supported formats: CSV, Excel (.xls, .xlsx), JSON

#### Cash Allocation

Allocate cash to an existing portfolio using combinatorial optimization:

```bash
moneyfarm-cli allocate <portfolio_id> <amount>

# Example with options
moneyfarm-cli allocate abc123 10000 --max-assets 10
```

Options:
- `--max-assets`: Maximum number of assets to include in allocation (default: 10)
- `--start-date`: Start date for historical data
- `--end-date`: End date for historical data

#### Update Mapping

Manually update or add an ISIN-RIC mapping:

```bash
moneyfarm-cli update-mapping --isin IE00B4L5Y983 --ric CSPX.AS
```

### Terminal User Interface (TUI)

Launch the interactive TUI for real-time market data:

```bash
moneyfarm-tui
```

The TUI provides:
- Market selection (Stocks, ISIN, Forex)
- Time series functions (Intraday, Daily, Weekly, Monthly)
- Interval selection for intraday data
- Date range filtering
- Tabular data display with zebra striping

## Database Schema

The SQLite database (`moneyfarm.sqlite`) contains the following tables:

### isin_ric_mapping
Maps ISIN codes to Reuters Instrument Codes (RICs) for Yahoo Finance lookups.

| Column | Type | Description |
|--------|------|-------------|
| isin | TEXT (PK) | ISIN code |
| ric | TEXT | Reuters Instrument Code |
| last_updated | TIMESTAMP | Last update timestamp |

### history
Historical price data from Yahoo Finance.

| Column | Type | Description |
|--------|------|-------------|
| isin | TEXT | ISIN code |
| date | DATE | Trading date |
| open | REAL | Opening price |
| high | REAL | High price |
| low | REAL | Low price |
| close | REAL | Closing price |
| volume | INTEGER | Trading volume |
| adj_close | REAL | Adjusted close price |
| dividends | REAL | Dividend amount |
| stock_splits | REAL | Stock split ratio |
| capital_gains | REAL | Capital gains |

### history_metadata
Asset metadata from Yahoo Finance.

| Column | Type | Description |
|--------|------|-------------|
| isin | TEXT (PK) | ISIN code |
| currency | TEXT | Trading currency |
| symbol | TEXT | Exchange symbol |
| exchange_name | TEXT | Exchange name |
| full_exchange_name | TEXT | Full exchange name |
| instrument_type | TEXT | Type of instrument |
| sector | TEXT | Sector classification |
| short_name | TEXT | Short asset name |
| long_name | TEXT | Long asset name |

### isin_metadata
Additional ETF metadata (from external sources).

| Column | Type | Description |
|--------|------|-------------|
| isin | TEXT (PK) | ISIN code |
| name | TEXT | Asset name |
| lipper_classification | TEXT | Lipper classification |
| instrument_type | TEXT | Instrument type |
| domicile | TEXT | Domicile country |
| currency | TEXT | Currency |
| exchange | TEXT | Exchange |

### portfolios
User portfolio holdings.

| Column | Type | Description |
|--------|------|-------------|
| isin | TEXT | ISIN code |
| shares | REAL | Number of shares |
| portfolio_id | TEXT | Portfolio identifier |

## Project Structure

```
moneyfarm-cli/
├── src/moneyfarm/
│   ├── __init__.py
│   ├── _version.py              # Auto-generated version info
│   ├── cli.py                   # Main CLI commands
│   ├── cli_utils.py             # CLI utility functions (ISIN parsing, validation)
│   ├── combinatorial.py         # Cash allocation algorithms
│   ├── database.py              # Database management (SQLite)
│   ├── finance.py               # Yahoo Finance integration
│   ├── portfolio.py             # Portfolio analysis with skfolio
│   ├── validation.py            # Data validation utilities
│   ├── discrete.py              # Discrete optimization utilities
│   ├── discrete2.py             # Extended discrete optimization
│   ├── downloader.py            # Data download utilities
│   └── tui/
│       ├── __init__.py
│       ├── main.py              # TUI entry point
│       ├── app.py               # TUI application (Textual)
│       ├── ui/
│       │   ├── __init__.py
│       │   ├── views.py         # TUI views
│       │   └── widgets.py       # Custom TUI widgets
│       └── data/
│           ├── __init__.py
│           └── alphavantage_client.py  # Alpha Vantage API client
├── data/
│   └── moneyfarm_etfs_isin_to_ric.json  # ISIN-RIC mapping file
├── notebooks/
│   └── *.ipynb                  # Jupyter notebooks for analysis
├── pyproject.toml               # Project configuration
└── README.md                    # This file
```

## Dependencies

### Core
- **pandas**: Data manipulation and analysis
- **yfinance**: Yahoo Finance data retrieval
- **skfolio**: Portfolio optimization and analysis
- **typer**: CLI framework
- **rich**: Terminal formatting and progress bars
- **textual**: TUI framework

### Database & Data
- **sqlite3**: Built-in SQLite support
- **investpy**: Investment data retrieval
- **openpyxl**: Excel file support

### Optimization
- **cvxpy**: Convex optimization
- **numpy**: Numerical computing

### API Clients
- **python-dotenv**: Environment variable management

### Development
- **pytest**: Testing framework
- **jupyterlab**: Jupyter notebook support
- **matplotlib**: Plotting library

## Key Concepts

### ISIN vs RIC

- **ISIN** (International Securities Identification Number): A 12-character alphanumeric code that uniquely identifies a security globally.
- **RIC** (Reuters Instrument Code): Yahoo Finance uses RICs (like `CSPX.AS`) to identify securities on specific exchanges.

The tool maintains a mapping between ISINs and RICs to enable accurate data retrieval from Yahoo Finance.

### Portfolio Optimization

The cash allocation feature uses combinatorial optimization to suggest how to allocate additional cash to a portfolio. It:

1. Evaluates all possible combinations of assets
2. Calculates portfolio metrics using skfolio (Sharpe ratio, volatility, etc.)
3. Ranks combinations by improvement in key metrics
4. Suggests the optimal allocation

### skfolio Integration

The tool leverages [skfolio](https://skfolio.org/) for modern portfolio theory calculations:

- Risk measures: Standard deviation, CVaR, Max Drawdown, etc.
- Performance ratios: Sharpe ratio, Sortino ratio, Calmar ratio, etc.
- Portfolio optimization objectives

## Development

### Running Tests

```bash
# Activate environment
source .venv/bin/activate

# Run tests
pytest
```

### Adding New Commands

To add a new CLI command, edit `src/moneyfarm/cli.py`:

```python
@app.command()
def my_new_command(
    argument: str = typer.Argument(..., help="Description"),
    option: bool = typer.Option(False, "--flag", help="Description"),
):
    """Command description."""
    console = Console()
    # Implementation
```

## License

[Add your license information here]

## Contributing

[Add contribution guidelines here]

## Acknowledgments

- Built with [skfolio](https://skfolio.org/) for portfolio optimization
- Market data provided by [Yahoo Finance](https://finance.yahoo.com/) via [yfinance](https://github.com/ranaroussi/yfinance)
- TUI powered by [Textual](https://textual.textualize.io/)
- CLI powered by [Typer](https://typer.tiangolo.com/)
