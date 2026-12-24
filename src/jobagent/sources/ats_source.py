"""Look up Greenhouse / Lever / Ashby postings through their free public JSON APIs.

Used to turn a bare search-result link into a real posting: exact title, company,
location and publish date. Also confirms the posting is still open.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from functools import lru_cache

import httpx

from ..apply.detect import parse_ats_ids

log = logging.getLogger(__name__)
_client = httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": "jobagent/0.1"})


def _iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


@lru_cache(maxsize=256)
def _ashby_board(board: str) -> dict:
    r = _client.get(f"https://api.ashbyhq.com/posting-api/job-board/{board}")
    r.raise_for_status()
    return {j["id"]: j for j in r.json().get("jobs", [])}


def lookup(url: str) -> dict | None:
    """Return {title, company, location, posted_at, apply_url} or None if not found/closed."""
    ids = parse_ats_ids(url)
    ats, board, job_id = ids.get("ats"), ids.get("board"), ids.get("job_id")
    if not (board and job_id):
        return None
    try:
        if ats == "greenhouse":
            r = _client.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}")
            if r.status_code != 200:
                return None
            j = r.json()
            return {
                "title": j.get("title", ""),
                "company": j.get("company_name") or board,
                "location": (j.get("location") or {}).get("name", ""),
                "posted_at": _iso(j.get("first_published") or j.get("updated_at")),
                "apply_url": j.get("absolute_url") or url,
            }
        if ats == "lever":
            r = _client.get(f"https://api.lever.co/v0/postings/{board}/{job_id}")
            if r.status_code != 200:
                return None
            j = r.json()
            created = j.get("createdAt")
            return {
                "title": j.get("text", ""),
                "company": board,
                "location": (j.get("categories") or {}).get("location", ""),
                "posted_at": datetime.fromtimestamp(created / 1000, timezone.utc) if created else None,
                "apply_url": j.get("applyUrl") or url,
            }
        if ats == "ashby":
            j = _ashby_board(board).get(job_id)
            if not j:
                return None
            return {
                "title": j.get("title", ""),
                "company": board,
                "location": j.get("location", ""),
                "posted_at": _iso(j.get("publishedAt")),
                "apply_url": j.get("applyUrl") or j.get("jobUrl") or url,
            }
    except (httpx.HTTPError, ValueError) as e:
        log.info("ATS lookup failed for %s: %s", url, e)
    return None
