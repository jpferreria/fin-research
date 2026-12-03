# FMS Data — PSE Local Research Terminal

A local, SQLite-backed ingestion pipeline, quantitative trend analyzer, and modern Light/Dark web dashboard for Philippine Stock Exchange (PSE) equities.

![FMS Data Dashboard](docs/screenshot.jpg)

## Features

- **Multi-Ticker Local SQLite Database (`data/fms.db`)**: Normalized, idempotent schema (`ON CONFLICT DO UPDATE`) with WAL mode, foreign keys, and an `ingestion_runs` audit log. Local data and SQLite files live under `data/` (gitignored).
- **Tier 1 Core Ingestion**:
  - Historical & intraday **OHLCV** bars (`1d`, `1w`, `1mo`, `1m`)
  - **Daily Quote Snapshots** (OHLC, VWAP, volume, turnover, cross/block, 52-week range, ceiling/floor)
  - **5-Year Annual Valuation & Financials** (native FirstMetroSec `.xlsx` exports, handling accounting negatives like `(0.27)` and `B`/`M` suffixes)
  - **Dividend & Corporate Action History** (`.xlsx`, including regular & special cash dividends)
  - **PSE Disclosures**, **Company Profile**, and **Analyst Consensus Targets**
- **Tier 2 Market Microstructure**:
  - **Top 10 Buyers & Sellers** (broker flow XML/JSON)
  - **Volume Review** (price-level buy-up / mid / sell-down distribution & VWAP)
  - **Order Book Depth** (Top 10 Normal/Oddlot bid & ask levels)
- **Quantitative Trend & Buy/Sell Signal Engine (`fms analyze`)**:
  - Computes **SMA 20 / 50 / 200**, **EMA 12 / 26**, **MACD (12, 26, 9)**, **RSI (14)**, **Bollinger Bands (20, 2σ)**, **ATR (14)** stop/target reference levels, **20D/60D Support & Resistance**, **Order Book Top-5 Depth Imbalance**, and **Analyst Consensus Upside**.
  - Produces a weighted `-100` to `+100` composite score (`STRONG BUY` / `BUY` / `HOLD / WAIT` / `SELL` / `STRONG SELL`) and detects recent MACD and SMA 20/50 crossovers.
- **Modern Light / Dark Web Dashboard (`fms ui`)**:
  - Zero-dependency Python HTTP/JSON server + vanilla HTML/CSS/JS frontend.
  - FOUC-free OS-aware Light/Dark mode toggle, high-DPI interactive Canvas Candlestick/Area OHLCV chart with toggleable `SMA 20/50/200` and Buy/Sell crossover markers, and 7 accessible research tabs (`Signals & Trends`, `Valuation`, `Financials`, `Dividends`, `Disclosures`, `Depth & Flow`, `Profile & DB`).

## Quickstart

Requires **Python 3.11+** and [`uv`](https://docs.astral.sh/uv/).

```bash
# 1. Install dependencies (non-editable avoids macOS hidden-file .pth issues under iCloud/Documents)
uv sync --extra dev --no-editable

# 2. Initialize the local SQLite database (data/fms.db)
uv run --no-sync fms init

# 3. Ingest a ticker's raw capture folder
uv run --no-sync fms ingest --code JFC --raw-dir data/raw/JFC/2026-12-01

# 4. Inspect database status, ticker summary, and trend signals
uv run --no-sync fms status
uv run --no-sync fms query JFC
uv run --no-sync fms analyze JFC

# 5. Launch the local Light/Dark web dashboard at http://127.0.0.1:8765/
make start     # start server in background (or ./scripts/server.sh start)
make status    # check server PID and URL
make stop      # stop background server
make restart   # restart server
make logs      # tail recent server logs
```

## Raw Capture Folder Structure (`data/raw/<CODE>/<YYYY-MM-DD>/`)

`fms ingest` automatically loads whichever recognized files exist in the target directory:

| File | Source / Format |
| :--- | :--- |
| `valuation.xlsx` | FirstMetroSec `Research → Company → Valuation` Excel export |
| `financials.xlsx` | FirstMetroSec `Research → Company → Financials` Excel export |
| `div_history.xlsx` | FirstMetroSec `Research → Company → Div History` Excel export |
| `ohlcv_day.json`, `ohlcv_wk.json`, `ohlcv_month.json` | `charts-data.asp` parallel-array JSON (`d`, `o`, `h`, `l`, `c`, `v`) |
| `snapshot.json` | Company profile, daily quote summary, and analyst consensus JSON |
| `disclosures.json` / `disclosures_raw.json` | PSE disclosures JSON list or rendered table capture |
| `buyers_sellers.xml` / `.raw.txt` / `.json` | Top 10 Buyers & Sellers (`qbns.asp` XML or structured JSON) |
| `volume_review.json` | Price-level volume profile (`vwap`, `avg_trade_shares`, `levels`) |
| `orderbook.json` | Order book depth snapshot (`captured_at`, `board`, `levels`) |

## Local JSON API (`fms ui`)

| Endpoint | Description |
| :--- | :--- |
| `GET /api/status` | Table row counts, OHLCV coverage, and recent `ingestion_runs` |
| `GET /api/instruments` | All ingested tickers with latest quote summary |
| `GET /api/stocks/<CODE>/overview` | Instrument profile, latest daily quote, consensus, and timeframes |
| `GET /api/stocks/<CODE>/ohlcv?tf=1d` | Chronological OHLCV bars (`1d`, `1w`, `1mo`, `1m`) |
| `GET /api/stocks/<CODE>/signals?tf=1d` | Composite trend stance, indicator scorecard, levels, and MA overlays |
| `GET /api/stocks/<CODE>/financials` | Grouped 5-year annual `valuation` and `financials` matrices |
| `GET /api/stocks/<CODE>/dividends` | Dividend & corporate action history |
| `GET /api/stocks/<CODE>/disclosures` | Recent PSE disclosures |
| `GET /api/stocks/<CODE>/microstructure` | Latest broker activity, volume profile, and order book depth |

## Project Layout

```text
├── sql/schema.sql                  # SQLite DDL (11 tables + indexes)
├── src/fms_data/
│   ├── db.py                       # Connection, schema bootstrap, idempotent upserts
│   ├── analytics.py                # Technical indicators & buy/sell signal engine
│   ├── cli.py                      # CLI entrypoint (init, ingest, status, query, analyze, ui)
│   ├── server.py                   # Built-in HTTP/JSON server
│   ├── parsers/                    # Excel, OHLCV, snapshot, disclosure & microstructure parsers
│   └── web/                        # Light/Dark dashboard (index.html, styles.css, app.js)
├── tests/                          # Unit & HTTP API tests
└── docs/screenshot.jpg             # Dashboard preview
```

## Running Tests

```bash
uv run --no-sync pytest -v
```

> **Disclaimer:** Trend and buy/sell signals are quantitative technical indicators computed from local historical data for informational and educational purposes only, and do not constitute personalized financial advice.
