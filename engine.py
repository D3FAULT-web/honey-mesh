"""Offline honey sensor normalization and event-time correlation."""

import asyncio
import ipaddress
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

WINDOW = 300
BATCH = 500
LABEL = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


def normalize(line):
    if len(line) > 16384:
        raise ValueError("Oversize record")
    row = json.loads(line)
    if type(row) is not dict:
        raise ValueError("Expected object")
    stamp = datetime.fromisoformat(row["timestamp"])
    if stamp.tzinfo is None or not 2000 <= stamp.year <= 2099:
        raise ValueError("Expected modern timestamp with offset")
    raw = row["src_ip"]
    if not isinstance(raw, str) or "%" in raw:
        raise ValueError("Expected address")
    ip = ipaddress.ip_address(raw)
    ip = getattr(ip, "ipv4_mapped", None) or ip
    sensor = row["sensor"]
    kind = row["eventid"]
    port = row.get("dst_port", 0)
    if not LABEL.fullmatch(sensor) or not LABEL.fullmatch(kind):
        raise ValueError("Invalid label")
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("Invalid port")
    session = row.get("session", "")
    if session and not LABEL.fullmatch(session):
        raise ValueError("Invalid session")
    micros = int(stamp.timestamp()) * 1000000 + stamp.microsecond
    return (
        micros,
        micros // 1000000 // WINDOW * WINDOW,
        str(ip),
        sensor,
        kind,
        port,
        session or "",
    )


SCHEMA = """
CREATE TABLE IF NOT EXISTS events(
 mode TEXT, ts INTEGER, bucket INTEGER, ip TEXT, sensor TEXT,
 kind TEXT, port INTEGER, session TEXT,
 PRIMARY KEY(mode,bucket,ip,ts,sensor,kind,port,session)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS clusters(
 mode TEXT, bucket INTEGER, ip TEXT, hits INTEGER, sensors INTEGER,
 ports INTEGER, first INTEGER, last INTEGER, flagged INTEGER,
 PRIMARY KEY(mode,bucket,ip)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS priority ON clusters(mode,flagged,bucket DESC,hits DESC);
"""
UPSERT = """
INSERT OR REPLACE INTO clusters
SELECT mode,bucket,ip,count(*),count(distinct sensor),count(distinct nullif(port,0)),
 min(ts),max(ts),count(distinct sensor)>=2 AND count(*)>=4
FROM events WHERE mode=? AND bucket=? AND ip=? GROUP BY mode,bucket,ip
"""


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def init(path):
    with closing(connect(path)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)


def commit(path, mode, lines):
    valid = []
    for line in lines:
        try:
            valid.append((mode, *normalize(line)))
        except (KeyError, ValueError, TypeError, OverflowError, RecursionError):
            continue
    with closing(connect(path)) as db, db:
        db.executemany("INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,?)", valid)
        added = db.total_changes
        if added:
            db.executemany(UPSERT, {(mode, r[2], r[3]) for r in valid})
    return added, len(valid) - added, len(lines) - len(valid)


def batches(path):
    with Path(path).open("rb") as stream:
        buf = []
        while line := stream.readline(16385):
            if len(line) > 16384:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(16385)
                line = b""
            buf.append(line)
            if len(buf) == BATCH:
                yield buf
                buf = []
        if buf:
            yield buf


def simulate(n):
    for offset in range(0, n, BATCH):
        lines = []
        for i in range(offset, min(n, offset + BATCH)):
            group, k = divmod(i, 5)
            t = 1767225600 + (group // 200) * 300 + group % 200 + k
            node = k % 3 if group % 2 == 0 else 0
            lines.append(
                json.dumps(
                    dict(
                        timestamp=datetime.fromtimestamp(t, timezone.utc).isoformat(),
                        sensor=["edge", "vault", "relay"][node],
                        src_ip=f"192.0.2.{group % 200 + 1}",
                        eventid="decoy.touch",
                        dst_port=[22, 443, 8022][node],
                    )
                )
            )
        yield lines


async def ingest(path, files, count, advance=lambda n: None):
    mode = "simulation" if count else "primary"
    await asyncio.to_thread(init, path)
    queue = asyncio.Queue(maxsize=4)
    total = [0, 0, 0]

    async def producer(iterator):
        while (batch := await asyncio.to_thread(next, iterator, None)) is not None:
            await queue.put(batch)
        await queue.put(None)

    sources = [simulate(count)] if count else [batches(f) for f in files]
    async with asyncio.TaskGroup() as group:
        for source in sources:
            group.create_task(producer(source))
        active = len(sources)
        while active:
            batch = await queue.get()
            if batch is None:
                active -= 1
                continue
            result = await asyncio.to_thread(commit, path, mode, batch)
            total = [a + b for a, b in zip(total, result)]
            advance(len(batch))
    return dict(mode=mode, inserted=total[0], duplicates=total[1], rejected=total[2])


def snapshot(path, mode):
    with closing(connect(path)) as db:
        db.execute("BEGIN")

        def rows(sql):
            return [dict(r) for r in db.execute(sql, (mode,))]

        totals = rows("""SELECT coalesce(sum(hits),0) events, count(distinct ip) sources,
                      coalesce(sum(flagged),0) cases FROM clusters WHERE mode=?""")[0]
        timeline = rows("""SELECT bucket,sum(hits) hits,sum(flagged) cases FROM clusters
                         WHERE mode=? GROUP BY bucket ORDER BY bucket DESC LIMIT 24""")
        cases = rows("""SELECT * FROM clusters WHERE mode=? AND flagged=1
                     ORDER BY bucket DESC,hits DESC,ip LIMIT 30""")
        for case in cases:
            case["nodes"] = [
                r[0]
                for r in db.execute(
                    """SELECT DISTINCT sensor FROM events
                WHERE mode=? AND bucket=? AND ip=? ORDER BY sensor""",
                    (mode, case["bucket"], case["ip"]),
                )
            ]
        return dict(mode=mode, **totals, timeline=timeline[::-1], recent=cases)
