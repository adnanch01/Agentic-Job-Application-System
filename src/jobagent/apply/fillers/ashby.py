"""Ashby: the form lives at <posting>/application."""
from __future__ import annotations

from ..detect import parse_ats_ids


def application_url(url: str) -> str:
    ids = parse_ats_ids(url)
    if ids.get("board") and ids.get("job_id"):
        return f"https://jobs.ashbyhq.com/{ids['board']}/{ids['job_id']}/application"
    return url


def prepare(page) -> None:
    tab = page.locator('[role="tab"]:has-text("Application")').first
    if tab.count() and tab.is_visible():
        tab.click()
        page.wait_for_timeout(800)
