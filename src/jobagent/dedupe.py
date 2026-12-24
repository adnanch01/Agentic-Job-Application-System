"""Normalization used to recognise the same posting across sources."""
from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

_COMPANY_SUFFIX = re.compile(
    r"\b(inc|incorporated|llc|l\.l\.c|ltd|limited|corp|corporation|co|company|plc|lp|llp|group|holdings|usa|us)\b\.?"
)
_TITLE_NOISE = re.compile(
    r"\b(summer|fall|spring|winter|20\d\d|internship program|program|starting|start|paid|"
    r"remote|hybrid|onsite|on-site|in-person|atlanta|ga)\b"
)
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _squash(s: str) -> str:
    return _NON_ALNUM.sub(" ", s.lower()).strip()


def norm_company(company: str) -> str:
    c = _squash(company or "")
    c = _COMPANY_SUFFIX.sub(" ", c)
    return " ".join(c.split())


def norm_title(title: str) -> str:
    t = (title or "").lower()
    t = re.sub(r"\([^)]*\)", " ", t)          # drop parentheticals like "(Summer 2027)"
    t = t.replace("internship", "intern").replace("co-op", "coop")
    t = _TITLE_NOISE.sub(" ", _squash(t))
    words = sorted(set(t.split()))            # order-insensitive: "Intern - SWE" == "SWE Intern"
    return " ".join(words)


def norm_city(location: str) -> str:
    loc = (location or "").lower()
    if "remote" in loc:
        return "remote"
    return _squash(loc.split(",")[0])


def dedupe_key(company: str, title: str, location: str) -> str:
    return f"{norm_company(company)}|{norm_title(title)}|{norm_city(location)}"


_TRACKING_PARAMS = re.compile(r"^(utm_|gh_src|source|ref|refid|trk|lever-source|src)", re.I)


def canonical_url(url: str) -> str:
    """Strip tracking params and fragments so the same link compares equal."""
    if not url:
        return ""
    parts = urlsplit(url.strip())
    query = "&".join(
        q for q in parts.query.split("&") if q and not _TRACKING_PARAMS.match(q.split("=")[0])
    )
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, query, ""))
