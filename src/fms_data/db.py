"""SQLite database initialization, upsert helpers, and ingestion run auditing."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Sequence

DEFAULT_DB_PATH = Path("data/fms.db")
DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(db_path: Path | str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db(
    db_path: Path | str = DEFAULT_DB_PATH,
    schema_path: Path | str = DEFAULT_SCHEMA_PATH,
) -> Path:
    path = Path(db_path)
    schema_sql = Path(schema_path).read_text(encoding="utf-8")
    with connect(path) as conn:
        conn.executescript(schema_sql)
    return path


@contextmanager
def track_ingestion_run(
    conn: sqlite3.Connection,
    dataset: str,
    code: str,
    source_path: str | Path | None = None,
) -> Iterator[dict[str, Any]]:
    started_at = utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO ingestion_runs (started_at, dataset, code, source_path, rows_upserted, status)
        VALUES (?, ?, ?, ?, 0, 'running')
        """,
        (started_at, dataset, code, str(source_path) if source_path else None),
    )
    run_id = cur.lastrowid
    conn.commit()
    state: dict[str, Any] = {"run_id": run_id, "rows_upserted": 0}
    try:
        yield state
    except Exception as exc:
        conn.execute(
            """
            UPDATE ingestion_runs
            SET finished_at = ?, rows_upserted = ?, status = 'error', error_message = ?
            WHERE run_id = ?
            """,
            (utc_now_iso(), state["rows_upserted"], str(exc), run_id),
        )
        conn.commit()
        raise
    else:
        conn.execute(
            """
            UPDATE ingestion_runs
            SET finished_at = ?, rows_upserted = ?, status = 'success'
            WHERE run_id = ?
            """,
            (utc_now_iso(), state["rows_upserted"], run_id),
        )
        conn.commit()


def ensure_instrument(conn: sqlite3.Connection, code: str, name: str | None = None) -> None:
    conn.execute(
        """
        INSERT INTO instruments (code, name, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(code) DO NOTHING
        """,
        (code, name or code, utc_now_iso()),
    )


def upsert_instrument(conn: sqlite3.Connection, record: dict[str, Any]) -> int:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO instruments (
            code, name, sector, par_value, shares_outstanding, free_float_shares,
            foreign_available, market_cap, ttm_eps, ttm_pe, pb_ratio, ps_ratio,
            ttm_dividend_php, ttm_dividend_yield_pct, last_dividend_date,
            report_date, earnings_period, website, incorporation_date,
            annual_meeting, transfer_agent, address, tel, fax, email, updated_at
        ) VALUES (
            :code, :name, :sector, :par_value, :shares_outstanding, :free_float_shares,
            :foreign_available, :market_cap, :ttm_eps, :ttm_pe, :pb_ratio, :ps_ratio,
            :ttm_dividend_php, :ttm_dividend_yield_pct, :last_dividend_date,
            :report_date, :earnings_period, :website, :incorporation_date,
            :annual_meeting, :transfer_agent, :address, :tel, :fax, :email, :updated_at
        )
        ON CONFLICT(code) DO UPDATE SET
            name = excluded.name,
            sector = COALESCE(excluded.sector, instruments.sector),
            par_value = COALESCE(excluded.par_value, instruments.par_value),
            shares_outstanding = COALESCE(excluded.shares_outstanding, instruments.shares_outstanding),
            free_float_shares = COALESCE(excluded.free_float_shares, instruments.free_float_shares),
            foreign_available = COALESCE(excluded.foreign_available, instruments.foreign_available),
            market_cap = COALESCE(excluded.market_cap, instruments.market_cap),
            ttm_eps = COALESCE(excluded.ttm_eps, instruments.ttm_eps),
            ttm_pe = COALESCE(excluded.ttm_pe, instruments.ttm_pe),
            pb_ratio = COALESCE(excluded.pb_ratio, instruments.pb_ratio),
            ps_ratio = COALESCE(excluded.ps_ratio, instruments.ps_ratio),
            ttm_dividend_php = COALESCE(excluded.ttm_dividend_php, instruments.ttm_dividend_php),
            ttm_dividend_yield_pct = COALESCE(excluded.ttm_dividend_yield_pct, instruments.ttm_dividend_yield_pct),
            last_dividend_date = COALESCE(excluded.last_dividend_date, instruments.last_dividend_date),
            report_date = COALESCE(excluded.report_date, instruments.report_date),
            earnings_period = COALESCE(excluded.earnings_period, instruments.earnings_period),
            website = COALESCE(excluded.website, instruments.website),
            incorporation_date = COALESCE(excluded.incorporation_date, instruments.incorporation_date),
            annual_meeting = COALESCE(excluded.annual_meeting, instruments.annual_meeting),
            transfer_agent = COALESCE(excluded.transfer_agent, instruments.transfer_agent),
            address = COALESCE(excluded.address, instruments.address),
            tel = COALESCE(excluded.tel, instruments.tel),
            fax = COALESCE(excluded.fax, instruments.fax),
            email = COALESCE(excluded.email, instruments.email),
            updated_at = excluded.updated_at
        """,
        {**record, "updated_at": record.get("updated_at") or now},
    )
    return 1


def upsert_daily_quote(conn: sqlite3.Connection, record: dict[str, Any]) -> int:
    ensure_instrument(conn, record["code"])
    conn.execute(
        """
        INSERT INTO daily_quotes (
            code, trade_date, prev_close, open, high, low, last_price, diff,
            pct_change, vwap, price_range, volume, value, cross_value,
            block_value, trades, ceiling_price, floor_price, projected,
            week52_high, week52_low, status, captured_at
        ) VALUES (
            :code, :trade_date, :prev_close, :open, :high, :low, :last_price, :diff,
            :pct_change, :vwap, :price_range, :volume, :value, :cross_value,
            :block_value, :trades, :ceiling_price, :floor_price, :projected,
            :week52_high, :week52_low, :status, :captured_at
        )
        ON CONFLICT(code, trade_date) DO UPDATE SET
            prev_close = excluded.prev_close,
            open = excluded.open,
            high = excluded.high,
            low = excluded.low,
            last_price = excluded.last_price,
            diff = excluded.diff,
            pct_change = excluded.pct_change,
            vwap = excluded.vwap,
            price_range = excluded.price_range,
            volume = excluded.volume,
            value = excluded.value,
            cross_value = excluded.cross_value,
            block_value = excluded.block_value,
            trades = excluded.trades,
            ceiling_price = excluded.ceiling_price,
            floor_price = excluded.floor_price,
            projected = excluded.projected,
            week52_high = excluded.week52_high,
            week52_low = excluded.week52_low,
            status = excluded.status,
            captured_at = excluded.captured_at
        """,
        record,
    )
    return 1


def upsert_consensus(conn: sqlite3.Connection, record: dict[str, Any]) -> int:
    ensure_instrument(conn, record["code"])
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO consensus_snapshots (
            code, as_of_date, rating, rating_label, target_low, target_avg,
            target_high, last_price, potential_pct, ingested_at
        ) VALUES (
            :code, :as_of_date, :rating, :rating_label, :target_low, :target_avg,
            :target_high, :last_price, :potential_pct, :ingested_at
        )
        ON CONFLICT(code, as_of_date) DO UPDATE SET
            rating = excluded.rating,
            rating_label = excluded.rating_label,
            target_low = excluded.target_low,
            target_avg = excluded.target_avg,
            target_high = excluded.target_high,
            last_price = excluded.last_price,
            potential_pct = excluded.potential_pct,
            ingested_at = excluded.ingested_at
        """,
        {**record, "ingested_at": record.get("ingested_at") or now},
    )
    return 1


def upsert_ohlcv_bars(conn: sqlite3.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    ensure_instrument(conn, rows[0]["code"])
    now = utc_now_iso()
    payload = [{**r, "ingested_at": r.get("ingested_at") or now} for r in rows]
    conn.executemany(
        """
        INSERT INTO ohlcv_bars (
            code, timeframe, bar_ts, open, high, low, close, volume, value, source, ingested_at
        ) VALUES (
            :code, :timeframe, :bar_ts, :open, :high, :low, :close, :volume, :value, :source, :ingested_at
        )
        ON CONFLICT(code, timeframe, bar_ts) DO UPDATE SET
            open = excluded.open,
            high = excluded.high,
            low = excluded.low,
            close = excluded.close,
            volume = excluded.volume,
            value = COALESCE(excluded.value, ohlcv_bars.value),
            source = excluded.source,
            ingested_at = excluded.ingested_at
        """,
        payload,
    )
    return len(payload)


def upsert_financial_metrics(conn: sqlite3.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    ensure_instrument(conn, rows[0]["code"])
    now = utc_now_iso()
    payload = [{**r, "ingested_at": r.get("ingested_at") or now} for r in rows]
    conn.executemany(
        """
        INSERT INTO financial_metrics (
            code, fiscal_year, statement_group, section, metric_name,
            metric_value, raw_value, unit, source_file, ingested_at
        ) VALUES (
            :code, :fiscal_year, :statement_group, :section, :metric_name,
            :metric_value, :raw_value, :unit, :source_file, :ingested_at
        )
        ON CONFLICT(code, fiscal_year, statement_group, section, metric_name) DO UPDATE SET
            metric_value = excluded.metric_value,
            raw_value = excluded.raw_value,
            unit = excluded.unit,
            source_file = excluded.source_file,
            ingested_at = excluded.ingested_at
        """,
        payload,
    )
    return len(payload)


def upsert_dividends(conn: sqlite3.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    ensure_instrument(conn, rows[0]["code"])
    now = utc_now_iso()
    payload = [{**r, "ingested_at": r.get("ingested_at") or now} for r in rows]
    conn.executemany(
        """
        INSERT INTO dividends (
            code, ex_date, div_type, year, cash_amount, stock_pct,
            splits, rights, record_date, payable_date, source_file, ingested_at
        ) VALUES (
            :code, :ex_date, :div_type, :year, :cash_amount, :stock_pct,
            :splits, :rights, :record_date, :payable_date, :source_file, :ingested_at
        )
        ON CONFLICT(code, ex_date, div_type) DO UPDATE SET
            year = excluded.year,
            cash_amount = excluded.cash_amount,
            stock_pct = excluded.stock_pct,
            splits = excluded.splits,
            rights = excluded.rights,
            record_date = excluded.record_date,
            payable_date = excluded.payable_date,
            source_file = excluded.source_file,
            ingested_at = excluded.ingested_at
        """,
        payload,
    )
    return len(payload)


def upsert_disclosures(conn: sqlite3.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    ensure_instrument(conn, rows[0]["code"])
    now = utc_now_iso()
    payload = [{**r, "ingested_at": r.get("ingested_at") or now} for r in rows]
    conn.executemany(
        """
        INSERT INTO disclosures (
            code, published_at, disclosure_type, headline, category, source_file, ingested_at
        ) VALUES (
            :code, :published_at, :disclosure_type, :headline, :category, :source_file, :ingested_at
        )
        ON CONFLICT(code, published_at, disclosure_type, headline) DO UPDATE SET
            category = excluded.category,
            source_file = excluded.source_file,
            ingested_at = excluded.ingested_at
        """,
        payload,
    )
    return len(payload)


def upsert_volume_profile(conn: sqlite3.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    ensure_instrument(conn, rows[0]["code"])
    now = utc_now_iso()
    payload = [{**r, "ingested_at": r.get("ingested_at") or now} for r in rows]
    conn.executemany(
        """
        INSERT INTO volume_profile_daily (
            code, trade_date, price, vol_traded, pct_share, buy_up, mid_price,
            sell_down, trades, vwap, avg_trade_shares, source_file, ingested_at
        ) VALUES (
            :code, :trade_date, :price, :vol_traded, :pct_share, :buy_up, :mid_price,
            :sell_down, :trades, :vwap, :avg_trade_shares, :source_file, :ingested_at
        )
        ON CONFLICT(code, trade_date, price) DO UPDATE SET
            vol_traded = excluded.vol_traded,
            pct_share = excluded.pct_share,
            buy_up = excluded.buy_up,
            mid_price = excluded.mid_price,
            sell_down = excluded.sell_down,
            trades = excluded.trades,
            vwap = excluded.vwap,
            avg_trade_shares = excluded.avg_trade_shares,
            source_file = excluded.source_file,
            ingested_at = excluded.ingested_at
        """,
        payload,
    )
    return len(payload)


def upsert_broker_activity(conn: sqlite3.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    ensure_instrument(conn, rows[0]["code"])
    now = utc_now_iso()
    payload = [{**r, "ingested_at": r.get("ingested_at") or now} for r in rows]
    conn.executemany(
        """
        INSERT INTO broker_activity_daily (
            code, trade_date, side, rank, broker_code, volume, value,
            avg_price, pct_weight, as_of_time, source_file, ingested_at
        ) VALUES (
            :code, :trade_date, :side, :rank, :broker_code, :volume, :value,
            :avg_price, :pct_weight, :as_of_time, :source_file, :ingested_at
        )
        ON CONFLICT(code, trade_date, side, broker_code) DO UPDATE SET
            rank = excluded.rank,
            volume = excluded.volume,
            value = excluded.value,
            avg_price = excluded.avg_price,
            pct_weight = excluded.pct_weight,
            as_of_time = excluded.as_of_time,
            source_file = excluded.source_file,
            ingested_at = excluded.ingested_at
        """,
        payload,
    )
    return len(payload)


def upsert_orderbook_snapshots(conn: sqlite3.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    ensure_instrument(conn, rows[0]["code"])
    now = utc_now_iso()
    payload = [{**r, "ingested_at": r.get("ingested_at") or now} for r in rows]
    conn.executemany(
        """
        INSERT INTO orderbook_snapshots (
            code, captured_at, board, level, bid_orders, bid_vol, bid_price,
            ask_price, ask_vol, ask_orders, source_file, ingested_at
        ) VALUES (
            :code, :captured_at, :board, :level, :bid_orders, :bid_vol, :bid_price,
            :ask_price, :ask_vol, :ask_orders, :source_file, :ingested_at
        )
        ON CONFLICT(code, captured_at, board, level) DO UPDATE SET
            bid_orders = excluded.bid_orders,
            bid_vol = excluded.bid_vol,
            bid_price = excluded.bid_price,
            ask_price = excluded.ask_price,
            ask_vol = excluded.ask_vol,
            ask_orders = excluded.ask_orders,
            source_file = excluded.source_file,
            ingested_at = excluded.ingested_at
        """,
        payload,
    )
    return len(payload)
