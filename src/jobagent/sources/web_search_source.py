"""Past-day web search (DuckDuckGo, free): the automated version of googling "Atlanta intern".

Search results are only links, so for Greenhouse/Lever/Ashby links we look the posting up
in that ATS's public API to get the real title, company, location and date.
Other links are kept with the title from the search result.
"""
from __future__ import annotations

import logging
import random
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from ..apply.detect import BOARDS, SUPPORTED, detect_ats, parse_ats_ids
from ..models import Job
from . import ats_source

log = logging.getLogger(__name__)

# Aggregators and noise that aren't postings.
_SKIP_HOSTS = re.compile(
    r"(ziprecruiter|simplyhired|monster|careerbuilder|talent\.com|jooble|builtin|wayup|handshake|"
    r"youtube|reddit|facebook|instagram|twitter|x\.com|tiktok|wikipedia|internships\.com|"
    r"salary\.com|payscale|levels\.fyi|quora|inroad|grokipedia|indeed|glassdoor|linkedin|"
    r"careersingovernment|lensa|jobright|adzuna|dice\.com|snagajob|joblist|whatjobs|jobgether)"
)
# "Software Engineer Intern - Acme Corp" / "Job Application for X at Acme"
_AT_COMPANY = re.compile(r"^(?:job application for\s+)?(?P<title>.+?)\s+at\s+(?P<company>[^|\-–]+)", re.I)
_DASH = re.compile(r"\s+[\-–|]\s+")


_NOT_A_COMPANY = re.compile(
    r"(atlanta|georgia|\bga\b|united states|remote|careers?|jobs?|hiring|apply|intern|\d)", re.I
)


def _company_from_host(url: str) -> str:
    host = urlsplit(url).netloc.lower().split(":")[0]
    labels = [l for l in host.split(".") if l not in {"www", "careers", "jobs", "apply", "join", "work"}]
    return labels[-2] if len(labels) >= 2 else (labels[0] if labels else "")


def _guess_from_result(title: str, url: str) -> tuple[str, str]:
    m = _AT_COMPANY.match(title)
    if m and not _NOT_A_COMPANY.search(m["company"]):
        return m["title"].strip(), m["company"].strip()
    parts = _DASH.split(title)
    ids = parse_ats_ids(url)
    company = ids.get("board") or ""
    if not company:
        company = next((p for p in parts[1:] if not _NOT_A_COMPANY.search(p)), "") or _company_from_host(url)
    return parts[0].strip(), company.strip().rstrip("…").strip()


def fetch(recipe: dict, delay: tuple[float, float]) -> list[Job]:
    from ddgs import DDGS

    cfg = recipe["web_search"]
    max_age = timedelta(hours=recipe.get("jobspy", {}).get("hours_old", 24) + 12)
    seen: set[str] = set()
    jobs: list[Job] = []
    errors: list[str] = []
    ddgs = DDGS()
    for query in cfg["queries"]:
        try:
            hits = ddgs.text(query, timelimit=cfg.get("timelimit", "d"),
                             max_results=cfg.get("max_results", 25), region="us-en")
        except Exception as e:
            log.warning("web search %r failed: %s", query, e)
            errors.append(f"{query}: {e}")
            continue
        for h in hits:
            url, title = h.get("href", ""), h.get("title", "")
            if not url or url in seen or _SKIP_HOSTS.search(url):
                continue
            seen.add(url)
            ats = detect_ats(url)
            if ats in BOARDS:
                continue  # the job-board recipes already cover these
            info = ats_source.lookup(url) if ats in SUPPORTED else None
            if ats in SUPPORTED and info is None and parse_ats_ids(url).get("job_id"):
                continue  # closed posting
            if info:
                posted = info["posted_at"]
                if posted and datetime.now(timezone.utc) - posted > max_age:
                    continue  # old posting that just got re-indexed
                jobs.append(Job(
                    title=info["title"], company=info["company"], location=info["location"],
                    url=url, apply_url=info["apply_url"], source="web", recipe=recipe["name"],
                    posted_at=posted, extra={"recipe_scope": recipe.get("scope", "us")},
                ))
            else:
                t, company = _guess_from_result(title, url)
                if not company:
                    continue
                jobs.append(Job(
                    title=t, company=company, location="", url=url, source="web",
                    recipe=recipe["name"], description=h.get("body", ""),
                    extra={"recipe_scope": recipe.get("scope", "us"), "location_unknown": True},
                ))
        time.sleep(random.uniform(*delay))
    if errors and not jobs:
        raise RuntimeError("; ".join(errors[:3]))
    return jobs
