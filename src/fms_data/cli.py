"""CLI for FirstMetroSec local SQLite ingestion."""

from __future__ import annotations

import argparse
from pathlib import Path

from .analytics import analyze_stock_trends
from .db import (
    DEFAULT_DB_PATH,
    connect,
    init_db,
    track_ingestion_run,
    upsert_broker_activity,
    upsert_consensus,
    upsert_daily_quote,
    upsert_disclosures,
    upsert_dividends,
    upsert_financial_metrics,
    upsert_instrument,
    upsert_ohlcv_bars,
    upsert_orderbook_snapshots,
    upsert_volume_profile,
)
from .parsers.disclosures import parse_disclosures_json
from .parsers.excel_company import parse_company_matrix_xlsx, parse_div_history_xlsx
from .parsers.microstructure import (
    parse_buyers_sellers,
    parse_orderbook,
    parse_volume_review,
)
from .parsers.ohlcv import parse_ohlcv_json
from .parsers.snapshot import parse_snapshot_json
from .server import serve_ui


def ingest_raw_dir(db_path: Path, code: str, raw_dir: Path) -> dict[str, int]:
    """Ingest all recognized Tier 1 files for `code` from `raw_dir` into SQLite."""
    ticker = code.upper()
    init_db(db_path)
    summary: dict[str, int] = {}

    with connect(db_path) as conn:
        # 1. Snapshot (instruments + daily_quotes + consensus_snapshots)
        snap_path = raw_dir / "snapshot.json"
        if snap_path.exists():
            with track_ingestion_run(conn, "snapshot", ticker, snap_path) as run:
                inst, quote, consensus = parse_snapshot_json(snap_path, code=ticker)
                count = upsert_instrument(conn, inst)
                if quote:
                    count += upsert_daily_quote(conn, quote)
                if consensus:
                    count += upsert_consensus(conn, consensus)
                run["rows_upserted"] = count
                summary["snapshot"] = count

        # 2. Valuation (.xlsx)
        val_path = raw_dir / "valuation.xlsx"
        if val_path.exists():
            with track_ingestion_run(conn, "valuation", ticker, val_path) as run:
                rows = parse_company_matrix_xlsx(val_path, code=ticker, statement_group="valuation")
                count = upsert_financial_metrics(conn, rows)
                run["rows_upserted"] = count
                summary["valuation"] = count

        # 3. Financials (.xlsx)
        fin_path = raw_dir / "financials.xlsx"
        if fin_path.exists():
            with track_ingestion_run(conn, "financials", ticker, fin_path) as run:
                rows = parse_company_matrix_xlsx(fin_path, code=ticker, statement_group="financials")
                count = upsert_financial_metrics(conn, rows)
                run["rows_upserted"] = count
                summary["financials"] = count

        # 4. Div History (.xlsx)
        div_path = raw_dir / "div_history.xlsx"
        if div_path.exists():
            with track_ingestion_run(conn, "dividends", ticker, div_path) as run:
                rows = parse_div_history_xlsx(div_path, code=ticker)
                count = upsert_dividends(conn, rows)
                run["rows_upserted"] = count
                summary["dividends"] = count

        # 5. Disclosures (.json)
        for disc_name in ("disclosures.json", "disclosures_raw.json"):
            disc_path = raw_dir / disc_name
            if disc_path.exists():
                with track_ingestion_run(conn, "disclosures", ticker, disc_path) as run:
                    rows = parse_disclosures_json(disc_path, code=ticker)
                    count = upsert_disclosures(conn, rows)
                    run["rows_upserted"] = count
                    summary["disclosures"] = count
                break

        # 6. Historical OHLCV (.json)
        for fname, tf in (
            ("ohlcv_day.json", "DAY"),
            ("ohlcv_wk.json", "WK"),
            ("ohlcv_month.json", "MONTH"),
            ("ohlcv_min.json", "MIN"),
        ):
            ohlcv_path = raw_dir / fname
            if ohlcv_path.exists():
                dataset = f"ohlcv_{tf.lower()}"
                with track_ingestion_run(conn, dataset, ticker, ohlcv_path) as run:
                    rows = parse_ohlcv_json(ohlcv_path, code=ticker, timeframe=tf)
                    count = upsert_ohlcv_bars(conn, rows)
                    run["rows_upserted"] = count
                    summary[dataset] = count

        # 7. Tier 2: Buyers & Sellers (Broker Activity)
        for bs_name in ("buyers_sellers.json", "buyers_sellers.xml", "buyers_sellers.raw.txt"):
            bs_path = raw_dir / bs_name
            if bs_path.exists():
                with track_ingestion_run(conn, "broker_activity", ticker, bs_path) as run:
                    rows = parse_buyers_sellers(bs_path, code=ticker)
                    count = upsert_broker_activity(conn, rows)
                    run["rows_upserted"] = count
                    summary["broker_activity"] = count
                break

        # 8. Tier 2: Volume Review (Price-Level Volume Profile)
        vr_path = raw_dir / "volume_review.json"
        if vr_path.exists():
            with track_ingestion_run(conn, "volume_profile", ticker, vr_path) as run:
                rows = parse_volume_review(vr_path, code=ticker)
                count = upsert_volume_profile(conn, rows)
                run["rows_upserted"] = count
                summary["volume_profile"] = count

        # 9. Tier 2: Order Book Depth Snapshot
        ob_path = raw_dir / "orderbook.json"
        if ob_path.exists():
            with track_ingestion_run(conn, "orderbook", ticker, ob_path) as run:
                rows = parse_orderbook(ob_path, code=ticker)
                count = upsert_orderbook_snapshots(conn, rows)
                run["rows_upserted"] = count
                summary["orderbook"] = count

    return summary


def cmd_init(args: argparse.Namespace) -> None:
    db_path = init_db(args.db)
    print(f"Initialized SQLite database at {db_path}")


def cmd_ingest(args: argparse.Namespace) -> None:
    summary = ingest_raw_dir(Path(args.db), args.code, Path(args.raw_dir))
    if not summary:
        print(f"No recognized files found in {args.raw_dir}")
        return
    print(f"Ingested {args.code.upper()} from {args.raw_dir} -> {args.db}:")
    for dataset, count in summary.items():
        print(f"  - {dataset}: {count} rows upserted")


def cmd_status(args: argparse.Namespace) -> None:
    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Database does not exist at {db_path}. Run `fms init` first.")
        return

    tables = [
        "instruments",
        "daily_quotes",
        "ohlcv_bars",
        "financial_metrics",
        "dividends",
        "disclosures",
        "consensus_snapshots",
        "broker_activity_daily",
        "volume_profile_daily",
        "orderbook_snapshots",
        "ingestion_runs",
    ]
    with connect(db_path) as conn:
        print(f"Database: {db_path}")
        print("\nTable row counts:")
        for t in tables:
            cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"  - {t}: {cnt}")

        print("\nOHLCV coverage by ticker & timeframe:")
        for row in conn.execute(
            """
            SELECT code, timeframe, COUNT(*) AS bars, MIN(bar_ts) AS first_bar, MAX(bar_ts) AS last_bar
            FROM ohlcv_bars
            GROUP BY code, timeframe
            ORDER BY code, timeframe
            """
        ):
            print(
                f"  - {row['code']} [{row['timeframe']}]: {row['bars']} bars "
                f"({row['first_bar']} -> {row['last_bar']})"
            )


def cmd_query(args: argparse.Namespace) -> None:
    ticker = args.code.upper()
    with connect(args.db) as conn:
        inst = conn.execute("SELECT * FROM instruments WHERE code = ?", (ticker,)).fetchone()
        if not inst:
            print(f"No instrument found for {ticker}")
            return

        print(f"=== {inst['code']} — {inst['name']} ({inst['sector']}) ===")
        print(
            f"Shares: {inst['shares_outstanding']:,} | Market Cap: PHP {inst['market_cap']:,.0f} | "
            f"TTM EPS: {inst['ttm_eps']} | TTM P/E: {inst['ttm_pe']} | Div Yield: {inst['ttm_dividend_yield_pct']}%"
        )

        quote = conn.execute(
            "SELECT * FROM daily_quotes WHERE code = ? ORDER BY trade_date DESC LIMIT 1",
            (ticker,),
        ).fetchone()
        if quote:
            print(
                f"Latest Quote ({quote['trade_date']}): Last {quote['last_price']} "
                f"({quote['diff']:+.2f} / {quote['pct_change']:+.2f}%), "
                f"O/H/L {quote['open']}/{quote['high']}/{quote['low']}, "
                f"VWAP {quote['vwap']}, Vol {quote['volume']:,}"
            )

        cons = conn.execute(
            "SELECT * FROM consensus_snapshots WHERE code = ? ORDER BY as_of_date DESC LIMIT 1",
            (ticker,),
        ).fetchone()
        if cons:
            print(
                f"Consensus ({cons['as_of_date']}): {cons['rating']} ({cons['rating_label']}) | "
                f"Target Low/Avg/High: {cons['target_low']} / {cons['target_avg']} / {cons['target_high']}"
            )

        print("\nLatest 5 daily OHLCV bars:")
        for row in conn.execute(
            """
            SELECT bar_ts, open, high, low, close, volume
            FROM ohlcv_bars
            WHERE code = ? AND timeframe = '1d'
            ORDER BY bar_ts DESC LIMIT 5
            """,
            (ticker,),
        ):
            print(
                f"  {row['bar_ts']}: O={row['open']} H={row['high']} "
                f"L={row['low']} C={row['close']} V={row['volume']:,}"
            )

        print("\nLatest 5 dividends:")
        for row in conn.execute(
            """
            SELECT ex_date, div_type, cash_amount, payable_date
            FROM dividends
            WHERE code = ?
            ORDER BY ex_date DESC LIMIT 5
            """,
            (ticker,),
        ):
            print(
                f"  ex={row['ex_date']} | {row['div_type']} | "
                f"cash={row['cash_amount']} | payable={row['payable_date']}"
            )

        print("\nLatest 5 disclosures:")
        for row in conn.execute(
            """
            SELECT published_at, disclosure_type, headline
            FROM disclosures
            WHERE code = ?
            ORDER BY published_at DESC LIMIT 5
            """,
            (ticker,),
        ):
            print(f"  {row['published_at']} [{row['disclosure_type']}] {row['headline']}")


def cmd_ui(args: argparse.Namespace) -> None:
    serve_ui(db_path=args.db, host=args.host, port=args.port)


def cmd_analyze(args: argparse.Namespace) -> None:
    res = analyze_stock_trends(args.db, args.code, timeframe=args.tf)
    if "error" in res:
        print(f"Cannot analyze {args.code.upper()}: {res['error']}")
        return

    print(
        f"=== {res['code']} Trend & Signal Analysis ({res['timeframe']}, as of {res['as_of_date']}) ==="
    )
    print(
        f"Stance: {res['stance']} | Score: {res['composite_score']:+.1f} / 100 | "
        f"Ref Price: PHP {res['ref_price']:.2f} "
        f"(Bullish: {res['bullish_count']}, Neutral: {res['neutral_count']}, Bearish: {res['bearish_count']})"
    )
    lv = res["levels"]
    print(
        f"Key Levels: 20D Support PHP {lv['support_20d']:.2f} | 20D Resistance PHP {lv['resistance_20d']:.2f} | "
        f"ATR Stop Ref PHP {lv['atr_stop_ref']:.2f} | ATR Target Ref PHP {lv['atr_target_ref']:.2f}"
    )
    print("\nIndicator Scorecard:")
    for f in res["factors"]:
        print(f"  - [{f['signal']:7s}] {f['name']}: {f['value']} — {f['detail']}")
    if res["recent_signals"]:
        print("\nRecent Historical Crossovers:")
        for ev in res["recent_signals"][:5]:
            print(f"  - {ev['date']} [{ev['action']:4s}] @ PHP {ev['price']:.2f}: {ev['trigger']}")
    print(f"\nNote: {res['disclaimer']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fms", description="FirstMetroSec local SQLite CLI")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="Path to SQLite database")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize the SQLite schema")
    p_init.set_defaults(func=cmd_init)

    p_ingest = sub.add_parser("ingest", help="Ingest a raw capture directory for a ticker")
    p_ingest.add_argument("--code", required=True, help="PSE stock code, e.g. JFC")
    p_ingest.add_argument("--raw-dir", required=True, help="Directory with raw .xlsx/.json files")
    p_ingest.set_defaults(func=cmd_ingest)

    p_status = sub.add_parser("status", help="Show database row counts and OHLCV coverage")
    p_status.set_defaults(func=cmd_status)

    p_query = sub.add_parser("query", help="Print a summary for a ticker")
    p_query.add_argument("code", help="PSE stock code, e.g. JFC")
    p_query.set_defaults(func=cmd_query)

    p_ui = sub.add_parser("ui", help="Start the local web dashboard")
    p_ui.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    p_ui.add_argument("--port", type=int, default=8765, help="Port number (default: 8765)")
    p_ui.set_defaults(func=cmd_ui)

    p_analyze = sub.add_parser("analyze", help="Analyze trend and buy/sell signals for a ticker")
    p_analyze.add_argument("code", help="PSE stock code, e.g. JFC")
    p_analyze.add_argument("--tf", default="1d", choices=["1d", "1w", "1mo"], help="OHLCV timeframe")
    p_analyze.set_defaults(func=cmd_analyze)

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
