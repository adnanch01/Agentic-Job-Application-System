"""Recognise which applicant-tracking system (ATS) a URL belongs to."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

_RULES: list[tuple[str, re.Pattern]] = [
    ("greenhouse", re.compile(r"(^|\.)greenhouse\.io$")),
    ("lever", re.compile(r"(^|\.)lever\.co$")),
    ("ashby", re.compile(r"(^|\.)ashbyhq\.com$")),
    ("workday", re.compile(r"(^|\.)myworkdayjobs\.com$|(^|\.)myworkdaysite\.com$")),
    ("smartrecruiters", re.compile(r"(^|\.)smartrecruiters\.com$")),
    ("icims", re.compile(r"(^|\.)icims\.com$")),
    ("workable", re.compile(r"(^|\.)workable\.com$")),
    ("jobvite", re.compile(r"(^|\.)jobvite\.com$")),
    ("taleo", re.compile(r"(^|\.)taleo\.net$")),
    ("successfactors", re.compile(r"successfactors\.(com|eu)$")),
    ("linkedin", re.compile(r"(^|\.)linkedin\.com$")),
    ("glassdoor", re.compile(r"(^|\.)glassdoor\.com$")),
    ("indeed", re.compile(r"(^|\.)indeed\.com$")),
]

# ATSs with a deterministic (free) filler.
SUPPORTED = {"greenhouse", "lever", "ashby"}
# Job boards: the posting lives there, not the application.
BOARDS = {"linkedin", "glassdoor", "indeed"}


def detect_ats(url: str) -> str:
    if not url:
        return ""
    host = urlsplit(url).netloc.lower().split(":")[0]
    for name, pat in _RULES:
        if pat.search(host):
            return name
    # Greenhouse boards embedded on company sites carry ?gh_jid=...
    if "gh_jid=" in url:
        return "greenhouse"
    return "other"


def parse_ats_ids(url: str) -> dict:
    """Pull the board/company slug and job id out of an ATS URL, when possible."""
    parts = urlsplit(url)
    host, segs = parts.netloc.lower(), [s for s in parts.path.split("/") if s]
    ats = detect_ats(url)
    out: dict = {"ats": ats}
    if ats == "greenhouse":
        m = re.search(r"gh_jid=(\d+)", parts.query)
        if "jobs" in segs:
            i = segs.index("jobs")
            if i >= 1 and i + 1 < len(segs):
                out.update(board=segs[i - 1], job_id=segs[i + 1])
        elif m:
            out.update(job_id=m.group(1))
        q = re.search(r"(?:for|board)=([\w-]+)", parts.query)
        if q and "board" not in out:
            out["board"] = q.group(1)
    elif ats == "lever" and len(segs) >= 2:
        out.update(board=segs[0], job_id=segs[1])
    elif ats == "ashby" and len(segs) >= 2:
        out.update(board=segs[0], job_id=segs[1])
    elif ats == "workday":
        out.update(board=host.split(".")[0])
    return out
