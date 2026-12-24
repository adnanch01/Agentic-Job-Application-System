from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

STATUSES = ("new", "shortlisted", "filled", "applied", "skipped")


@dataclass
class Job:
    title: str
    company: str
    location: str
    url: str                      # where the posting was found
    source: str                   # linkedin | glassdoor | indeed | google | web | simplify
    recipe: str = ""              # which search recipe found it
    apply_url: str = ""           # direct application link (ATS), if known
    posted_at: datetime | None = None
    description: str = ""
    scope: str = "us"             # atlanta | us
    ats: str = ""                 # greenhouse | lever | ashby | workday | ...
    extra: dict = field(default_factory=dict)

    @property
    def best_url(self) -> str:
        return self.apply_url or self.url
