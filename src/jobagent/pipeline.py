"""Run every source → filter → dedupe → store."""
from __future__ import annotations

import logging
from collections import defaultdict

from . import config, db
from .filters import JobFilter
from .models import Job
from .sources import github_lists_source, jobspy_source, web_search_source

log = logging.getLogger(__name__)


def collect(cfg: dict, only: set[str] | None = None) -> tuple[list[Job], dict]:
    """Fetch raw jobs from every recipe. `only` limits to some source names (e.g. {"simplify"})."""
    delay = tuple(cfg.get("delay_seconds", [2, 5]))
    jf = JobFilter(cfg)
    raw: list[Job] = []
    report: dict[str, dict] = defaultdict(lambda: {"found": 0, "errors": []})

    def record(name: str, result):
        if isinstance(result, Exception):
            report[name]["errors"].append(str(result)[:300])
        else:
            report[name]["found"] += len(result)
            raw.extend(result)

    def want(name: str) -> bool:
        return only is None or name in only

    for recipe in cfg["recipes"]:
        rname = recipe["name"]
        if "jobspy" in recipe:
            sites = [s for s in recipe["jobspy"]["sites"] if want(s)]
            if sites:
                log.info("[%s] job boards: %s", rname, ", ".join(sites))
                r = dict(recipe, jobspy=dict(recipe["jobspy"], sites=sites))
                for site, result in jobspy_source.fetch(r, delay).items():
                    record(site, result)
        if "web_search" in recipe and want("web"):
            log.info("[%s] web search", rname)
            try:
                record("web", web_search_source.fetch(recipe, delay))
            except Exception as e:
                record("web", e)
        if "simplify" in recipe and want("simplify"):
            log.info("[%s] Simplify list", rname)
            try:
                record("simplify", github_lists_source.fetch(recipe, cfg["simplify_url"], jf.is_atlanta))
            except Exception as e:
                record("simplify", e)

    kept = [j for j in raw if jf.keep(j)]
    return kept, dict(report)


def run(dry_run: bool = False, only: set[str] | None = None) -> dict:
    cfg = config.load_searches()
    with db.connect() as conn:
        run_id = None if dry_run else db.start_run(conn)
        jobs, report = collect(cfg, only)
        new = 0
        if not dry_run:
            for job in jobs:
                new += db.upsert_job(conn, job)
            db.finish_run(conn, run_id, new, report)
    summary = {"kept": len(jobs), "new": new, "sources": report}
    if dry_run:
        summary["jobs"] = jobs
    return summary
