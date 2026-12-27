"""The applicant profile: which fields exist, and turning the dashboard's form into profile.yaml."""
from __future__ import annotations

import re
from pathlib import Path

from . import config

DECLINE = "Decline to self-identify"
YES_NO = ["Yes", "No"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
GENDERS = ["Male", "Female", "Non-binary", DECLINE]
RACES = ["American Indian or Alaska Native", "Asian", "Black or African American", "Hispanic or Latino",
         "Native Hawaiian or Other Pacific Islander", "White", "Two or more races", DECLINE]
VETERAN = ["I am not a protected veteran",
           "I identify as one or more of the classifications of a protected veteran", "I don't wish to answer"]
DISABILITY = ["Yes, I have a disability, or have had one in the past",
              "No, I do not have a disability and have not had one in the past", "I do not want to answer"]

# Single-value fields the form may write. Anything else in profile.yaml is kept untouched.
FIELDS = [
    "site_name", "first_name", "last_name", "preferred_name", "pronouns", "email", "phone",
    "location", "address", "city", "state", "zip", "country", "linkedin", "github", "website",
    "summary", "school", "degree", "major", "gpa", "graduation_month", "graduation_year", "available_start", "skills",
    "authorized_to_work_us", "requires_sponsorship", "willing_to_relocate", "over_18", "previously_employed",
    "how_did_you_hear", "gender", "race", "hispanic_latino", "veteran", "disability",
]
LISTS = {
    "experience": ["title", "company", "location", "start", "end", "description"],
    "projects": ["name", "link", "description"],
}
REQUIRED = {"first_name": "First name", "last_name": "Last name", "email": "Email"}
UPLOADS = {"resume": "resume_path", "cover_letter": "cover_letter_path"}
UPLOAD_TYPES = {".pdf", ".doc", ".docx", ".rtf", ".txt"}
MAX_UPLOAD = 10 * 1024 * 1024
DEFAULT_SITE_NAME = "Adnan Jobs"


def is_ready(profile: dict) -> bool:
    """Enough to be worth opening an application."""
    return all(profile.get(k) for k in REQUIRED)


def from_form(form, existing: dict) -> dict:
    """Merge submitted form values over the existing profile."""
    out = dict(existing)
    for key in FIELDS:
        if key in form:
            out[key] = str(form[key]).replace("\r\n", "\n").strip()
    for name, cols in LISTS.items():
        columns = [[str(v).replace("\r\n", "\n").strip() for v in form.getlist(f"{name}.{c}")] for c in cols]
        out[name] = [dict(zip(cols, row)) for row in zip(*columns) if any(row)]
    out["llm"] = {**(existing.get("llm") or {}), "enabled": "llm_enabled" in form}
    return out


def errors_in(profile: dict) -> dict[str, str]:
    errs = {k: f"{label} is required." for k, label in REQUIRED.items() if not profile.get(k)}
    if profile.get("email") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", profile["email"]):
        errs["email"] = "Enter a full email address, like name@example.com."
    return errs


def upload_error(filename: str, size: int) -> str | None:
    if Path(filename).suffix.lower() not in UPLOAD_TYPES:
        return "Use a PDF, Word, RTF or text file."
    if size > MAX_UPLOAD:
        return "That file is over 10 MB. Export a smaller version."
    return "That file is empty." if size == 0 else None


def save_upload(kind: str, filename: str, data: bytes) -> str:
    """Store a document under data/documents/<kind>/, keeping its name: employers see it."""
    name = re.sub(r"[^\w .()-]+", "_", re.split(r"[\\/]", filename)[-1]).strip(". ") or f"{kind}.pdf"
    folder = config.DATA_DIR / "documents" / kind
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(data)
    return str(path)


def sections_done(p: dict) -> dict[str, bool]:
    has = lambda *keys: all(p.get(k) for k in keys)  # noqa: E731
    resume = p.get("resume_path")
    return {
        "documents": bool(resume and Path(resume).is_file()),
        "personal": has("first_name", "last_name", "email", "phone"),
        "address": has("city", "state", "country"),
        "links": has("linkedin") or has("github") or has("website"),
        "education": has("school", "degree", "major", "graduation_year"),
        "experience": bool(p.get("experience")),
        "projects": bool(p.get("projects")),
        "skills": has("skills"),
        "screening": has("authorized_to_work_us", "requires_sponsorship", "willing_to_relocate", "over_18"),
        "identity": has("gender", "race", "hispanic_latino", "veteran", "disability"),
    }
