import asyncio
import json
import os
from pathlib import Path
from typing import Literal

import httpx
import typer
from rich.console import Console
from rich.progress import Progress

from engine import ingest, init, snapshot

cli = typer.Typer(no_args_is_help=True, help="Honey Mesh | Decoy telemetry")
db = Path(os.getenv("MESH_DB", "data/mesh.db"))
Mode = Literal["primary", "simulation"]


def display(data, machine):
    if machine:
        typer.echo(json.dumps(data))
    else:
        for key, value in data.items():
            if key not in ("timeline", "recent"):
                Console().print(f"{key:<16}{value}", markup=False)


@cli.command()
def load(
    file: list[Path] = typer.Option(None, "--file", exists=True, dir_okay=False),
    simulate: bool = False,
    count: int = typer.Option(10000, min=1, max=1000000),
    machine: bool = typer.Option(False, "--json"),
):
    """Import up to eight JSONL files or generate a deterministic fixture."""
    if bool(file) == simulate or len(file or []) > 8:
        raise typer.BadParameter("Choose 1–8 files or --simulate.")
    with Progress(disable=machine, console=Console(stderr=True)) as bar:
        task = bar.add_task("Correlating", total=count if simulate else None)
        try:
            result = asyncio.run(
                ingest(
                    db, file, count if simulate else 0, lambda n: bar.advance(task, n)
                )
            )
        except ExceptionGroup as error:
            typer.echo("Import interrupted. Check files and database.", err=True)
            raise typer.Exit(1) from error
    display(result, machine)


@cli.command()
def report(mode: Mode = "primary", machine: bool = typer.Option(False, "--json")):
    """Summarize the local event store."""
    init(db)
    display(snapshot(db, mode), machine)


@cli.command()
def status(
    url: str = "http://127.0.0.1:8000", machine: bool = typer.Option(False, "--json")
):
    """Check a running dashboard."""

    async def check():
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            return (
                (await client.get(url.rstrip("/") + "/health"))
                .raise_for_status()
                .json()
            )

    try:
        display(asyncio.run(check()), machine)
    except (httpx.HTTPError, ValueError):
        typer.echo("Dashboard unavailable.", err=True)
        raise typer.Exit(1)


if __name__ == "__main__":
    cli()
