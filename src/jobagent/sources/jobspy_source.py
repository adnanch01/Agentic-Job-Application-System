"""LinkedIn, Glassdoor, Indeed and Google Jobs through the free python-jobspy scraper."""
from __future__ import annotations

import logging
import math
import random
import time
from datetime import date, datetime

from ..models import Job

log = logging.getLogger(__name__)


def _clean(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return str(v).strip()


def _posted(v) -> datetime | None:
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    try:
        return datetime.fromisoformat(_clean(v)) if _clean(v) else None
    except ValueError:
        return None


def fetch(recipe: dict, delay: tuple[float, float]) -> dict[str, list[Job] | Exception]:
    """Run every (site, search term) combo in a recipe. Returns results per site, or the error."""
    from jobspy import scrape_jobs  # slow import; only when needed

    cfg = recipe["jobspy"]
    results: dict[str, list[Job] | Exception] = {}
    for site in cfg["sites"]:
        terms = cfg.get("google_search_terms") if site == "google" else cfg.get("search_terms")
        jobs: list[Job] = []
        try:
            for term in terms or []:
                kwargs = dict(
                    site_name=[site],
                    location=cfg.get("location"),
                    distance=cfg.get("distance", 50),
                    hours_old=cfg.get("hours_old", 24),
                    results_wanted=cfg.get("results_wanted", 50),
                    country_indeed="USA",
                    verbose=0,
                )
                if site == "google":
                    kwargs["google_search_term"] = term
                else:
                    kwargs["search_term"] = term
                if site == "linkedin":
                    kwargs["linkedin_fetch_description"] = cfg.get("linkedin_fetch_description", True)
                df = scrape_jobs(**kwargs)
                for rec in df.to_dict("records"):
                    jobs.append(
                        Job(
                            title=_clean(rec.get("title")),
                            company=_clean(rec.get("company")),
                            location=_clean(rec.get("location")).replace(", USA", "").replace(", US", ""),
                            url=_clean(rec.get("job_url")),
                            apply_url=_clean(rec.get("job_url_direct")),
                            source=site,
                            recipe=recipe["name"],
                            posted_at=_posted(rec.get("date_posted")),
                            description=_clean(rec.get("description")),
                            extra={"recipe_scope": recipe.get("scope", "us")},
                        )
                    )
                time.sleep(random.uniform(*delay))
            results[site] = jobs
        except Exception as e:  # one blocked site must not kill the run
            log.warning("jobspy %s failed: %s", site, e)
            results[site] = e if not jobs else jobs
    return results
