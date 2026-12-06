import json
import math
import yfinance as yf
from datetime import datetime, timezone

TICKERS = {
    # Tab 1: Physical & Supply Chain
    "brent": "BZ=F",          # Brent Crude ($/bbl)
    "natgas": "NG=F",         # Natural Gas ($/MMBtu)
    "zim": "ZIM",             # ZIM Container Shipping (Spot freight proxy)
    "bdry": "BDRY",           # Breakwave Dry Bulk Shipping ETF
    "copper": "HG=F",         # COMEX Copper ($/lb)
    "wheat": "ZW=F",          # CBOT Wheat (cents/bushel)

    # Tab 2: Rates, FX & Inflation
    "gbpusd": "GBPUSD=X",     # GBP / USD
    "uk10y": "IGLT.L",        # UK Gilts ETF (Proxy for UK 10Y Gilt conditions)
    "us10y": "^TNX",          # US 10-Year Treasury Yield
    "gold": "GC=F",           # Gold Futures ($/oz)

    # Tab 3: Liquidity & Risk (Global Exchanges + Credit/Vol)
    "sp500": "^GSPC",         # S&P 500 (US Broad Market / NYSE)
    "ndx": "^NDX",            # NASDAQ-100 (US Tech & Liquidity)
    "ftse": "^FTSE",          # FTSE 100 (London Stock Exchange)
    "stoxx": "^STOXX50E",     # EURO STOXX 50 (Eurozone Blue Chips)
    "nikkei": "^N225",        # Nikkei 225 (Tokyo Stock Exchange)
    "hsi": "^HSI",            # Hang Seng Index (Hong Kong Stock Exchange)
    "hyg": "HYG",             # High Yield Corporate Bond ETF
    "vix": "^VIX",            # CBOE Volatility Index

    # Tab 4: Structural & Global Trade
    "dxy": "UUP",             # Invesco DB US Dollar Index Bullish Fund
    "tips": "TIP",            # iShares TIPS Bond ETF
    "fxi": "FXI",             # iShares China Large-Cap ETF
    "ewg": "EWG",             # iShares MSCI Germany ETF
    "soxx": "SOXX",           # iShares Semiconductor ETF
    "dbb": "DBB"              # Invesco DB Base Metals Fund
}

def make_error_entry(symbol, reason):
    return {
        "symbol": symbol,
        "current": None,
        "delta_pct": None,
        "history": [],
        "error": reason
    }

def is_valid_num(val):
    return val is not None and not math.isnan(val) and not math.isinf(val)

def fetch_market_movers():
    movers = {"gainers": [], "losers": [], "error": None}
    try:
        for screen_name, bucket in [("day_gainers", "gainers"), ("day_losers", "losers")]:
            res = yf.screen(screen_name, count=6)
            quotes = res.get("quotes", []) if isinstance(res, dict) else []
            for q in quotes:
                sym = q.get("symbol")
                price = q.get("regularMarketPrice")
                pct = q.get("regularMarketChangePercent")
                if not sym or not is_valid_num(price) or not is_valid_num(pct):
                    continue
                movers[bucket].append({
                    "symbol": sym,
                    "name": q.get("shortName") or q.get("longName") or sym,
                    "exchange": q.get("fullExchangeName") or q.get("exchange") or "",
                    "price": round(float(price), 2),
                    "delta_pct": round(float(pct), 2)
                })
    except Exception as e:
        movers["error"] = f"{type(e).__name__}: {str(e)}"
        print(f"Warning fetching market movers: {movers['error']}")
    return movers

def fetch_macro_series():
    output = {
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "series": {},
        "movers": {"gainers": [], "losers": [], "error": None}
    }

    for key, sym in TICKERS.items():
        try:
            ticker = yf.Ticker(sym)
            hist = ticker.history(period="1mo")
            if hist is None or hist.empty:
                output["series"][key] = make_error_entry(sym, f"No history returned by Yahoo ({sym})")
                continue

            prices = []
            for date, row in hist.iterrows():
                raw_close = row.get("Close")
                if raw_close is None:
                    continue
                val = float(raw_close)
                if not is_valid_num(val) or val <= 0:
                    continue
                if sym == "^TNX" and val > 20:
                    val = val / 10.0
                prices.append({
                    "date": date.strftime("%Y-%m-%d"),
                    "price": round(val, 3)
                })

            if not prices:
                output["series"][key] = make_error_entry(sym, f"All close prices were NaN/empty ({sym})")
                continue

            current = prices[-1]["price"]
            prev = prices[-2]["price"] if len(prices) > 1 else current
            delta_pct = round(((current - prev) / prev) * 100, 2) if prev != 0 else 0.0

            output["series"][key] = {
                "symbol": sym,
                "current": current,
                "delta_pct": delta_pct,
                "history": prices,
                "error": None
            }
        except Exception as e:
            err_msg = f"{type(e).__name__}: {str(e)}"
            output["series"][key] = make_error_entry(sym, err_msg)
            print(f"Error fetching {key} ({sym}): {err_msg}")

    # Calculate Copper-to-Gold Ratio (Growth vs. Fear)
    copper_data = output["series"].get("copper", {})
    gold_data = output["series"].get("gold", {})

    if not copper_data.get("error") and not gold_data.get("error") and copper_data.get("history") and gold_data.get("history"):
        c_hist = {p["date"]: p["price"] for p in copper_data["history"]}
        g_hist = {p["date"]: p["price"] for p in gold_data["history"]}
        common_dates = sorted(set(c_hist.keys()) & set(g_hist.keys()))

        ratio_prices = []
        for d in common_dates:
            if g_hist[d] > 0:
                ratio_val = (c_hist[d] / g_hist[d]) * 1000
                ratio_prices.append({
                    "date": d,
                    "price": round(ratio_val, 3)
                })

        if ratio_prices:
            curr_r = ratio_prices[-1]["price"]
            prev_r = ratio_prices[-2]["price"] if len(ratio_prices) > 1 else curr_r
            delta_r = round(((curr_r - prev_r) / prev_r) * 100, 2) if prev_r != 0 else 0.0
            output["series"]["cu_au"] = {
                "symbol": "HG=F/GC=F",
                "current": curr_r,
                "delta_pct": delta_r,
                "history": ratio_prices,
                "error": None
            }
        else:
            output["series"]["cu_au"] = make_error_entry("HG=F/GC=F", "No overlapping dates between Copper and Gold")
    else:
        missing = [name for name, d in [("Copper", copper_data), ("Gold", gold_data)] if d.get("error")]
        reason = f"Blocked by upstream feed error ({', '.join(missing)})" if missing else "Insufficient Copper/Gold history"
        output["series"]["cu_au"] = make_error_entry("HG=F/GC=F", reason)

    # Fetch broader 24h market gainers & losers (Tab 5)
    output["movers"] = fetch_market_movers()

    return output

if __name__ == "__main__":
    data = fetch_macro_series()
    with open("data.json", "w") as f:
        json.dump(data, f, indent=2, allow_nan=False)
    print("Successfully generated v1.5 data.json")
