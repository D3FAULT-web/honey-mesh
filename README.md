# Honey Mesh

[![CI](https://github.com/D3FAULT-web/honey-mesh/actions/workflows/ci.yml/badge.svg)](https://github.com/D3FAULT-web/honey-mesh/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776ab)
![License](https://img.shields.io/badge/license-MIT-31bca6)

A local correlator for exported decoy telemetry. Find source addresses observed by multiple sensors in the same five-minute UTC window. No outbound enrichment, active probing or automated blocking.

![Honey Mesh blueprint](cover_article.png)

## Quickstart

From the extracted repository root on Linux or Windows with Docker Desktop in Linux container mode, run the following commands.

```sh
docker compose up -d
docker compose exec mesh python cli.py load --simulate --count 50000
docker compose exec mesh python cli.py report --mode simulation --json
docker compose exec mesh python cli.py status
```

Open http://127.0.0.1:8000 and select **Simulation**. A fresh run gives 50,000 events, 200 addresses and 5,000 cases. The dashboard polls every five seconds. Switch back to **Primary** to investigate imports. Stop with `docker compose down`. The named volume persists across restarts.

![CLI demonstration](cli_demo.gif)

## Data flow

```mermaid
flowchart TD
  A[JSONL exports] --> C[Async producers]
  B[Deterministic simulator] --> C
  C --> D[Four batch queue]
  D --> E[Validation and field selection]
  E --> F[SQLite transaction]
  F --> G[Unique events]
  G --> H[Recompute affected clusters]
  H --> I[Read snapshot]
  I --> J[CLI JSON]
  I --> K[FastAPI and HTMX dashboard]
```

## Import sensor exports

Provide UTF-8 JSON Lines with one object per line, up to 16 KiB including newline. This illustrative Cowrie-style record shows the accepted subset.

```json
{"timestamp":"2026-01-01T12:30:10Z","sensor":"relay","src_ip":"192.0.2.14","eventid":"cowrie.session.connect","dst_port":22,"session":"abc123"}
```

| Field | Contract |
| --- | --- |
| timestamp | ISO 8601 with offset, year 2000 through 2099 |
| src_ip | IPv4 or IPv6 without a zone ID |
| sensor, eventid | Required labels of 1–64 ASCII letters, digits, dots, colons, underscores or hyphens |
| session | Optional session label |
| dst_port | Optional integer from 0 to 65535, zero means unknown |

Map other formats upstream. Use stable, distinct sensor names. Exclude unrelated diagnostics. Supply up to eight files by repeating `--file`. Import closed files and check the rejected count. Oversize and malformed records count as rejected. Additional fields are discarded.

```sh
docker compose cp ./sensor.jsonl mesh:/tmp/sensor.jsonl
docker compose exec mesh python cli.py load --file /tmp/sensor.jsonl --json
docker compose exec mesh python cli.py report --json
docker compose exec --user 0 mesh rm /tmp/sensor.jsonl
```

## Native setup

Create a virtual environment with `python -m venv .venv` using Python 3.12. Activate with `source .venv/bin/activate` on Linux or `.\.venv\Scripts\Activate.ps1` in PowerShell.

```sh
python -m pip install -r requirements.txt
python cli.py load --file edge.jsonl --file vault.jsonl --json
python cli.py report --json
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Run CLI commands from a second terminal in the same directory. Set MESH_DB consistently for a custom database location. The default local file is data/mesh.db. Native and container stores are independent.

## Operation and boundaries

- GET /health checks database access. GET /api/report?mode=primary returns all-time totals, the last 24 occupied buckets and 30 recent cases. Use simulation for generated data. Bucket times are Unix seconds. First and last observations use Unix microseconds.
- Four unique events and two distinct sensors in one source window qualify. The same address can generate multiple cases. The rule counts events across all kinds. Shared egress, clock skew and fixed window boundaries affect interpretation.
- The event key uses mode, normalized time, address, sensor, kind, port and session. Rows differing only in omitted fields collapse. Each batch commits independently. Replay after interruption to fill gaps.
- Keep the unauthenticated dashboard on loopback. Protect the database and source files as sensitive data. Use a private authenticated TLS proxy before granting remote access. CDN scripts run in the dashboard context. Vendor reviewed assets for sensitive deployments. Without CDN access basic styles, table, counts and polling remain available.
- Monitor disk growth and archive the store during planned downtime with all writers and readers stopped. Include any WAL and SHM sidecars. Retention is manual. Historical totals scan clusters and very busy source windows increase recomputation cost.

## Verification

```sh
python -m pytest -q
python benchmark.py
python render_visuals.py
```

The benchmark uses a separate temporary database. The renderer captures CLI output in a fresh store and creates the blueprint and animated GIF using Pillow. The optional editorial photograph and generation prompt are in editorial.png and COVER.md. See article.md for the walkthrough. MIT licensed.
