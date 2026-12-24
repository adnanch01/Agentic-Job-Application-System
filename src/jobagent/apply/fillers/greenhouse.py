"""Greenhouse: the application form is on the job page itself."""
from __future__ import annotations

from ..detect import parse_ats_ids


def application_url(url: str) -> str:
    ids = parse_ats_ids(url)
    if ids.get("board") and ids.get("job_id"):
        return f"https://job-boards.greenhouse.io/{ids['board']}/jobs/{ids['job_id']}"
    return url  # company-hosted page with an embedded form (?gh_jid=...): fill inside its iframe


def prepare(page) -> None:
    # Some boards hide the form behind an "Apply" button; it only reveals the form, it doesn't submit.
    for sel in ('button:has-text("Apply for this job")', 'a:has-text("Apply for this job")', "#apply_button"):
        btn = page.locator(sel).first
        if btn.count() and btn.is_visible():
            btn.click()
            page.wait_for_timeout(1000)
            break
    form = page.locator("#application-form, #application, form").first
    if form.count():
        form.scroll_into_view_if_needed()
