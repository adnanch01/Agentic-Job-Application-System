"""Map a form question to an answer from profile.yaml, and pick the matching option."""
from __future__ import annotations

import re

# (pattern on the field's label/name, profile key or callable). First match wins, so order matters:
# specific questions come before general ones ("sponsorship" before "authorized").
RULES: list[tuple[str, str]] = [
    (r"preferred (first )?name|nickname", "preferred_name"),
    (r"first[\s_-]*name|given name|fname", "first_name"),
    (r"last[\s_-]*name|surname|family name|lname", "last_name"),
    (r"^(full |legal |your )?name\b|^name$", "_full_name"),
    (r"e-?mail", "email"),
    (r"phone|mobile|cell", "phone"),
    (r"linkedin", "linkedin"),
    (r"github", "github"),
    (r"portfolio|website|personal (site|url)|other (url|link)", "website"),
    (r"sponsor|visa|h-?1b", "requires_sponsorship"),
    (r"authori[sz]ed|legally (eligible|permitted|able) to work|right to work|eligible to work", "authorized_to_work_us"),
    (r"relocat", "willing_to_relocate"),
    (r"18 years|over 18|at least 18|age of 18", "over_18"),
    (r"(previously|ever|formerly) (been )?(employed|worked)|worked (for|at) .* before", "previously_employed"),
    (r"how did you (hear|find|learn)|referral source|source of (application|referral)", "how_did_you_hear"),
    (r"hispanic|latin[oax]", "hispanic_latino"),
    (r"\brace\b|ethnicit", "race"),
    (r"gender|\bsex\b", "gender"),
    (r"veteran|military|armed forces", "veteran"),
    (r"end date year|graduation year", "graduation_year"),
    (r"end date month", "graduation_month"),
    (r"disabilit", "disability"),
    (r"pronoun", "pronouns"),
    (r"(school|university|college|institution)( name)?$|^school|university|college", "school"),
    (r"\bdegree\b", "degree"),
    (r"major|discipline|field of study|area of study|concentration", "major"),
    (r"\bgpa\b|grade point", "gpa"),
    (r"graduat.*year|year of graduation|class of", "graduation_year"),
    (r"graduat.*month", "graduation_month"),
    (r"(expected )?graduation( date)?|grad date", "_graduation"),
    (r"start date|available to start|availability|when can you start", "available_start"),
    (r"zip|postal", "zip"),
    (r"street|address line 1|^address", "address"),
    (r"\bcity\b", "city"),
    (r"\bstate\b|province", "state"),
    (r"country", "country"),
    (r"current (company|employer|organi[sz]ation)", "_current_company"),
    (r"current (job )?(title|role|position)", "_current_title"),
    (r"^((key|technical|relevant) )?skills\b", "skills"),
    (r"current location|location|where are you (located|based)", "location"),
]
_COMPILED = [(re.compile(p, re.I), key) for p, key in RULES]

RESUME = re.compile(r"resume|résumé|\bcv\b|curriculum", re.I)
COVER = re.compile(r"cover\s*letter", re.I)
# Never click anything that could send the application.
SUBMIT = re.compile(r"submit|send application|apply now|^apply$|finish|complete application", re.I)


_QUESTION = re.compile(r"^(are|do|does|did|is|have|has|will|would|can|could|if|were|was)\b", re.I)
# Keys whose answer makes sense for a yes/no-style question.
_QUESTION_KEYS = {"requires_sponsorship", "authorized_to_work_us", "willing_to_relocate", "over_18",
                  "previously_employed", "how_did_you_hear", "hispanic_latino", "race", "gender",
                  "veteran", "disability", "pronouns"}
# Left blank in the profile, these still get flagged: employers nearly always require them.
_ALWAYS_FLAG = {"requires_sponsorship", "authorized_to_work_us", "willing_to_relocate", "over_18",
                "previously_employed"}
_OTHER_COUNTRY = re.compile(
    r"canada|canadian|united kingdom|\buk\b|britain|europe|\beu\b|india|australia|mexico|germany|"
    r"france|ireland|singapore|israel|brazil|japan|china", re.I)
_MAX_LABEL = 160  # longer "labels" are legal text or instructions: leave them for a human


def _current_job(profile: dict) -> dict:
    """The experience entry with no end date (or "Present")."""
    for e in profile.get("experience") or []:
        if str(e.get("end") or "").strip().lower() in ("", "present", "current", "now"):
            return e
    return {}


def answer_for(label: str, profile: dict) -> str | None:
    text = " ".join((label or "").replace("✱", " ").split())
    if not text or len(text) > _MAX_LABEL:
        return None
    is_question = bool(_QUESTION.match(text))
    for pat, key in _COMPILED:
        if pat.search(text):
            if is_question and key not in _QUESTION_KEYS:
                return None
            if key in ("requires_sponsorship", "authorized_to_work_us") and _OTHER_COUNTRY.search(text):
                return None  # profile answers are about the US
            if key == "how_did_you_hear" and re.search(r"if you|referr(ed|al) by|name of", text, re.I):
                return None  # asks for a person's name, not the source
            if key == "_full_name":
                return f"{profile.get('first_name', '')} {profile.get('last_name', '')}".strip() or None
            if key == "_graduation":
                return f"{profile.get('graduation_month', '')} {profile.get('graduation_year', '')}".strip() or None
            if key in ("_current_company", "_current_title"):
                return _current_job(profile).get(key.removeprefix("_current_")) or None
            v = profile.get(key)
            return str(v) if v not in (None, "") else None
    return None


_OPTIONAL_LINKS = re.compile(r"twitter|\bx\.com\b|website|blog|portfolio|other (url|link|website)|current company|middle name", re.I)


def intentionally_blank(label: str, profile: dict) -> bool:
    """True for optional fields the user chose not to fill (e.g. empty `website` in the profile)."""
    text = " ".join((label or "").split())
    if _OPTIONAL_LINKS.search(text) and not profile.get("website"):
        return True
    for pat, key in _COMPILED:
        if pat.search(text):
            if key in _ALWAYS_FLAG:
                return False
            return not key.startswith("_") and profile.get(key) in (None, "")
    return False


_DECLINE = re.compile(r"decline|prefer not|don.?t wish|do not wish|not to (answer|disclose|say)|choose not", re.I)


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", (s or "").lower()).split())


def pick_option(options: list[str], answer: str) -> int | None:
    """Index of the option that best matches the answer, or None."""
    if not options or not answer:
        return None
    a = _norm(answer)
    normed = [_norm(o) for o in options]
    for i, o in enumerate(normed):
        if o == a:
            return i
    if a in ("yes", "no"):
        for i, o in enumerate(normed):
            if o.split()[:1] == [a]:
                return i
        return None
    if _DECLINE.search(answer):
        for i, o in enumerate(options):
            if _DECLINE.search(o):
                return i
    for i, o in enumerate(normed):
        if o and (o.startswith(a) or a.startswith(o)):
            return i
    for i, o in enumerate(normed):
        if o and (a in o or o in a):
            return i
    # Same leading word: "Bachelor of Science" → "Bachelor's Degree".
    first = a.split()[0] if a else ""
    if len(first) >= 5:
        hits = [i for i, o in enumerate(normed) if o.split()[:1] == [first]]
        if len(hits) == 1:
            return hits[0]
    # Best word overlap, if it's convincing.
    aw = set(a.split())
    best, best_score = None, 0.0
    for i, o in enumerate(normed):
        ow = set(o.split())
        if not ow:
            continue
        score = len(aw & ow) / len(aw | ow)
        if score > best_score:
            best, best_score = i, score
    return best if best_score >= 0.5 else None
