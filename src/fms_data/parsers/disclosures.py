"""Parser for FirstMetroSec PSE disclosures (both structured JSON and rendered table captures)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

# Matches: "11/27/2026 11:3313-1Change in Shareholdings...",
# "10/14/2026 09:0417-12-AList of Top 100...", "10/08/2026 12:07POR-1Public Ownership Report",
# or "10/06/2026 12:5617-1[Amend-3]Annual Report".
_LINE_RE = re.compile(
    r"^(?P<dt>\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2})\s*"
    r"(?P<dtype>(?:[A-Z]+-\d+|\d+-\d+(?:-[A-Z])?))\s*"
    r"(?P<headline>.+?)\s*$"
)


def _normalize_timestamp(dt_str: str) -> str:
    text = dt_str.strip()
    for fmt in ("%m/%d/%Y %H:%M", "%m/%d/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%dT%H:%M:00+08:00")
        except ValueError:
            continue
    return text


def parse_disclosures_json(path: Path | str, code: str) -> list[dict[str, Any]]:
    """Parse disclosures from either a structured JSON list or browser table capture."""
    file_path = Path(path)
    payload = json.loads(file_path.read_text(encoding="utf-8"))
    ticker = code.upper()
    records: list[dict[str, Any]] = []

    if isinstance(payload, list):
        for item in payload:
            pub = _normalize_timestamp(str(item.get("published_at") or item.get("date") or ""))
            dtype = str(item.get("disclosure_type") or item.get("type") or "").strip()
            headline = str(item.get("headline") or item.get("title") or "").strip()
            if not (pub and headline):
                continue
            records.append(
                {
                    "code": ticker,
                    "published_at": pub,
                    "disclosure_type": dtype or "UNKNOWN",
                    "headline": headline,
                    "category": str(item.get("category") or "DISCLOSURE").upper(),
                    "source_file": file_path.name,
                }
            )
        return records

    # Browser table capture shape: {"value": {"rows": ["line1\nline2\n..."]}}
    raw_rows = (payload.get("value") or {}).get("rows") or []
    lines: list[str] = []
    for chunk in raw_rows:
        if isinstance(chunk, str):
            lines.extend(l.strip() for l in chunk.splitlines() if l.strip())

    for line in lines:
        match = _LINE_RE.match(line)
        if not match:
            continue
        records.append(
            {
                "code": ticker,
                "published_at": _normalize_timestamp(match.group("dt")),
                "disclosure_type": match.group("dtype").strip(),
                "headline": match.group("headline").strip(),
                "category": "DISCLOSURE",
                "source_file": file_path.name,
            }
        )

    return records
