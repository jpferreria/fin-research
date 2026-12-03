"""Tests for FirstMetroSec parsers and idempotent SQLite ingestion."""

from __future__ import annotations

from pathlib import Path

import pytest

from fms_data.cli import ingest_raw_dir
from fms_data.db import connect
from fms_data.parsers.disclosures import parse_disclosures_json
from fms_data.parsers.excel_company import parse_company_matrix_xlsx, parse_div_history_xlsx
from fms_data.parsers.microstructure import (
    parse_buyers_sellers,
    parse_orderbook,
    parse_volume_review,
)
from fms_data.parsers.numbers import parse_dividend_amount, parse_fms_date, parse_number
from fms_data.parsers.ohlcv import parse_ohlcv_json
from fms_data.parsers.snapshot import parse_snapshot_json

RAW_JFC_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "JFC" / "2026-12-01"


def test_parse_number_formats():
    assert parse_number("10,872") == 10872.0
    assert parse_number("(0.27)", expand_suffix=False) == pytest.approx(-0.27)
    assert parse_number("10.87B") == pytest.approx(10_870_000_000.0)
    assert parse_number("641.43M") == pytest.approx(641_430_000.0)
    assert parse_number("-6.48B") == pytest.approx(-6_480_000_000.0)
    assert parse_number("") is None
    assert parse_number("--") is None


def test_parse_dividend_amount_and_dates():
    assert parse_dividend_amount("2.11") == (2.11, False)
    assert parse_dividend_amount("0.68 (spcl)") == (0.68, True)
    assert parse_fms_date("23-Nov-2026") == "2026-11-23"
    assert parse_fms_date("20210104") == "2021-01-04"
    assert parse_fms_date("12/01/2026") == "2026-12-01"


@pytest.mark.skipif(not RAW_JFC_DIR.exists(), reason="Local raw JFC capture not present")
def test_jfc_raw_parsers():
    inst, quote, cons = parse_snapshot_json(RAW_JFC_DIR / "snapshot.json")
    assert inst["code"] == "JFC"
    assert inst["shares_outstanding"] == 1120700644
    assert quote is not None and quote["trade_date"] == "2026-12-01"
    assert cons is not None and cons["rating_label"] == "BUY"

    val_rows = parse_company_matrix_xlsx(RAW_JFC_DIR / "valuation.xlsx", "JFC", "valuation")
    assert len(val_rows) == 145
    peg_2021 = [r for r in val_rows if r["metric_name"] == "PEG Ratio" and r["fiscal_year"] == 2021]
    assert peg_2021[0]["metric_value"] == pytest.approx(-0.27)

    fin_rows = parse_company_matrix_xlsx(RAW_JFC_DIR / "financials.xlsx", "JFC", "financials")
    assert len(fin_rows) == 145
    nwc_2025 = [
        r for r in fin_rows if r["metric_name"] == "Net Working Capital" and r["fiscal_year"] == 2025
    ]
    assert nwc_2025[0]["metric_value"] == pytest.approx(-6_480_000_000.0)

    div_rows = parse_div_history_xlsx(RAW_JFC_DIR / "div_history.xlsx", "JFC")
    assert len(div_rows) == 19
    spcl = [r for r in div_rows if r["ex_date"] == "2020-11-19"]
    assert spcl[0]["div_type"] == "CASH_SPECIAL"
    assert spcl[0]["cash_amount"] == pytest.approx(0.68)

    disc_rows = parse_disclosures_json(RAW_JFC_DIR / "disclosures_raw.json", "JFC")
    assert len(disc_rows) == 50
    assert disc_rows[0]["disclosure_type"] == "13-1"
    assert disc_rows[0]["headline"].startswith("Change in Shareholdings")
    types = {r["disclosure_type"] for r in disc_rows}
    assert {"13-1", "17-12-A", "17-12-B", "POR-1", "6-1", "17-2"}.issubset(types)

    day_rows = parse_ohlcv_json(RAW_JFC_DIR / "ohlcv_day.json")
    assert len(day_rows) == 1448
    assert day_rows[0]["bar_ts"] == "2021-01-04"
    assert day_rows[-1]["bar_ts"] == "2026-11-27"
    assert all(r["high"] >= r["low"] and r["volume"] >= 0 for r in day_rows)


@pytest.mark.skipif(not RAW_JFC_DIR.exists(), reason="Local raw JFC capture not present")
def test_idempotent_end_to_end_ingest(tmp_path: Path):
    db_path = tmp_path / "test_fms.db"
    first = ingest_raw_dir(db_path, "JFC", RAW_JFC_DIR)
    second = ingest_raw_dir(db_path, "JFC", RAW_JFC_DIR)
    assert first == second

    with connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM instruments").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM daily_quotes").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM ohlcv_bars").fetchone()[0] == 1828
        assert conn.execute("SELECT COUNT(*) FROM financial_metrics").fetchone()[0] == 290
        assert conn.execute("SELECT COUNT(*) FROM dividends").fetchone()[0] == 19
        assert conn.execute("SELECT COUNT(*) FROM disclosures").fetchone()[0] == 50
        assert conn.execute("SELECT COUNT(*) FROM consensus_snapshots").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM broker_activity_daily").fetchone()[0] == 20
        # Two full runs x 9 datasets = 18 successful run audit rows
        assert (
            conn.execute("SELECT COUNT(*) FROM ingestion_runs WHERE status = 'success'").fetchone()[0]
            == 18
        )


def test_tier2_microstructure_parsers(tmp_path: Path):
    # Real captured XML for JFC Buyers & Sellers (when local raw data is present)
    if (RAW_JFC_DIR / "buyers_sellers.raw.txt").exists():
        bs_rows = parse_buyers_sellers(RAW_JFC_DIR / "buyers_sellers.raw.txt", code="JFC")
        assert len(bs_rows) == 20
        top_buyer = [r for r in bs_rows if r["side"] == "BUY" and r["rank"] == 1][0]
        assert top_buyer["broker_code"] == "UBS"
        assert top_buyer["volume"] == 116040
        assert top_buyer["trade_date"] == "2026-12-01"

    # Synthetic Volume Review JSON
    vr_file = tmp_path / "volume_review.json"
    vr_file.write_text(
        '{"code":"JFC","trade_date":"2026-12-01","vwap":148.57,"avg_trade_shares":75,'
        '"levels":[{"price":149.0,"vol_traded":53220,"pct_share":13.88,"buy_up":45620,"mid_price":0,"sell_down":7600,"trades":729}]}'
    )
    vr_rows = parse_volume_review(vr_file)
    assert len(vr_rows) == 1
    assert vr_rows[0]["price"] == pytest.approx(149.0)
    assert vr_rows[0]["buy_up"] == 45620

    # Synthetic Order Book JSON
    ob_file = tmp_path / "orderbook.json"
    ob_file.write_text(
        '{"code":"JFC","captured_at":"2026-12-01T14:45:00+08:00","board":"NORMAL",'
        '"levels":[{"level":1,"bid_orders":3,"bid_vol":410,"bid_price":149.8,"ask_price":149.9,"ask_vol":560,"ask_orders":5}]}'
    )
    ob_rows = parse_orderbook(ob_file)
    assert len(ob_rows) == 1
    assert ob_rows[0]["bid_price"] == pytest.approx(149.8)
    assert ob_rows[0]["ask_vol"] == 560
