"""Parser for FirstMetroSec historical OHLCV JSON payloads (charts-data.asp)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .numbers import parse_fms_date, parse_number

_PERIOD_MAP = {
    "MIN": "1m",
    "1M": "1m",
    "DAY": "1d",
    "1D": "1d",
    "WK": "1w",
    "WEEK": "1w",
    "1W": "1w",
    "MONTH": "1mo",
    "MO": "1mo",
    "1MO": "1mo",
}


def parse_ohlcv_json(
    path: Path | str,
    code: str | None = None,
    timeframe: str | None = None,
) -> list[dict[str, Any]]:
    """Parse charts-data.asp parallel-array JSON ({code, period, d, o, h, l, c, v})."""
    file_path = Path(path)
    payload = json.loads(file_path.read_text(encoding="utf-8"))

    ticker = (code or payload.get("code") or "").strip().upper()
    if not ticker:
        raise ValueError(f"Could not determine ticker code from {file_path}")

    raw_period = (timeframe or payload.get("period") or "").strip().upper()
    tf = _PERIOD_MAP.get(raw_period)
    if not tf:
        raise ValueError(f"Unsupported OHLCV period {raw_period!r} in {file_path}")

    dates = payload.get("d") or []
    opens = payload.get("o") or []
    highs = payload.get("h") or []
    lows = payload.get("l") or []
    closes = payload.get("c") or []
    volumes = payload.get("v") or []

    n = len(dates)
    if not (len(opens) == len(highs) == len(lows) == len(closes) == len(volumes) == n):
        raise ValueError(f"Mismatched OHLCV array lengths in {file_path}")

    rows: list[dict[str, Any]] = []
    for i in range(n):
        bar_ts = parse_fms_date(dates[i])
        o = parse_number(opens[i], expand_suffix=False)
        h = parse_number(highs[i], expand_suffix=False)
        l = parse_number(lows[i], expand_suffix=False)
        c = parse_number(closes[i], expand_suffix=False)
        v = parse_number(volumes[i], expand_suffix=False)
        if not bar_ts or None in (o, h, l, c, v):
            continue
        rows.append(
            {
                "code": ticker,
                "timeframe": tf,
                "bar_ts": bar_ts,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": int(round(v)),
                "value": None,
                "source": "firstmetrosec_chart",
            }
        )

    return rows
