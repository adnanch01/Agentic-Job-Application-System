"""`jobagent fill <id>`: open a job's application in Chrome, fill it, stop before Submit."""
from __future__ import annotations

import logging
import re
from datetime import datetime

from .. import config, db
from . import browser, form
from .detect import BOARDS, detect_ats
from .fillers import FILLERS

log = logging.getLogger(__name__)


def _apply_url(job) -> str:
    return job["apply_url"] or job["url"]


def fill_job(job_id: int) -> form.FillReport | None:
    from playwright.sync_api import sync_playwright

    profile = config.load_profile()
    with db.connect() as conn:
        job = db.get_job(conn, job_id)
    if job is None:
        raise SystemExit(f"No job with id {job_id}")
    job = dict(job)
    url = _apply_url(job)
    ats = detect_ats(url)
    filler = FILLERS.get(ats)
    target = filler.application_url(url) if filler else url
    print(f"{job['title']} @ {job['company']}\n  {ats or 'unknown'}: {target}")

    with sync_playwright() as pw:
        b = browser.connect(pw)
        ctx = b.contexts[0] if b.contexts else b.new_context()
        page = ctx.new_page()
        page.goto(target, wait_until="domcontentloaded", timeout=45000)
        page.bring_to_front()
        try:
            page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            pass

        if ats in BOARDS:
            form.banner(page, "Job Agent: this posting is on a job board. Click its Apply button, then run Auto-fill "
                              "again on the application page (or fill it by hand).")
            print("  Job-board page: open the company's application, then fill.")
            return None

        if filler:
            filler.prepare(page)
        report = form.fill_page(page, profile)

        llm = profile.get("llm") or {}
        if llm.get("enabled") and report.unfilled:
            from .fillers import generic_llm

            answers = generic_llm.answer_fields(report.unfilled, profile, job)
            still = []
            for f in report.unfilled:
                key = f.get("id") or ",".join(f.get("ids", []))
                if key in answers and form.fill_field(f["frame"], f, answers[key]):
                    report.filled.append(f.get("label", "") + " (AI)")
                else:
                    still.append(f)
            report.unfilled = still

        form.flag_unfilled(report)
        n = len(report.unfilled)
        form.banner(page, f"Job Agent filled {len(report.filled)} fields"
                          f"{f'; {n} need you (outlined in red)' if n else ''}. "
                          "Review everything, then click Submit yourself. (Click to hide.)")
        config.SCREENS_DIR.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", f"{job['company']}-{job['title']}".lower())[:60]
        shot = config.SCREENS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}-{job_id}-{slug}.png"
        try:
            page.screenshot(path=str(shot), full_page=True)
        except Exception as e:
            log.info("screenshot failed: %s", e)

    with db.connect() as conn:
        db.set_status(conn, job_id, "filled")
    print(f"  filled {len(report.filled)}, uploaded {len(report.uploaded)}, needs you: {len(report.unfilled)}")
    for f in report.unfilled:
        print(f"    - {f.get('label') or f.get('name') or f['kind']}")
    print(f"  screenshot: {shot}\n  Nothing was submitted. Review the tab in Chrome and submit it yourself.")
    return report
