"""
Yahoo Finance Gold Futures (GC=F) Historical Data Scraper
=========================================================
Scrapes gold price history from Yahoo Finance and saves to CSV.
Covers: Aug 30, 2000 → Present (matching the site's date range)

Columns: Date, Open, High, Low, Close, Adj Close, Volume
"""

import requests
import pandas as pd
import time
import os
import sys
from io import StringIO
from datetime import datetime

# ─────────────────────────── Configuration ───────────────────────────
SYMBOL = "GC%3DF"  # URL-encoded GC=F (Gold Futures)
PERIOD1 = 967608000       # Aug 30, 2000 (Unix timestamp)
PERIOD2 = 1771234869      # Far future to capture all data
INTERVAL = "1d"           # Daily data
OUTPUT_FILE = "gold_prices.csv"

# Yahoo Finance download API endpoint
DOWNLOAD_URL = (
    f"https://query1.finance.yahoo.com/v7/finance/download/{SYMBOL}"
    f"?period1={PERIOD1}&period2={PERIOD2}"
    f"&interval={INTERVAL}&events=history&includeAdjustedClose=true"
)

# Headers to mimic a real browser request
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,application/csv,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://finance.yahoo.com/",
    "Origin": "https://finance.yahoo.com",
}


def get_crumb_and_cookies():
    """
    Yahoo Finance requires a crumb token for download requests.
    This fetches the necessary cookies and crumb.
    """
    session = requests.Session()
    session.headers.update(HEADERS)

    # Step 1: Visit Yahoo Finance to get cookies
    print("[1/4] Getting Yahoo Finance cookies...")
    try:
        resp = session.get("https://finance.yahoo.com/quote/GC=F/history/", timeout=30)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"  ⚠ Could not access Yahoo Finance main page: {e}")
        return session, None

    # Step 2: Get crumb
    print("[2/4] Fetching authentication crumb...")
    try:
        crumb_url = "https://query2.finance.yahoo.com/v1/test/getcrumb"
        crumb_resp = session.get(crumb_url, timeout=15)
        crumb_resp.raise_for_status()
        crumb = crumb_resp.text.strip()
        if crumb:
            print(f"  ✓ Crumb obtained: {crumb[:10]}...")
            return session, crumb
    except requests.RequestException as e:
        print(f"  ⚠ Crumb fetch failed: {e}")

    return session, None


def download_via_api(session, crumb):
    """Download historical data using Yahoo Finance's CSV download API."""
    print("[3/4] Downloading gold price data via Yahoo Finance API...")

    url = (
        f"https://query1.finance.yahoo.com/v7/finance/download/{SYMBOL}"
        f"?period1={PERIOD1}&period2={PERIOD2}"
        f"&interval={INTERVAL}&events=history&includeAdjustedClose=true"
    )
    if crumb:
        url += f"&crumb={crumb}"

    try:
        resp = session.get(url, timeout=60)
        resp.raise_for_status()

        # Parse the CSV response
        df = pd.read_csv(StringIO(resp.text))

        if df.empty:
            print("  ⚠ API returned empty data")
            return None

        print(f"  ✓ Received {len(df)} rows of data")
        return df

    except requests.RequestException as e:
        print(f"  ⚠ API download failed: {e}")
        if hasattr(e, 'response') and e.response is not None:
            print(f"  Response status: {e.response.status_code}")
            print(f"  Response body: {e.response.text[:300]}")
        return None


def download_via_yfinance():
    """Fallback: use yfinance library if available."""
    try:
        import yfinance as yf
        print("[3/4] Downloading via yfinance library (fallback)...")
        ticker = yf.Ticker("GC=F")
        df = ticker.history(
            start="2000-08-30",
            end=datetime.now().strftime("%Y-%m-%d"),
            interval="1d"
        )
        if not df.empty:
            df = df.reset_index()
            print(f"  ✓ Received {len(df)} rows via yfinance")
            return df
    except ImportError:
        pass
    except Exception as e:
        print(f"  ⚠ yfinance fallback failed: {e}")
    return None


def download_via_chart_api(session):
    """
    Fallback: use Yahoo Finance v8 chart API (returns JSON).
    This endpoint is more reliable and doesn't require a crumb.
    """
    print("[3/4] Downloading via Yahoo Finance Chart API (fallback)...")

    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/GC%3DF"
        f"?period1={PERIOD1}&period2={PERIOD2}"
        f"&interval={INTERVAL}&includeAdjustedClose=true"
    )

    try:
        resp = session.get(url, timeout=60)
        resp.raise_for_status()
        data = resp.json()

        result = data["chart"]["result"][0]
        timestamps = result["timestamp"]
        quote = result["indicators"]["quote"][0]
        adj_close = result["indicators"]["adjclose"][0]["adjclose"]

        df = pd.DataFrame({
            "Date": pd.to_datetime(timestamps, unit="s").strftime("%Y-%m-%d"),
            "Open": quote["open"],
            "High": quote["high"],
            "Low": quote["low"],
            "Close": quote["close"],
            "Adj Close": adj_close,
            "Volume": quote["volume"],
        })

        # Drop rows where all price data is null
        df = df.dropna(subset=["Open", "High", "Low", "Close"], how="all")
        print(f"  ✓ Received {len(df)} rows via Chart API")
        return df

    except Exception as e:
        print(f"  ⚠ Chart API fallback failed: {e}")
        if hasattr(e, 'response') and hasattr(e.response, 'text'):
            print(f"  Response: {e.response.text[:300]}")
        return None


def format_and_save(df, output_path):
    """Format the dataframe to match Yahoo Finance's display and save to CSV."""
    print("[4/4] Formatting and saving to CSV...")

    # Ensure Date column is properly formatted
    if "Date" in df.columns:
        df["Date"] = pd.to_datetime(df["Date"]).dt.strftime("%Y-%m-%d")

    # Ensure correct column order (matching Yahoo Finance site)
    expected_cols = ["Date", "Open", "High", "Low", "Close", "Adj Close", "Volume"]
    available_cols = [c for c in expected_cols if c in df.columns]
    df = df[available_cols]

    # Round price columns to 2 decimal places
    price_cols = ["Open", "High", "Low", "Close", "Adj Close"]
    for col in price_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").round(2)

    # Format Volume as integer (no decimals)
    if "Volume" in df.columns:
        df["Volume"] = pd.to_numeric(df["Volume"], errors="coerce").fillna(0).astype(int)

    # Sort by date (newest first, matching Yahoo Finance display)
    df = df.sort_values("Date", ascending=False).reset_index(drop=True)

    # Save to CSV
    df.to_csv(output_path, index=False)
    file_size = os.path.getsize(output_path) / (1024 * 1024)  # MB

    print(f"\n{'='*60}")
    print(f"  ✅ Data saved to: {output_path}")
    print(f"  📊 Total rows: {len(df):,}")
    print(f"  📁 File size: {file_size:.2f} MB")
    print(f"  📅 Date range: {df['Date'].min()} → {df['Date'].max()}")
    print(f"{'='*60}")

    # Show first few rows as preview
    print(f"\n📋 Preview (first 10 rows):")
    print(df.head(10).to_string(index=False))

    return df


def main():
    print("=" * 60)
    print("  Yahoo Finance Gold Futures (GC=F) Scraper")
    print("  Date range: Aug 30, 2000 → Present")
    print("=" * 60)
    print()

    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), OUTPUT_FILE)

    # Strategy 1: Yahoo Finance download API (with crumb)
    session, crumb = get_crumb_and_cookies()
    df = download_via_api(session, crumb)

    # Strategy 2: yfinance library
    if df is None:
        df = download_via_yfinance()

    # Strategy 3: Chart API (JSON-based, most reliable)
    if df is None:
        df = download_via_chart_api(session)

    if df is None:
        print("\n❌ All download methods failed.")
        print("   This might be due to Yahoo Finance blocking the request.")
        print("   Try running the script again in a few minutes, or")
        print("   install yfinance: pip install yfinance")
        sys.exit(1)

    format_and_save(df, output_path)


if __name__ == "__main__":
    main()
