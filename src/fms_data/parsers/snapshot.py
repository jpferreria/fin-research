"""Parser for FirstMetroSec instrument profile, consensus target, and daily quote snapshot JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .numbers import parse_fms_date


def parse_snapshot_json(
    path: Path | str,
    code: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]:
    """Return (instrument_record, daily_quote_record, consensus_record) from snapshot.json."""
    file_path = Path(path)
    data = json.loads(file_path.read_text(encoding="utf-8"))

    ticker = (code or data.get("symbol") or data.get("code") or "").strip().upper()
    if not ticker:
        raise ValueError(f"Missing symbol/code in {file_path}")

    summary = data.get("company_summary") or {}
    profile = data.get("profile") or {}
    quote = data.get("quote_snapshot") or {}
    consensus = data.get("consensus_target") or {}

    instrument_record = {
        "code": ticker,
        "name": data.get("company_name") or ticker,
        "sector": data.get("sector"),
        "par_value": profile.get("par_value") or quote.get("par_value"),
        "shares_outstanding": summary.get("shares_outstanding"),
        "free_float_shares": summary.get("free_float_shares"),
        "foreign_available": summary.get("foreign_available"),
        "market_cap": summary.get("market_cap"),
        "ttm_eps": summary.get("ttm_eps"),
        "ttm_pe": summary.get("ttm_pe"),
        "pb_ratio": summary.get("pb_ratio"),
        "ps_ratio": summary.get("ps_ratio"),
        "ttm_dividend_php": summary.get("ttm_dividend_php"),
        "ttm_dividend_yield_pct": summary.get("ttm_dividend_yield_pct"),
        "last_dividend_date": parse_fms_date(summary.get("last_dividend_date")),
        "report_date": parse_fms_date(summary.get("report_date")),
        "earnings_period": summary.get("earnings_period"),
        "website": profile.get("website"),
        "incorporation_date": parse_fms_date(profile.get("incorporation_date")),
        "annual_meeting": profile.get("annual_meeting"),
        "transfer_agent": profile.get("transfer_agent"),
        "address": profile.get("address"),
        "tel": profile.get("tel"),
        "fax": profile.get("fax"),
        "email": profile.get("email"),
    }

    daily_quote_record: dict[str, Any] | None = None
    if quote and quote.get("last_trade_date"):
        daily_quote_record = {
            "code": ticker,
            "trade_date": parse_fms_date(quote["last_trade_date"]),
            "prev_close": quote.get("prev"),
            "open": quote.get("open"),
            "high": quote.get("high"),
            "low": quote.get("low"),
            "last_price": quote.get("last"),
            "diff": quote.get("diff"),
            "pct_change": quote.get("pct_change"),
            "vwap": quote.get("average_vwap"),
            "price_range": quote.get("range"),
            "volume": quote.get("volume"),
            "value": quote.get("value"),
            "cross_value": quote.get("cross"),
            "block_value": quote.get("block"),
            "trades": quote.get("trades"),
            "ceiling_price": quote.get("ceiling"),
            "floor_price": quote.get("floor"),
            "projected": quote.get("projected"),
            "week52_high": quote.get("52wk_high"),
            "week52_low": quote.get("52wk_low"),
            "status": quote.get("status"),
            "captured_at": quote.get("captured_at") or "",
        }

    consensus_record: dict[str, Any] | None = None
    if consensus and consensus.get("as_of_date"):
        consensus_record = {
            "code": ticker,
            "as_of_date": parse_fms_date(consensus["as_of_date"]),
            "rating": consensus.get("rating"),
            "rating_label": consensus.get("rating_label"),
            "target_low": consensus.get("target_low"),
            "target_avg": consensus.get("target_avg"),
            "target_high": consensus.get("target_high"),
            "last_price": consensus.get("last_price"),
            "potential_pct": consensus.get("potential_pct"),
        }

    return instrument_record, daily_quote_record, consensus_record
