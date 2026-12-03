# fms-data

Local SQLite ingestion pipeline for Philippine Stock Exchange (PSE) data exported and captured from FirstMetroSec (`my.firstmetrosec.com.ph`), starting with **JFC (Jollibee Foods Corporation)** and extensible to any PSE ticker.

## Quickstart

```bash
uv sync --extra dev --no-editable
uv run --no-sync fms init
uv run --no-sync fms ingest --code JFC --raw-dir data/raw/JFC/2026-12-01
uv run --no-sync fms status
uv run --no-sync fms query JFC
uv run --no-sync fms ui --port 8765
uv run --no-sync pytest -v
```
