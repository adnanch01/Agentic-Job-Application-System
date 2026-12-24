"""Decide which postings are worth showing."""
from __future__ import annotations

import re

from .models import Job


def _word_pattern(words: list[str]) -> re.Pattern:
    alts = "|".join(re.escape(w.lower()) for w in words)
    return re.compile(rf"(?<![a-z])(?:{alts})(?![a-z])")


class JobFilter:
    def __init__(self, cfg: dict):
        f = cfg.get("filters", {})
        self.include = _word_pattern(f.get("title_include", ["intern", "internship"]))
        excl = f.get("title_exclude", [])
        self.exclude = _word_pattern(excl) if excl else None
        self.atlanta = [c.lower() for c in cfg.get("atlanta_metro", ["atlanta"])]
        loc_ex = f.get("location_exclude", [])
        self.loc_exclude = _word_pattern(loc_ex) if loc_ex else None

    def is_foreign(self, location: str) -> bool:
        """True if every listed location (separated by ';') is outside the US."""
        if not self.loc_exclude or not location:
            return False
        parts = [p for p in location.lower().split(";") if p.strip()]
        return all(self.loc_exclude.search(p) for p in parts)

    def is_atlanta(self, location: str) -> bool:
        loc = (location or "").lower()
        return any(c in loc for c in self.atlanta)

    @staticmethod
    def is_remote(location: str) -> bool:
        return "remote" in (location or "").lower()

    def title_ok(self, title: str, known_intern: bool = False) -> bool:
        t = (title or "").lower()
        if not known_intern and not self.include.search(t):
            return False
        return not (self.exclude and self.exclude.search(t))

    def keep(self, job: Job) -> bool:
        """Apply title rules, and location rules for Atlanta recipes. Also sets job.scope."""
        if not job.title or not job.company:
            return False
        if not self.title_ok(job.title, job.extra.get("known_intern", False)):
            return False
        if self.is_foreign(job.location):
            return False
        if self.is_atlanta(job.location):
            job.scope = "atlanta"
            return True
        job.scope = "us"
        if job.extra.get("recipe_scope") == "atlanta":
            # Atlanta recipes: keep remote roles, and web results whose location we couldn't read.
            return self.is_remote(job.location) or job.extra.get("location_unknown", False)
        return True
