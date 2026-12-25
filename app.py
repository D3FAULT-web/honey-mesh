import os
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from engine import connect, init, snapshot

db = Path(os.getenv("MESH_DB", "data/mesh.db"))
page = (Path(__file__).parent / "templates/index.html").read_text(encoding="utf8")


@asynccontextmanager
async def lifespan(app):
    init(db)
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def headers(request, call_next):
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        }
    )
    return response


@app.get("/", response_class=HTMLResponse)
def index():
    return page


@app.get("/health")
def health():
    with closing(connect(db)) as conn:
        conn.execute("SELECT 1 FROM clusters LIMIT 1")
    return {"status": "ready"}


@app.get("/api/report")
def report(mode: Literal["primary", "simulation"] = "primary"):
    return snapshot(db, mode)
