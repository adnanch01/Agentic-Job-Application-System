"""SimplifyJobs' community internship list on GitHub (free, updated many times a day)."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from functools import lru_cache

import httpx

from ..models import Job


@lru_cache(maxsize=2)
def _listings(url: str) -> list[dict]:
    r = httpx.get(url, timeout=60, follow_redirects=True)
    r.raise_for_status()
    return r.json()


def fetch(recipe: dict, url: str, is_atlanta) -> list[Job]:
    cfg = recipe["simplify"]
    cutoff = time.time() - cfg.get("hours_old", 24) * 3600
    cats = set(cfg.get("categories") or [])
    jobs: list[Job] = []
    for item in _listings(url):
        if not (item.get("active") and item.get("is_visible", True)):
            continue
        if item.get("date_posted", 0) < cutoff:
            continue
        locations = item.get("locations") or []
        loc = "; ".join(locations)
        if cfg.get("atlanta_only") and not any(is_atlanta(l) for l in locations):
            continue
        if cats and item.get("category") not in cats:
            continue
        jobs.append(Job(
            title=item.get("title", ""),
            company=item.get("company_name", ""),
            location=loc,
            url=item.get("url", ""),
            apply_url=item.get("url", ""),
            source="simplify",
            recipe=recipe["name"],
            posted_at=datetime.fromtimestamp(item["date_posted"], timezone.utc),
            # Every row in this list is an internship, even when the title doesn't say so.
            extra={"recipe_scope": recipe.get("scope", "us"), "terms": item.get("terms", []),
                   "known_intern": True},
        ))
    return jobs
