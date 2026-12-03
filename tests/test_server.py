"""Tests for the local HTTP server and JSON API endpoints."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.request import urlopen

import pytest

from fms_data.cli import ingest_raw_dir
from fms_data.server import create_server

RAW_JFC_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "JFC" / "2026-12-01"


@pytest.mark.skipif(not RAW_JFC_DIR.exists(), reason="Local raw JFC capture not present")
def test_server_endpoints_and_assets(tmp_path: Path):
    db_path = tmp_path / "ui_test.db"
    ingest_raw_dir(db_path, "JFC", RAW_JFC_DIR)

    server = create_server(db_path=db_path, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base = f"http://127.0.0.1:{port}"

        with urlopen(f"{base}/") as resp:
            html = resp.read().decode("utf-8")
            assert resp.status == 200
            assert 'meta name="color-scheme" content="light dark"' in html

        with urlopen(f"{base}/assets/styles.css") as resp:
            assert resp.status == 200
            assert "light-dark(" in resp.read().decode("utf-8")

        with urlopen(f"{base}/api/instruments") as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert data["instruments"][0]["code"] == "JFC"

        with urlopen(f"{base}/api/stocks/JFC/overview") as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert data["instrument"]["code"] == "JFC"
            assert data["latest_quote"]["last_price"] == 149.9

        with urlopen(f"{base}/api/stocks/JFC/ohlcv?tf=1d") as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert len(data["bars"]) == 1448

        with urlopen(f"{base}/api/stocks/JFC/financials") as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert "valuation" in data["groups"]
            assert "financials" in data["groups"]

        with urlopen(f"{base}/api/stocks/JFC/dividends") as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert len(data["dividends"]) == 19

        with urlopen(f"{base}/api/stocks/JFC/disclosures") as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert len(data["disclosures"]) == 50

        with urlopen(f"{base}/api/stocks/JFC/microstructure") as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert len(data["broker_activity"]["buyers"]) == 10
            assert len(data["broker_activity"]["sellers"]) == 10

        with urlopen(f"{base}/api/stocks/JFC/signals?tf=1d") as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert data["code"] == "JFC"
            assert data["stance"] in {"STRONG BUY", "BUY", "HOLD / WAIT", "SELL", "STRONG SELL"}
            assert -100 <= data["composite_score"] <= 100
            assert len(data["factors"]) >= 6
            assert len(data["overlays"]) == 1448
    finally:
        server.shutdown()
        server.server_close()
