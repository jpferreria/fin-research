"""Local HTTP server and JSON API for the FirstMetroSec stock dashboard UI."""

from __future__ import annotations

import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .analytics import analyze_stock_trends
from .db import DEFAULT_DB_PATH, connect

WEB_DIR = Path(__file__).resolve().parent / "web"


def query_status(db_path: Path) -> dict[str, Any]:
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
        counts = {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables
        }
        coverage = [
            dict(row)
            for row in conn.execute(
                """
                SELECT code, timeframe, COUNT(*) AS bars,
                       MIN(bar_ts) AS first_bar, MAX(bar_ts) AS last_bar
                FROM ohlcv_bars
                GROUP BY code, timeframe
                ORDER BY code, timeframe
                """
            )
        ]
        runs = [
            dict(row)
            for row in conn.execute(
                """
                SELECT run_id, started_at, finished_at, dataset, code,
                       source_path, rows_upserted, status, error_message
                FROM ingestion_runs
                ORDER BY run_id DESC
                LIMIT 25
                """
            )
        ]
    return {"db_path": str(db_path), "counts": counts, "ohlcv_coverage": coverage, "runs": runs}


def query_instruments(db_path: Path) -> list[dict[str, Any]]:
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT i.code, i.name, i.sector, i.market_cap,
                   q.trade_date, q.last_price, q.diff, q.pct_change, q.status
            FROM instruments i
            LEFT JOIN daily_quotes q
              ON q.code = i.code
             AND q.trade_date = (
                 SELECT MAX(q2.trade_date) FROM daily_quotes q2 WHERE q2.code = i.code
             )
            ORDER BY i.code
            """
        ).fetchall()
    return [dict(r) for r in rows]


def query_stock_overview(db_path: Path, code: str) -> dict[str, Any] | None:
    ticker = code.upper()
    with connect(db_path) as conn:
        inst = conn.execute("SELECT * FROM instruments WHERE code = ?", (ticker,)).fetchone()
        if not inst:
            return None
        quote = conn.execute(
            "SELECT * FROM daily_quotes WHERE code = ? ORDER BY trade_date DESC LIMIT 1",
            (ticker,),
        ).fetchone()
        consensus = conn.execute(
            "SELECT * FROM consensus_snapshots WHERE code = ? ORDER BY as_of_date DESC LIMIT 1",
            (ticker,),
        ).fetchone()
        timeframes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT timeframe, COUNT(*) AS bars,
                       MIN(bar_ts) AS first_bar, MAX(bar_ts) AS last_bar
                FROM ohlcv_bars
                WHERE code = ?
                GROUP BY timeframe
                ORDER BY CASE timeframe
                    WHEN '1m' THEN 1 WHEN '1d' THEN 2 WHEN '1w' THEN 3 WHEN '1mo' THEN 4 ELSE 5
                END
                """,
                (ticker,),
            )
        ]
    return {
        "instrument": dict(inst),
        "latest_quote": dict(quote) if quote else None,
        "consensus": dict(consensus) if consensus else None,
        "timeframes": timeframes,
    }


def query_stock_ohlcv(db_path: Path, code: str, timeframe: str = "1d") -> dict[str, Any]:
    ticker = code.upper()
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT bar_ts, open, high, low, close, volume
            FROM ohlcv_bars
            WHERE code = ? AND timeframe = ?
            ORDER BY bar_ts ASC
            """,
            (ticker, timeframe),
        ).fetchall()
    return {"code": ticker, "timeframe": timeframe, "bars": [dict(r) for r in rows]}


def query_stock_financials(db_path: Path, code: str) -> dict[str, Any]:
    ticker = code.upper()
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT statement_group, section, metric_name, fiscal_year,
                   metric_value, raw_value, unit
            FROM financial_metrics
            WHERE code = ?
            ORDER BY statement_group, rowid
            """,
            (ticker,),
        ).fetchall()

    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        grp = row["statement_group"]
        entry = grouped.setdefault(grp, {"years": set(), "sections": {}})
        entry["years"].add(row["fiscal_year"])
        sec = entry["sections"].setdefault(row["section"], {})
        metric = sec.setdefault(
            row["metric_name"],
            {"metric_name": row["metric_name"], "unit": row["unit"], "values": {}, "raw": {}},
        )
        yr_key = str(row["fiscal_year"])
        metric["values"][yr_key] = row["metric_value"]
        metric["raw"][yr_key] = row["raw_value"]

    result: dict[str, Any] = {}
    for grp, data in grouped.items():
        years = sorted(data["years"], reverse=True)
        sections = [
            {"section": sec_name, "metrics": list(metrics_map.values())}
            for sec_name, metrics_map in data["sections"].items()
        ]
        result[grp] = {"years": years, "sections": sections}

    return {"code": ticker, "groups": result}


def query_stock_dividends(db_path: Path, code: str) -> dict[str, Any]:
    ticker = code.upper()
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT ex_date, div_type, year, cash_amount, stock_pct,
                   splits, rights, record_date, payable_date
            FROM dividends
            WHERE code = ?
            ORDER BY ex_date DESC
            """,
            (ticker,),
        ).fetchall()
    return {"code": ticker, "dividends": [dict(r) for r in rows]}


def query_stock_disclosures(db_path: Path, code: str) -> dict[str, Any]:
    ticker = code.upper()
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT published_at, disclosure_type, headline, category
            FROM disclosures
            WHERE code = ?
            ORDER BY published_at DESC
            """,
            (ticker,),
        ).fetchall()
    return {"code": ticker, "disclosures": [dict(r) for r in rows]}


def query_stock_microstructure(db_path: Path, code: str) -> dict[str, Any]:
    ticker = code.upper()
    with connect(db_path) as conn:
        # Latest broker activity date
        b_row = conn.execute(
            "SELECT MAX(trade_date) FROM broker_activity_daily WHERE code = ?", (ticker,)
        ).fetchone()
        broker_date = b_row[0] if b_row else None
        buyers: list[dict[str, Any]] = []
        sellers: list[dict[str, Any]] = []
        broker_as_of: str | None = None
        if broker_date:
            for r in conn.execute(
                """
                SELECT side, rank, broker_code, volume, value, avg_price, pct_weight, as_of_time
                FROM broker_activity_daily
                WHERE code = ? AND trade_date = ?
                ORDER BY side, rank
                """,
                (ticker, broker_date),
            ):
                d = dict(r)
                broker_as_of = broker_as_of or d.get("as_of_time")
                if d["side"] == "BUY":
                    buyers.append(d)
                else:
                    sellers.append(d)

        # Latest volume profile date
        v_row = conn.execute(
            "SELECT MAX(trade_date) FROM volume_profile_daily WHERE code = ?", (ticker,)
        ).fetchone()
        vp_date = v_row[0] if v_row else None
        vp_levels: list[dict[str, Any]] = []
        if vp_date:
            vp_levels = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT price, vol_traded, pct_share, buy_up, mid_price, sell_down,
                           trades, vwap, avg_trade_shares
                    FROM volume_profile_daily
                    WHERE code = ? AND trade_date = ?
                    ORDER BY price DESC
                    """,
                    (ticker, vp_date),
                )
            ]

        # Latest orderbook snapshot
        ob_row = conn.execute(
            "SELECT MAX(captured_at) FROM orderbook_snapshots WHERE code = ?", (ticker,)
        ).fetchone()
        ob_captured = ob_row[0] if ob_row else None
        ob_levels: list[dict[str, Any]] = []
        if ob_captured:
            ob_levels = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT board, level, bid_orders, bid_vol, bid_price,
                           ask_price, ask_vol, ask_orders
                    FROM orderbook_snapshots
                    WHERE code = ? AND captured_at = ?
                    ORDER BY board, level
                    """,
                    (ticker, ob_captured),
                )
            ]

    return {
        "code": ticker,
        "broker_activity": {
            "trade_date": broker_date,
            "as_of_time": broker_as_of,
            "buyers": buyers,
            "sellers": sellers,
        },
        "volume_profile": {
            "trade_date": vp_date,
            "vwap": vp_levels[0]["vwap"] if vp_levels else None,
            "avg_trade_shares": vp_levels[0]["avg_trade_shares"] if vp_levels else None,
            "levels": vp_levels,
        },
        "orderbook": {
            "captured_at": ob_captured,
            "levels": ob_levels,
        },
    }


def make_handler(db_path: Path) -> type[BaseHTTPRequestHandler]:
    class FMSRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, payload: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, file_path: Path) -> None:
            if not file_path.is_file():
                self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
                return
            mime, _ = mimetypes.guess_type(str(file_path))
            content_type = mime or "application/octet-stream"
            if content_type.startswith(("text/", "application/javascript")):
                content_type = f"{content_type}; charset=utf-8"
            body = file_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path
            params = parse_qs(parsed.query)

            if path == "/" or path == "/index.html":
                self._send_file(WEB_DIR / "index.html")
                return

            if path.startswith("/assets/"):
                rel = path.removeprefix("/assets/")
                candidate = (WEB_DIR / rel).resolve()
                if WEB_DIR.resolve() not in candidate.parents:
                    self._send_json({"error": "Forbidden"}, HTTPStatus.FORBIDDEN)
                    return
                self._send_file(candidate)
                return

            if path == "/api/status":
                self._send_json(query_status(db_path))
                return

            if path == "/api/instruments":
                self._send_json({"instruments": query_instruments(db_path)})
                return

            parts = [p for p in path.split("/") if p]
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "stocks":
                code, resource = parts[2].upper(), parts[3]
                if resource == "overview":
                    data = query_stock_overview(db_path, code)
                    if data is None:
                        self._send_json({"error": f"Unknown ticker: {code}"}, HTTPStatus.NOT_FOUND)
                        return
                    self._send_json(data)
                    return
                if resource == "ohlcv":
                    tf = (params.get("tf") or ["1d"])[0]
                    self._send_json(query_stock_ohlcv(db_path, code, tf))
                    return
                if resource == "financials":
                    self._send_json(query_stock_financials(db_path, code))
                    return
                if resource == "dividends":
                    self._send_json(query_stock_dividends(db_path, code))
                    return
                if resource == "disclosures":
                    self._send_json(query_stock_disclosures(db_path, code))
                    return
                if resource == "microstructure":
                    self._send_json(query_stock_microstructure(db_path, code))
                    return
                if resource == "signals":
                    tf = (params.get("tf") or ["1d"])[0]
                    self._send_json(analyze_stock_trends(db_path, code, timeframe=tf))
                    return

            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    return FMSRequestHandler


def create_server(
    db_path: Path | str = DEFAULT_DB_PATH,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> ThreadingHTTPServer:
    resolved = Path(db_path).resolve()
    handler = make_handler(resolved)
    return ThreadingHTTPServer((host, port), handler)


def serve_ui(
    db_path: Path | str = DEFAULT_DB_PATH,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> None:
    server = create_server(db_path=db_path, host=host, port=port)
    print(f"FMS Data UI running at http://{host}:{port}/ (db: {Path(db_path).resolve()})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down FMS Data UI.")
    finally:
        server.server_close()
