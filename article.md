# When the same address reaches three decoys in five minutes

[INSERT_COVER_IMAGE]

At 12:03 UTC, a decoy records a connection. Two more events follow on the same sensor. At 12:04, a second sensor sees the same source address. An analyst looking at either log separately could easily move on. Looking at both logs together raises a useful question. What else did that address touch?

I built Honey Mesh to make that question easy to answer on a single machine. It takes JSON Lines exports from decoy sensors, groups observations by source and time, and presents a short list of cases for review. The opening example is illustrative. The measurements below come from a reproducible synthetic workload.

## What makes a case?

A case requires at least four distinct events from one source address across at least two sensors in a fixed five-minute UTC window. One hundred events on one sensor still produce zero cases. A fourth observation from a second sensor can change the result.

The distinction matters when a collector produces multiple records per connection. Four events could represent two sessions. A source address could also represent several people behind a shared gateway. The dashboard shows which sensors contributed, the number of observed ports and the event count. I would check the original session logs and known monitoring infrastructure before escalating.

A fixed window has an obvious blind spot. Events at 12:04:59 and 12:05:01 land in different buckets. I accepted that trade-off to keep the grouping rule reproducible even when files arrive in the wrong order. Every event has one destination bucket. A late record can reopen that bucket without moving its neighbors.

## Keeping ingestion bounded

Each file has an asynchronous producer. A producer reads up to 500 records at a time in a worker thread. Up to eight producers share an asyncio queue that holds four batches. When SQLite falls behind, producers wait for space. A full queue holds up to 2,000 records, with additional batches held by producers and the writer.

Bounding the queue alone would leave a loophole. A single oversized line could consume the available memory before it ever reached the queue. The reader therefore requests at most 16,385 bytes at a time and drains an oversized line in chunks. It counts that entire line as one rejection.

I chose one writer per import process because concurrent readers benefit from overlapping file access while writes to the same SQLite database still compete. The implementation moves blocking work off the event loop. Python parsing and normalization still consume CPU. Adding more readers can increase memory use without improving throughput.

## Why replay works

The normalizer converts timestamps to UTC microseconds and maps IPv4-mapped IPv6 addresses to their IPv4 representation. It keeps a narrow set of fields. Passwords, command strings and raw payloads never enter the event table.

The database key includes the dataset, timestamp, source, sensor, event kind, port and session. Reimporting an identical record leaves the event count unchanged. Two genuinely different observations can collapse if their only difference is a discarded field. Keep the original logs under your own retention policy when that distinction matters.

Each batch inserts unique events and recomputes the affected source windows in one transaction. Imagine the process stops after committing batch seven. A replay can safely start at the beginning. The committed records already have keys and the missing batches still have work to do.

Recomputation is straightforward to audit. Its main cost appears when one address produces a very large number of events in one bucket. Each subsequent batch touching that key reads its history again. That is the first workload I would profile before expanding this design to a high-volume deployment.

## Run the experiment

With Python 3.12 in an activated virtual environment, run these commands from the repository root.

```sh
python -m pip install -r requirements.txt
python cli.py load --simulate --count 50000
python cli.py report --mode simulation --json
python benchmark.py
```

[INSERT_CLI_DEMO.gif]

The generator creates groups of five events. Half the groups cycle through three sensors. The other half stay on a single sensor. With 50,000 records, that gives 10,000 source windows and exactly 5,000 qualifying cases. This gives us a known answer for checking the implementation.

On one local Python 3.12 run, generation, normalization and storage took 0.87 seconds. Replaying the same 50,000 records took 0.68 seconds. The second pass inserted zero rows and the total stayed at 5,000 cases. The timer excludes the report query and browser rendering. Disk latency, field sizes and source distribution will change the result. The experiment measures ingestion and replay behavior. Detection accuracy on real traffic remains unmeasured.

## Bring in sensor data

Export closed JSONL files from sensors you operate. Each record needs an offset-aware timestamp, a source IP, a stable sensor label and an event identifier. Here is an illustrative input line.

```json
{"timestamp":"2026-01-01T12:04:10Z","sensor":"relay","src_ip":"192.0.2.14","eventid":"cowrie.session.connect","dst_port":22,"session":"abc123"}
```

```sh
python cli.py load --file edge.jsonl --file relay.jsonl --json
python cli.py report --json
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Read the inserted, duplicate and rejected counts together. If an entire export is rejected, check the timestamp offsets and field names before interpreting an empty case list. The primary and simulation datasets have separate keys, even when the addresses coincide.

## Follow a case in the browser

Open http://127.0.0.1:8000 and choose Primary for imported files or Simulation for the fixture. The dashboard polls FastAPI every five seconds. Its chart shows the most recent 24 occupied windows. Missing windows are omitted, so two adjacent bars can represent observations hours apart.

Filter the latest 30 cases by address or sensor. A useful first check is whether a source appears across sensors that share a health monitor. Then compare the window start with your original timestamps. The JSON endpoint at /api/report?mode=primary includes first and last observation times in microseconds for each listed case.

## Self-hosting on one machine

Docker Compose starts a separate store backed by a named volume. Run the CLI inside the container so the dashboard and importer share that store.

```sh
docker compose up -d
docker compose exec mesh python cli.py status
docker compose exec mesh python cli.py load --simulate --count 50000
```

The published port binds to loopback. The service runs under a non-root user with a read-only root filesystem. The dashboard has no built-in authentication. Keep access local or put it behind authenticated TLS access controls. The browser loads third-party scripts from CDNs. For restricted networks, review and serve those assets locally before displaying sensitive telemetry.

The database retains source addresses and session identifiers until you rotate it. Set a retention period, monitor volume growth and test recovery from a backup. As the store grows, the cost of computing all-time totals every five seconds deserves attention.

The most useful output for me is a small piece of evidence I can take back to the logs. I can name the address, the sensors and the time window, then explain exactly why the case appeared.

Source repository

https://github.com/D3FAULT-web/honey-mesh
