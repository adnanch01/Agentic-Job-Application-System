"""Command line: jobagent discover | dashboard | fill | status."""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys

from . import config, db


def _notify(title: str, message: str) -> None:
    if sys.platform != "darwin":
        return
    script = f'display notification "{message}" with title "{title}"'
    subprocess.run(["osascript", "-e", script], check=False, capture_output=True)


def cmd_discover(args) -> None:
    from .pipeline import run

    only = set(args.only.split(",")) if args.only else None
    summary = run(dry_run=args.dry_run, only=only)
    print(f"{'source':<10} {'found':>6}  errors")
    for name, r in sorted(summary["sources"].items()):
        err = "; ".join(r["errors"])[:100]
        print(f"{name:<10} {r['found']:>6}  {err}")
    print(f"\nkept after filters: {summary['kept']}")
    if args.dry_run:
        for j in summary["jobs"][: args.show]:
            print(f"  [{j.source:<9}] [{j.scope:<7}] {j.title[:60]:<60} | {j.company[:25]:<25} | {j.location[:30]}")
    else:
        print(f"new jobs added: {summary['new']}")
        if args.notify and summary["new"]:
            _notify("Job Agent", f"{summary['new']} new internships")


def cmd_dashboard(args) -> None:
    import uvicorn

    from .dashboard import app as dashboard

    dashboard.allow_host(args.host)
    uvicorn.run("jobagent.dashboard.app:app", host=args.host, port=args.port, reload=False)


def cmd_fill(args) -> None:
    from .apply.runner import fill_job

    fill_job(args.job_id)


def cmd_status(args) -> None:
    with db.connect() as conn:
        for row in conn.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status"):
            print(f"{row['status']:<12} {row['n']}")
        lr = db.last_run(conn)
        if lr:
            print(f"\nlast run: {lr['started_at']}  new: {lr['new_jobs']}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="jobagent", description="Find new internships and auto-fill applications.")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("discover", help="search every source for new postings")
    d.add_argument("--dry-run", action="store_true", help="don't save; print what was found")
    d.add_argument("--only", help="comma-separated sources: linkedin,glassdoor,indeed,google,web,simplify")
    d.add_argument("--show", type=int, default=40, help="rows to print in --dry-run")
    d.add_argument("--notify", action="store_true", help="macOS notification when new jobs arrive")
    d.set_defaults(func=cmd_discover)

    s = sub.add_parser("dashboard", help="open the local dashboard")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(func=cmd_dashboard)

    f = sub.add_parser("fill", help="open a job's application and fill it in (never submits)")
    f.add_argument("job_id", type=int)
    f.set_defaults(func=cmd_fill)

    st = sub.add_parser("status", help="counts by status")
    st.set_defaults(func=cmd_status)

    args = p.parse_args(argv)
    config.ensure_dirs()
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args.func(args)
