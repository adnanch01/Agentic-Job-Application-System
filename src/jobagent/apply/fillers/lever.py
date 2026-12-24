"""Lever: the form lives at <posting>/apply."""
from __future__ import annotations

from ..detect import parse_ats_ids


def application_url(url: str) -> str:
    ids = parse_ats_ids(url)
    if ids.get("board") and ids.get("job_id"):
        return f"https://jobs.lever.co/{ids['board']}/{ids['job_id']}/apply"
    return url


def prepare(page) -> None:
    # Lever parses the resume and pre-fills fields; give it a moment after upload (handled in runner).
    pass
