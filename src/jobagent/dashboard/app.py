"""Local dashboard: http://127.0.0.1:8000"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .. import config, db
from ..apply.detect import SUPPORTED

app = FastAPI(title="Job Agent")
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")

TABS = [("new", "New"), ("shortlisted", "Shortlisted"), ("filled", "Filled"),
        ("applied", "Applied"), ("skipped", "Skipped")]
_procs: dict[str, subprocess.Popen] = {}


def _ago(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    if dt.tzinfo is None and dt.time() == datetime.min.time():
        # Job boards give a date only; don't pretend to know the hour.
        days = (datetime.now().date() - dt.date()).days
        return "today" if days <= 0 else "yesterday" if days == 1 else f"{days}d ago"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    secs = (datetime.now(timezone.utc) - dt).total_seconds()
    if secs < 3600:
        return f"{max(1, int(secs // 60))}m ago"
    if secs < 86400 * 2:
        return f"{int(secs // 3600)}h ago"
    return f"{int(secs // 86400)}d ago"


templates.env.filters["ago"] = _ago
templates.env.globals["SUPPORTED"] = SUPPORTED


def _spawn(name: str, args: list[str]) -> bool:
    """Start a jobagent subcommand in the background. False if one with this name is still running."""
    p = _procs.get(name)
    if p and p.poll() is None:
        return False
    config.ensure_dirs()
    log = open(config.LOG_DIR / f"{name.split(':')[0]}.log", "a")
    _procs[name] = subprocess.Popen(
        [sys.executable, "-m", "jobagent", *args], stdout=log, stderr=subprocess.STDOUT,
        cwd=config.ROOT, start_new_session=True,
    )
    return True


def _running(name: str) -> bool:
    p = _procs.get(name)
    return bool(p and p.poll() is None)


@app.get("/", response_class=HTMLResponse)
def index(request: Request, tab: str = "new", scope: str = "", source: str = "", ats: str = "", q: str = ""):
    where, params = ["status = ?"], [tab]
    if scope:
        where.append("scope = ?"); params.append(scope)
    if source:
        where.append("(',' || sources || ',') LIKE ?"); params.append(f"%,{source},%")
    if ats == "auto":
        where.append(f"ats IN ({','.join('?' * len(SUPPORTED))})"); params.extend(sorted(SUPPORTED))
    elif ats:
        where.append("ats = ?"); params.append(ats)
    if q:
        where.append("(title LIKE ? OR company LIKE ? OR location LIKE ?)"); params += [f"%{q}%"] * 3
    with db.connect() as conn:
        jobs = conn.execute(
            f"SELECT * FROM jobs WHERE {' AND '.join(where)} "
            "ORDER BY scope = 'atlanta' DESC, first_seen DESC, id DESC LIMIT 500", params
        ).fetchall()
        counts = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
        sources = sorted({s for r in conn.execute("SELECT DISTINCT sources FROM jobs") for s in (r[0] or "").split(",") if s})
        atses = [r[0] for r in conn.execute("SELECT DISTINCT ats FROM jobs WHERE ats != '' ORDER BY ats")]
        last = db.last_run(conn)
    return templates.TemplateResponse(request, "index.html", {
        "jobs": jobs, "tab": tab, "tabs": TABS, "counts": counts, "sources": sources, "atses": atses,
        "f": {"scope": scope, "source": source, "ats": ats, "q": q},
        "last": last, "discovering": _running("discover"),
    })


@app.post("/jobs/{job_id}/status", response_class=HTMLResponse)
def set_status(request: Request, job_id: int, status: str = Form(...), tab: str = Form("new")):
    with db.connect() as conn:
        db.set_status(conn, job_id, status)
        job = db.get_job(conn, job_id)
    if status != tab:
        return HTMLResponse("")  # row leaves this tab
    return templates.TemplateResponse(request, "_row.html", {"j": job, "tab": tab})


@app.post("/jobs/{job_id}/fill", response_class=HTMLResponse)
def fill(request: Request, job_id: int, tab: str = Form("new")):
    started = _spawn(f"fill:{job_id}", ["fill", str(job_id)])
    with db.connect() as conn:
        if started:
            db.set_status(conn, job_id, "shortlisted")
        job = db.get_job(conn, job_id)
    return templates.TemplateResponse(request, "_row.html", {
        "j": job, "tab": tab, "flash": "Opening in Chrome…" if started else "Already open",
    })


@app.post("/discover", response_class=HTMLResponse)
def discover():
    started = _spawn("discover", ["discover", "--notify"])
    msg = "Searching every source… this takes a few minutes. Refresh when it's done." if started \
        else "A search is already running."
    return HTMLResponse(f'<span class="flash">{msg}</span>')
