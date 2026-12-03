"""Parsers for FirstMetroSec Research -> Company Excel exports (.xlsx)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl

from .numbers import parse_dividend_amount, parse_fms_date, parse_number

_VALUATION_SECTION_UNITS = {
    "Year End": "PHP",
    "Highlights": "PHP_M",
    "Per Share Data": "PHP",
    "Price Ratios": "RATIO",
    "Dividend Info": "PHP",
    "Shares Info": "SHARES_M",
}


def _infer_valuation_unit(section: str, metric_name: str) -> str:
    lower = metric_name.lower()
    if "(%)" in lower:
        return "PCT"
    if lower == "par value":
        return "PHP"
    if lower == "market capitalization":
        return "PHP_M"
    return _VALUATION_SECTION_UNITS.get(section, "UNIT")


def parse_company_matrix_xlsx(
    path: Path | str,
    code: str,
    statement_group: str,
) -> list[dict[str, Any]]:
    """Parse Valuation or Financials 5-year matrix Excel export into long-format metric rows."""
    file_path = Path(path)
    wb = openpyxl.load_workbook(file_path, data_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 3:
        return []

    # Row 2 contains fiscal year columns: [None, '2025', '2024', ...]
    header_row = rows[1]
    year_cols: list[tuple[int, int]] = []
    for idx, cell in enumerate(header_row[1:], start=1):
        if cell is None:
            continue
        text = str(cell).strip()
        if text.isdigit() and len(text) == 4:
            year_cols.append((idx, int(text)))

    records: list[dict[str, Any]] = []
    current_section = "General"

    for row in rows[2:]:
        if not row or row[0] is None:
            continue
        label = str(row[0]).strip()
        if not label:
            continue

        value_cells = [row[idx] if idx < len(row) else None for idx, _ in year_cols]
        is_section_header = all(
            c is None or str(c).strip() == "" for c in value_cells
        )
        if is_section_header:
            current_section = label
            continue

        for idx, fiscal_year in year_cols:
            raw = row[idx] if idx < len(row) else None
            raw_str = "" if raw is None else str(raw).strip()
            if statement_group == "financials":
                val = parse_number(raw_str, expand_suffix=True)
                unit = "PHP"
            else:
                val = parse_number(raw_str, expand_suffix=False)
                unit = _infer_valuation_unit(current_section, label)

            records.append(
                {
                    "code": code.upper(),
                    "fiscal_year": fiscal_year,
                    "statement_group": statement_group,
                    "section": current_section,
                    "metric_name": label,
                    "metric_value": val,
                    "raw_value": raw_str or None,
                    "unit": unit,
                    "source_file": file_path.name,
                }
            )

    return records


def parse_div_history_xlsx(path: Path | str, code: str) -> list[dict[str, Any]]:
    """Parse Research -> Company -> Div History Excel export."""
    file_path = Path(path)
    wb = openpyxl.load_workbook(file_path, data_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 3:
        return []

    headers = [str(c).strip().upper() if c is not None else "" for c in rows[1]]
    col_map = {h: i for i, h in enumerate(headers)}

    def cell(row: tuple[Any, ...], name: str) -> str:
        idx = col_map.get(name)
        if idx is None or idx >= len(row) or row[idx] is None:
            return ""
        return str(row[idx]).strip()

    records: list[dict[str, Any]] = []
    for row in rows[2:]:
        if not row or all(c is None or str(c).strip() == "" for c in row):
            continue

        ex_date = parse_fms_date(cell(row, "EX-DATE"))
        if not ex_date:
            continue

        year_str = cell(row, "YEAR")
        year = int(year_str) if year_str.isdigit() else int(ex_date[:4])
        cash_raw = cell(row, "CASH")
        stock_raw = cell(row, "STOCK")
        splits_raw = cell(row, "SPLITS") or None
        rights_raw = cell(row, "RIGHTS") or None

        cash_amount, is_special = parse_dividend_amount(cash_raw)
        stock_pct = parse_number(stock_raw, expand_suffix=False)

        if cash_amount is not None:
            div_type = "CASH_SPECIAL" if is_special else "CASH"
        elif stock_pct is not None:
            div_type = "STOCK"
        elif splits_raw:
            div_type = "SPLIT"
        elif rights_raw:
            div_type = "RIGHTS"
        else:
            div_type = "OTHER"

        records.append(
            {
                "code": code.upper(),
                "ex_date": ex_date,
                "div_type": div_type,
                "year": year,
                "cash_amount": cash_amount,
                "stock_pct": stock_pct,
                "splits": splits_raw,
                "rights": rights_raw,
                "record_date": parse_fms_date(cell(row, "RECORD DATE")),
                "payable_date": parse_fms_date(cell(row, "DATEPAYABLE")),
                "source_file": file_path.name,
            }
        )

    return records
