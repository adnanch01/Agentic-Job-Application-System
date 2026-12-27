"""Local dashboard: http://127.0.0.1:8000"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt
from markupsafe import Markup

from .. import config, db, profile as prof
from ..apply.detect import BOARDS, SUPPORTED
from ..models import STATUSES

HERE = Path(__file__).parent
app = FastAPI(title="Job Agent", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")

TABS = [("new", "New"), ("shortlisted", "Saved"), ("filled", "Filled"),
        ("applied", "Applied"), ("skipped", "Skipped")]
SOURCE_NAMES = {"linkedin": "LinkedIn", "glassdoor": "Glassdoor", "indeed": "Indeed", "google": "Google Jobs",
                "web": "Web search", "simplify": "Simplify", "icims": "iCIMS", "smartrecruiters": "SmartRecruiters",
                "successfactors": "SuccessFactors", "other": "Company site"}
_procs: dict[str, subprocess.Popen] = {}
_hosts = {"127.0.0.1", "localhost", "::1"}


def allow_host(host: str) -> None:
    _hosts.add("*" if host in ("0.0.0.0", "::") else host)


@app.middleware("http")
async def local_only(request: Request, call_next):
    """The dashboard holds personal details, so other websites open in the browser must not reach it."""
    host = request.headers.get("host", "")
    if "*" not in _hosts and urlsplit(f"//{host}").hostname not in _hosts:
        return PlainTextResponse("Unknown host", status_code=403)
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and urlsplit(origin).netloc != host:
        return PlainTextResponse("Cross-site request blocked", status_code=403)
    return await call_next(request)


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


# Descriptions come from the web: raw HTML is escaped, unsafe links are dropped, images aren't loaded.
_md = MarkdownIt("commonmark", {"html": False, "breaks": True}).disable("image")
_md.add_render_rule("link_open", lambda self, tokens, i, opts, env: (
    tokens[i].attrSet("target", "_blank"), tokens[i].attrSet("rel", "noopener noreferrer"),
    self.renderToken(tokens, i, opts, env))[-1])


def _web_url(url: str | None) -> str:
    return url if url and urlsplit(url).scheme in ("http", "https") else ""


templates.env.filters.update(
    ago=_ago, markdown=lambda t: Markup(_md.render(t or "")), web_url=_web_url,
    pretty=lambda s: SOURCE_NAMES.get(s, s.capitalize()),
    # Stable per-company tile colour. hash() is salted per process, so sum the bytes instead.
    tone=lambda s: sum((s or "").encode()) % 6,
    initial=lambda s: next((c.upper() for c in s or "" if c.isalnum()), "?"),
)
templates.env.globals.update(SUPPORTED=SUPPORTED, BOARDS=BOARDS)


def _spawn(name: str, args: list[str]) -> bool:
    """Start a jobagent subcommand in the background. False if one with this name is still running."""
    if _running(name):
        return False
    config.ensure_dirs()
    with open(config.LOG_DIR / f"{name.split(':')[0]}.log", "a") as log:
        _procs[name] = subprocess.Popen(
            [sys.executable, "-m", "jobagent", *args], stdout=log, stderr=subprocess.STDOUT,
            cwd=config.ROOT, start_new_session=True,
            env={**os.environ, "PYTHONUTF8": "1"},  # Windows logs can't encode many job titles otherwise
        )
    return True


def _running(name: str) -> bool:
    p = _procs.get(name)
    return bool(p and p.poll() is None)


def _page(request: Request, template: str, profile: dict, status_code: int = 200, **ctx):
    return templates.TemplateResponse(request, template, {
        "site_name": profile.get("site_name") or prof.DEFAULT_SITE_NAME,
        "profile_ready": prof.is_ready(profile), **ctx}, status_code=status_code)


def _counts(conn) -> dict[str, int]:
    found = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
    return {s: found.get(s, 0) for s in STATUSES}


def _job_or_404(conn, job_id: int):
    job = db.get_job(conn, job_id)
    if job is None:
        raise HTTPException(404, "That job no longer exists.")
    return job


@app.get("/", response_class=HTMLResponse)
def index(request: Request, tab: str = "new", scope: str = "", source: str = "", ats: str = "",
          q: str = "", loc: str = "", job: int | None = None):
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
        where.append("(title LIKE ? OR company LIKE ?)"); params += [f"%{q}%"] * 2
    if loc:
        where.append("location LIKE ?"); params.append(f"%{loc}%")
    with db.connect() as conn:
        jobs = conn.execute(
            f"SELECT * FROM jobs WHERE {' AND '.join(where)} "
            "ORDER BY scope = 'atlanta' DESC, first_seen DESC, id DESC LIMIT 500", params
        ).fetchall()
        counts = _counts(conn)
        sources = sorted({s for r in conn.execute("SELECT DISTINCT sources FROM jobs") for s in (r[0] or "").split(",") if s})
        atses = [r[0] for r in conn.execute("SELECT DISTINCT ats FROM jobs WHERE ats != '' ORDER BY ats")]
        last = db.last_run(conn)
    f = {"tab": tab, "scope": scope, "source": source, "ats": ats, "q": q, "loc": loc}
    return _page(request, "index.html", config.profile_or_empty(),
                 page="jobs", jobs=jobs, tab=tab, tabs=TABS, counts=counts, sources=sources, atses=atses, f=f,
                 query=urlencode({k: v for k, v in f.items() if v}),
                 tab_query=urlencode({k: v for k, v in f.items() if v and k != "tab"}),
                 filtered=any(v for k, v in f.items() if k != "tab"),
                 selected=next((j for j in jobs if j["id"] == job), jobs[0] if jobs else None),
                 opened=any(j["id"] == job for j in jobs), last=last, discovering=_running("discover"))


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_detail(request: Request, job_id: int):
    with db.connect() as conn:
        job = _job_or_404(conn, job_id)
    return templates.TemplateResponse(request, "_detail.html", {"j": job})


@app.post("/jobs/{job_id}/status")
def set_status(job_id: int, status: str = Form(...)):
    if status not in STATUSES:
        raise HTTPException(400, "Unknown status.")
    with db.connect() as conn:
        _job_or_404(conn, job_id)
        db.set_status(conn, job_id, status)
        return {"status": status, "counts": _counts(conn)}


@app.post("/jobs/{job_id}/fill")
def fill(job_id: int):
    if not prof.is_ready(config.profile_or_empty()):
        raise HTTPException(409, "Add your name and email on the Profile page first.")
    with db.connect() as conn:
        _job_or_404(conn, job_id)
        started = _spawn(f"fill:{job_id}", ["fill", str(job_id)])
        if started:
            db.set_status(conn, job_id, "shortlisted")
        return {"started": started, "counts": _counts(conn)}


@app.post("/discover")
def discover():
    return {"started": _spawn("discover", ["discover", "--notify"])}


@app.get("/discover")
def discover_status():
    running = _running("discover")
    p = _procs.get("discover")
    with db.connect() as conn:
        last = db.last_run(conn)
    return {"running": running, "failed": bool(not running and p and p.returncode),
            "new": last["new_jobs"] if last else 0}


# --- profile ---------------------------------------------------------------
def _profile_page(request: Request, p: dict, errors: dict | None = None, saved: bool = False):
    docs = {}
    for kind, key in prof.UPLOADS.items():
        path = Path(p[key]) if p.get(key) else None
        docs[kind] = {"name": path.name, "found": path.is_file()} if path else None
    return _page(request, "profile.html", p, page="profile", p=p, o=prof, docs=docs, errors=errors or {},
                 saved=saved, done=prof.sections_done(p), status_code=422 if errors else 200)


@app.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request, saved: bool = False):
    return _profile_page(request, config.profile_or_empty(), saved=saved)


@app.post("/profile", response_class=HTMLResponse)
async def save_profile(request: Request):
    async with request.form() as form:
        existing = config.profile_or_empty()
        p = prof.from_form(form, existing)
        errors = prof.errors_in(p)
        uploads = {}
        for kind in prof.UPLOADS:
            f = form.get(kind)
            if f is not None and getattr(f, "filename", ""):
                data = await f.read()
                if err := prof.upload_error(f.filename, len(data)):
                    errors[kind] = err
                uploads[kind] = (f.filename, data)
        if errors:
            return _profile_page(request, p, errors)
        for kind, (name, data) in uploads.items():
            p[prof.UPLOADS[kind]] = prof.save_upload(kind, name, data)
        for kind, key in prof.UPLOADS.items():
            if kind not in uploads and f"remove_{kind}" in form:
                p[key] = ""  # stop using it; the file itself stays on disk
        config.save_profile(p)
    return RedirectResponse("/profile?saved=1", status_code=303)


@app.get("/profile/files/{kind}")
def profile_file(kind: str):
    path = config.profile_or_empty().get(prof.UPLOADS.get(kind, ""))
    if not path or not Path(path).is_file():
        raise HTTPException(404, "File not found.")
    return FileResponse(path, filename=Path(path).name, content_disposition_type="inline")
