-- FirstMetroSec Local SQLite Schema (Tier 1, multi-ticker ready)

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS instruments (
    code                TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    sector              TEXT,
    par_value           REAL,
    shares_outstanding  INTEGER,
    free_float_shares   INTEGER,
    foreign_available   INTEGER,
    market_cap          REAL,
    ttm_eps             REAL,
    ttm_pe              REAL,
    pb_ratio            REAL,
    ps_ratio            REAL,
    ttm_dividend_php    REAL,
    ttm_dividend_yield_pct REAL,
    last_dividend_date  TEXT,
    report_date         TEXT,
    earnings_period     TEXT,
    website             TEXT,
    incorporation_date  TEXT,
    annual_meeting      TEXT,
    transfer_agent      TEXT,
    address             TEXT,
    tel                 TEXT,
    fax                 TEXT,
    email               TEXT,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ohlcv_bars (
    code        TEXT NOT NULL,
    timeframe   TEXT NOT NULL CHECK (timeframe IN ('1m', '1d', '1w', '1mo')),
    bar_ts      TEXT NOT NULL,
    open        REAL NOT NULL,
    high        REAL NOT NULL,
    low         REAL NOT NULL,
    close       REAL NOT NULL,
    volume      INTEGER NOT NULL,
    value       REAL,
    source      TEXT NOT NULL DEFAULT 'firstmetrosec',
    ingested_at TEXT NOT NULL,
    PRIMARY KEY (code, timeframe, bar_ts),
    FOREIGN KEY (code) REFERENCES instruments(code)
);

CREATE INDEX IF NOT EXISTS idx_ohlcv_code_tf_ts
    ON ohlcv_bars (code, timeframe, bar_ts DESC);

CREATE TABLE IF NOT EXISTS daily_quotes (
    code          TEXT NOT NULL,
    trade_date    TEXT NOT NULL,
    prev_close    REAL,
    open          REAL,
    high          REAL,
    low           REAL,
    last_price    REAL,
    diff          REAL,
    pct_change    REAL,
    vwap          REAL,
    price_range   REAL,
    volume        INTEGER,
    value         REAL,
    cross_value   REAL,
    block_value   REAL,
    trades        INTEGER,
    ceiling_price REAL,
    floor_price   REAL,
    projected     REAL,
    week52_high   REAL,
    week52_low    REAL,
    status        TEXT,
    captured_at   TEXT NOT NULL,
    PRIMARY KEY (code, trade_date),
    FOREIGN KEY (code) REFERENCES instruments(code)
);

CREATE TABLE IF NOT EXISTS financial_metrics (
    code            TEXT NOT NULL,
    fiscal_year     INTEGER NOT NULL,
    statement_group TEXT NOT NULL,
    section         TEXT NOT NULL,
    metric_name     TEXT NOT NULL,
    metric_value    REAL,
    raw_value       TEXT,
    unit            TEXT,
    source_file     TEXT,
    ingested_at     TEXT NOT NULL,
    PRIMARY KEY (code, fiscal_year, statement_group, section, metric_name),
    FOREIGN KEY (code) REFERENCES instruments(code)
);

CREATE INDEX IF NOT EXISTS idx_financial_metrics_code_year
    ON financial_metrics (code, fiscal_year DESC, statement_group);

CREATE TABLE IF NOT EXISTS dividends (
    code         TEXT NOT NULL,
    ex_date      TEXT NOT NULL,
    div_type     TEXT NOT NULL,
    year         INTEGER,
    cash_amount  REAL,
    stock_pct    REAL,
    splits       TEXT,
    rights       TEXT,
    record_date  TEXT,
    payable_date TEXT,
    source_file  TEXT,
    ingested_at  TEXT NOT NULL,
    PRIMARY KEY (code, ex_date, div_type),
    FOREIGN KEY (code) REFERENCES instruments(code)
);

CREATE TABLE IF NOT EXISTS disclosures (
    code            TEXT NOT NULL,
    published_at    TEXT NOT NULL,
    disclosure_type TEXT NOT NULL,
    headline        TEXT NOT NULL,
    category        TEXT NOT NULL DEFAULT 'DISCLOSURE',
    source_file     TEXT,
    ingested_at     TEXT NOT NULL,
    PRIMARY KEY (code, published_at, disclosure_type, headline),
    FOREIGN KEY (code) REFERENCES instruments(code)
);

CREATE INDEX IF NOT EXISTS idx_disclosures_code_pub
    ON disclosures (code, published_at DESC);

CREATE TABLE IF NOT EXISTS consensus_snapshots (
    code          TEXT NOT NULL,
    as_of_date    TEXT NOT NULL,
    rating        REAL,
    rating_label  TEXT,
    target_low    REAL,
    target_avg    REAL,
    target_high   REAL,
    last_price    REAL,
    potential_pct REAL,
    ingested_at   TEXT NOT NULL,
    PRIMARY KEY (code, as_of_date),
    FOREIGN KEY (code) REFERENCES instruments(code)
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    dataset       TEXT NOT NULL,
    code          TEXT NOT NULL,
    source_path   TEXT,
    rows_upserted INTEGER NOT NULL DEFAULT 0,
    status        TEXT NOT NULL CHECK (status IN ('running', 'success', 'error')),
    error_message TEXT
);

-- Tier 2: Market Microstructure Tables

CREATE TABLE IF NOT EXISTS volume_profile_daily (
    code             TEXT NOT NULL,
    trade_date       TEXT NOT NULL,
    price            REAL NOT NULL,
    vol_traded       INTEGER NOT NULL,
    pct_share        REAL,
    buy_up           INTEGER,
    mid_price        INTEGER,
    sell_down        INTEGER,
    trades           INTEGER,
    vwap             REAL,
    avg_trade_shares REAL,
    source_file      TEXT,
    ingested_at      TEXT NOT NULL,
    PRIMARY KEY (code, trade_date, price),
    FOREIGN KEY (code) REFERENCES instruments(code)
);

CREATE INDEX IF NOT EXISTS idx_volume_profile_code_date
    ON volume_profile_daily (code, trade_date DESC, price DESC);

CREATE TABLE IF NOT EXISTS broker_activity_daily (
    code        TEXT NOT NULL,
    trade_date  TEXT NOT NULL,
    side        TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    rank        INTEGER NOT NULL,
    broker_code TEXT NOT NULL,
    volume      INTEGER NOT NULL,
    value       REAL,
    avg_price   REAL,
    pct_weight  REAL,
    as_of_time  TEXT,
    source_file TEXT,
    ingested_at TEXT NOT NULL,
    PRIMARY KEY (code, trade_date, side, broker_code),
    FOREIGN KEY (code) REFERENCES instruments(code)
);

CREATE INDEX IF NOT EXISTS idx_broker_activity_code_date
    ON broker_activity_daily (code, trade_date DESC, side, rank);

CREATE TABLE IF NOT EXISTS orderbook_snapshots (
    code        TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    board       TEXT NOT NULL DEFAULT 'NORMAL' CHECK (board IN ('NORMAL', 'ODDLOT')),
    level       INTEGER NOT NULL,
    bid_orders  INTEGER,
    bid_vol     INTEGER,
    bid_price   REAL,
    ask_price   REAL,
    ask_vol     INTEGER,
    ask_orders  INTEGER,
    source_file TEXT,
    ingested_at TEXT NOT NULL,
    PRIMARY KEY (code, captured_at, board, level),
    FOREIGN KEY (code) REFERENCES instruments(code)
);

CREATE INDEX IF NOT EXISTS idx_orderbook_code_captured
    ON orderbook_snapshots (code, captured_at DESC, board, level);
