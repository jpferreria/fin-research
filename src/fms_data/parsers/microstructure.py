"""Parsers for Tier 2 FirstMetroSec microstructure datasets:
- Buyers & Sellers (qbns.asp XML or structured JSON)
- Volume Review (price-level volume profile JSON)
- Order Book depth snapshots (JSON)
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .numbers import parse_fms_date, parse_number


def _infer_date_from_path(path: Path) -> str:
    """Use parent directory name if it looks like YYYY-MM-DD, else empty string."""
    parent = path.parent.name
    if len(parent) == 10 and parent[4] == "-" and parent[7] == "-":
        return parent
    return ""


def parse_buyers_sellers(
    path: Path | str,
    code: str | None = None,
    trade_date: str | None = None,
) -> list[dict[str, Any]]:
    """Parse Top 10 Buyers & Sellers from qbns.asp XML or structured JSON."""
    file_path = Path(path)
    raw_text = file_path.read_text(encoding="utf-8").strip()
    inferred_date = parse_fms_date(trade_date) or _infer_date_from_path(file_path)

    # JSON format: {"code": "JFC", "trade_date": "2026-12-01", "as_of_time": "...", "buyers": [...], "sellers": [...]}
    if raw_text.startswith("{"):
        payload = json.loads(raw_text)
        ticker = (code or payload.get("code") or "").strip().upper()
        tdate = parse_fms_date(payload.get("trade_date")) or inferred_date
        as_of = payload.get("as_of_time") or payload.get("lastupdatetime")
        rows: list[dict[str, Any]] = []
        for side, key in (("BUY", "buyers"), ("SELL", "sellers")):
            for idx, item in enumerate(payload.get(key) or [], start=1):
                broker = str(item.get("broker_code") or item.get("broker") or "").strip().upper()
                vol = parse_number(item.get("volume"), expand_suffix=False)
                if not broker or vol is None:
                    continue
                rows.append(
                    {
                        "code": ticker,
                        "trade_date": tdate,
                        "side": side,
                        "rank": int(item.get("rank") or idx),
                        "broker_code": broker,
                        "volume": int(round(vol)),
                        "value": parse_number(item.get("value"), expand_suffix=False),
                        "avg_price": parse_number(item.get("avg_price") or item.get("average"), expand_suffix=False),
                        "pct_weight": parse_number(item.get("pct_weight") or item.get("weight"), expand_suffix=False),
                        "as_of_time": as_of,
                        "source_file": file_path.name,
                    }
                )
        return rows

    # XML format from firstmetro.cdn.technistock.net/mb/qbns.asp?code=JFC
    start = raw_text.find("<tstock")
    if start == -1:
        raise ValueError(f"Unrecognized Buyers & Sellers format in {file_path}")
    root = ET.fromstring(raw_text[start:])

    sec = root.find("security")
    ticker = (code or (sec.attrib.get("code") if sec is not None else "") or "").strip().upper()
    as_of = sec.findtext("lastupdatetime", default="").strip() if sec is not None else None

    rows = []
    for side, parent_tag, broker_tag in (
        ("BUY", "buyer", "buyer2"),
        ("SELL", "seller", "seller2"),
    ):
        container = root.find(parent_tag)
        if container is None:
            continue
        for idx, item in enumerate(container.findall("item"), start=1):
            broker = (
                item.findtext(broker_tag)
                or item.findtext("broker")
                or ""
            ).strip().upper()
            vol = parse_number(item.findtext("volume"), expand_suffix=False)
            if not broker or vol is None:
                continue
            rank_attr = item.attrib.get("no", "")
            rank = int(rank_attr) if rank_attr.isdigit() else idx
            rows.append(
                {
                    "code": ticker,
                    "trade_date": inferred_date,
                    "side": side,
                    "rank": rank,
                    "broker_code": broker,
                    "volume": int(round(vol)),
                    "value": parse_number(item.findtext("value"), expand_suffix=False),
                    "avg_price": parse_number(item.findtext("average"), expand_suffix=False),
                    "pct_weight": parse_number(item.findtext("weight"), expand_suffix=False),
                    "as_of_time": as_of or None,
                    "source_file": file_path.name,
                }
            )
    return rows


def parse_volume_review(
    path: Path | str,
    code: str | None = None,
    trade_date: str | None = None,
) -> list[dict[str, Any]]:
    """Parse Volume Review price-level profile JSON."""
    file_path = Path(path)
    payload = json.loads(file_path.read_text(encoding="utf-8"))
    ticker = (code or payload.get("code") or "").strip().upper()
    tdate = parse_fms_date(trade_date or payload.get("trade_date")) or _infer_date_from_path(file_path)
    vwap = parse_number(payload.get("vwap"), expand_suffix=False)
    avg_trade = parse_number(payload.get("avg_trade_shares"), expand_suffix=False)

    rows: list[dict[str, Any]] = []
    for lvl in payload.get("levels") or payload.get("rows") or []:
        price = parse_number(lvl.get("price"), expand_suffix=False)
        vol = parse_number(lvl.get("vol_traded") or lvl.get("volume"), expand_suffix=False)
        if price is None or vol is None:
            continue
        buy_up = parse_number(lvl.get("buy_up"), expand_suffix=False)
        mid = parse_number(lvl.get("mid_price"), expand_suffix=False)
        sell_down = parse_number(lvl.get("sell_down"), expand_suffix=False)
        trades = parse_number(lvl.get("trades"), expand_suffix=False)
        rows.append(
            {
                "code": ticker,
                "trade_date": tdate,
                "price": price,
                "vol_traded": int(round(vol)),
                "pct_share": parse_number(lvl.get("pct_share"), expand_suffix=False),
                "buy_up": int(round(buy_up)) if buy_up is not None else 0,
                "mid_price": int(round(mid)) if mid is not None else 0,
                "sell_down": int(round(sell_down)) if sell_down is not None else 0,
                "trades": int(round(trades)) if trades is not None else None,
                "vwap": vwap,
                "avg_trade_shares": avg_trade,
                "source_file": file_path.name,
            }
        )
    return rows


def parse_orderbook(path: Path | str, code: str | None = None) -> list[dict[str, Any]]:
    """Parse Order Book depth snapshot JSON."""
    file_path = Path(path)
    payload = json.loads(file_path.read_text(encoding="utf-8"))
    ticker = (code or payload.get("code") or "").strip().upper()
    captured_at = str(payload.get("captured_at") or "").strip()
    board = str(payload.get("board") or "NORMAL").strip().upper()

    rows: list[dict[str, Any]] = []
    for idx, lvl in enumerate(payload.get("levels") or [], start=1):
        bid_orders = parse_number(lvl.get("bid_orders"), expand_suffix=False)
        bid_vol = parse_number(lvl.get("bid_vol"), expand_suffix=False)
        ask_vol = parse_number(lvl.get("ask_vol"), expand_suffix=False)
        ask_orders = parse_number(lvl.get("ask_orders"), expand_suffix=False)
        rows.append(
            {
                "code": ticker,
                "captured_at": captured_at,
                "board": board,
                "level": int(lvl.get("level") or idx),
                "bid_orders": int(round(bid_orders)) if bid_orders is not None else None,
                "bid_vol": int(round(bid_vol)) if bid_vol is not None else None,
                "bid_price": parse_number(lvl.get("bid_price"), expand_suffix=False),
                "ask_price": parse_number(lvl.get("ask_price"), expand_suffix=False),
                "ask_vol": int(round(ask_vol)) if ask_vol is not None else None,
                "ask_orders": int(round(ask_orders)) if ask_orders is not None else None,
                "source_file": file_path.name,
            }
        )
    return rows
