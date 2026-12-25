"""Time generation, validation, persistence and replay on a fresh store."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from engine import ingest, snapshot

with TemporaryDirectory() as folder:
    path = Path(folder) / "mesh.db"
    for expected in (50000, 0):
        start = perf_counter()
        result = asyncio.run(ingest(path, [], 50000))
        elapsed = perf_counter() - start
        report = snapshot(path, "simulation")
        assert (
            result["inserted"] == expected and result["duplicates"] == 50000 - expected
        )
        assert report["cases"] == 5000 and report["events"] == 50000
        print(f"{elapsed:.3f} seconds", result, report["cases"], "cases")
