import yfinance as yf
import pandas as pd
import typer

app = typer.Typer()

# Define main currency pairs
currency_pairs = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "JPY=X",
    "USD/CHF": "CHF=X",
    "USD/CAD": "CAD=X",
    "AUD/USD": "AUDUSD=X",
    "NZD/USD": "NZDUSD=X",
    "EUR/GBP": "EURGBP=X",
    "EUR/JPY": "EURJPY=X",
    "GBP/JPY": "GBPJPY=X",
}

# Map currencies to interest rate proxies (10Y yields mostly)
interest_rate_tickers = {
    "USD": "^TNX",       # US 10Y
    "EUR": "^IRX",       # Eurozone short-term proxy
    "GBP": "^GILT",      # UK bond
    "JPY": "^JGBD10Y",   # Japan 10Y
    "CHF": "^SW10Y",     # Switzerland 10Y
    "CAD": "^CA10Y",     # Canada 10Y
    "AUD": "^AU10Y",     # Australia 10Y
    "NZD": "^NZ10Y",     # New Zealand 10Y
}


def get_exchange_rate(ticker: str) -> float:
    """Fetch latest exchange rate from Yahoo Finance."""
    data = yf.Ticker(ticker)
    hist = data.history(period="1d")
    if hist.empty:
        return None
    return round(hist["Close"].iloc[-1], 4)


def get_interest_rate(ticker: str) -> float:
    """Fetch latest interest rate (bond yield)."""
    data = yf.Ticker(ticker)
    hist = data.history(period="1d")
    if hist.empty:
        return None
    return round(hist["Close"].iloc[-1], 3)


@app.command()
def main(output: str = "fx_data.parquet"):
    """Fetch exchange rates + interest rates and save to parquet."""
    records = []

    # Get interest rates first
    rates = {ccy: get_interest_rate(tkr) for ccy, tkr in interest_rate_tickers.items()}

    # Build dataset
    for pair, ticker in currency_pairs.items():
        ex_rate = get_exchange_rate(ticker)
        base, quote = pair.split("/")
        record = {
            "pair": pair,
            "exchange_rate": ex_rate,
            f"{base}_rate": rates.get(base),
            f"{quote}_rate": rates.get(quote),
        }
        records.append(record)

    df = pd.DataFrame(records)
    df.to_parquet(output, index=False)

    typer.echo(f"✅ Data saved to {output}")


if __name__ == "__main__":
    app()
