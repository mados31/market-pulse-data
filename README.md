# market-pulse-data

Daily market screen for the market-pulse skill. A GitHub Action runs `screen.py` every weekday before the US open, downloads daily prices from Yahoo Finance (yfinance) for the funds in `universe.json`, and commits `data/screen.json`: trend, RSI, CCI, 150-day reclaim, strength vs the S&P 500 and a technical verdict per fund, plus a macro strip (S&P 500, Nasdaq-100, VIX, US 10-year, USD/ILS, oil, gold).

Market data only. No account or portfolio data lives here.

Run it by hand: Actions → market-pulse-screen → Run workflow.
