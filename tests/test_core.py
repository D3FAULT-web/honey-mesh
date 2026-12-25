import asyncio
import json
from fastapi.testclient import TestClient
from typer.testing import CliRunner
import pytest
import engine as e
import app
import cli


def line(i, **fields):
    obj = dict(
        timestamp=f"2026-01-01T00:00:0{i}Z",
        src_ip="::ffff:192.0.2.8",
        eventid="cowrie.session.connect",
        sensor="a",
        dst_port=22,
    )
    obj.update(fields)
    return json.dumps(obj)


@pytest.mark.parametrize(
    "fields",
    [
        dict(timestamp="2026-01-01"),
        dict(sensor="<img>"),
        dict(src_ip="wrong"),
        dict(dst_port=65536),
        dict(dst_port=True),
        dict(session="a" * 70),
    ],
)
def test_invalid(fields):
    with pytest.raises(ValueError):
        e.normalize(line(1, **fields))


def test_late_and_replay(tmp_path):
    db = tmp_path / "db"
    e.init(db)
    batch = [line(i) for i in [1, 2, 3, 4]]
    assert e.commit(db, "primary", batch) == (4, 0, 0)
    assert e.commit(db, "primary", batch) == (0, 4, 0)
    e.commit(db, "primary", [line(0, sensor="b", timestamp="2026-01-01T00:05:00Z")])
    assert not e.snapshot(db, "primary")["cases"]
    e.commit(
        db, "primary", [line(0, sensor="b", timestamp="2026-01-01T01:00:00+01:00")]
    )
    r = e.snapshot(db, "primary")["recent"][0]
    assert (r["ip"], r["hits"], r["nodes"]) == ("192.0.2.8", 5, ["a", "b"])


def test_files(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes(b"x" * 35000 + b"\n{\n" + line(1, password="ignored").encode())
    b.write_text(line(1))
    db = tmp_path / "mesh"
    assert asyncio.run(e.ingest(db, [a, b], 0)) == dict(
        mode="primary", inserted=1, duplicates=1, rejected=2
    )
    assert b"ignored" not in db.read_bytes()


def test_cli_web(tmp_path, monkeypatch):
    for module in [app, cli]:
        monkeypatch.setattr(module, "db", tmp_path / "db")
    run = CliRunner()
    assert run.invoke(cli.cli, ["load"]).exit_code == 2
    result = run.invoke(cli.cli, ["load", "--simulate", "--count", "1001", "--json"])
    assert json.loads(result.stdout)["inserted"] == 1001
    with TestClient(app.app) as client:
        assert "Honey Mesh" in client.get("/").text
        assert client.get("/health").json()["status"] == "ready"
        assert client.get("/api/report").json()["events"] == 0
        assert client.get("/api/report?mode=x").status_code == 422
        data = client.get("/api/report?mode=simulation").json()
        assert data["cases"] == 100 and len(data["recent"]) == 30
        assert data == json.loads(
            run.invoke(cli.cli, ["report", "--mode", "simulation", "--json"]).stdout
        )
