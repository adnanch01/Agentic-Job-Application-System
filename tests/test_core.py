from jobagent.apply.answers import answer_for, pick_option
from jobagent.apply.detect import detect_ats, parse_ats_ids
from jobagent.dedupe import canonical_url, dedupe_key
from jobagent.filters import JobFilter
from jobagent.models import Job

CFG = {
    "filters": {
        "title_include": ["intern", "internship", "co-op"],
        "title_exclude": ["phd", "senior", "manager"],
        "location_exclude": ["uk", "london", "canada"],
    },
    "atlanta_metro": ["atlanta", "alpharetta", "marietta"],
}
PROFILE = {
    "first_name": "Jane", "last_name": "Doe", "email": "j@x.com", "requires_sponsorship": "No",
    "authorized_to_work_us": "Yes", "gender": "Decline to self-identify",
    "veteran": "I am not a protected veteran", "graduation_month": "May", "graduation_year": "2028",
}


def job(title="Software Engineer Intern", company="Acme", location="Atlanta, GA", **kw):
    return Job(title=title, company=company, location=location, url="https://x", source="linkedin", **kw)


# --- filters ---------------------------------------------------------------
def test_title_rules():
    f = JobFilter(CFG)
    assert f.keep(job())
    assert f.keep(job(title="Summer Internship - Data"))
    assert not f.keep(job(title="Software Engineer"))
    assert not f.keep(job(title="Senior Software Engineer Intern"))
    assert not f.keep(job(title="PhD Research Intern"))
    assert not f.keep(job(title="International Sales Rep"))  # "intern" must be a whole word


def test_known_intern_skips_title_rule():
    assert JobFilter(CFG).keep(job(title="Software Engineer", extra={"known_intern": True}))


def test_scope_and_atlanta_recipe_rules():
    f = JobFilter(CFG)
    j = job(location="Alpharetta, GA")
    assert f.keep(j) and j.scope == "atlanta"
    j = job(location="Austin, TX")
    assert f.keep(j) and j.scope == "us"
    assert not f.keep(job(location="Austin, TX", extra={"recipe_scope": "atlanta"}))
    assert f.keep(job(location="Remote", extra={"recipe_scope": "atlanta"}))


def test_foreign_locations_dropped():
    f = JobFilter(CFG)
    assert not f.keep(job(location="London, UK"))
    assert f.keep(job(location="London, UK; New York, NY"))


# --- dedupe ----------------------------------------------------------------
def test_dedupe_key_matches_variants():
    a = dedupe_key("Acme, Inc.", "Software Engineer Intern (Summer 2027)", "Atlanta, GA, USA")
    b = dedupe_key("ACME", "Software Engineering Internship - Summer 2027", "Atlanta, Georgia")
    c = dedupe_key("Acme Corp", "Intern - Software Engineer", "Atlanta")
    assert a == c
    assert a != b  # "engineering" vs "engineer" stays distinct; URL match catches the rest
    assert dedupe_key("Acme", "Data Intern", "Atlanta") != dedupe_key("Acme", "Software Intern", "Atlanta")


def test_canonical_url_strips_tracking():
    assert canonical_url("https://Jobs.Lever.co/acme/123/?utm_source=x&lever-source=li#top") == \
        "https://jobs.lever.co/acme/123"
    assert canonical_url("https://boards.greenhouse.io/acme/jobs/9?gh_src=abc") == \
        "https://boards.greenhouse.io/acme/jobs/9"


# --- ATS detection ---------------------------------------------------------
def test_detect_ats():
    assert detect_ats("https://job-boards.greenhouse.io/acme/jobs/123") == "greenhouse"
    assert detect_ats("https://acme.com/careers?gh_jid=123") == "greenhouse"
    assert detect_ats("https://jobs.lever.co/acme/abc-def") == "lever"
    assert detect_ats("https://jobs.ashbyhq.com/acme/uuid") == "ashby"
    assert detect_ats("https://acme.wd5.myworkdayjobs.com/en-US/External/job/x") == "workday"
    assert detect_ats("https://www.linkedin.com/jobs/view/1") == "linkedin"
    assert detect_ats("https://evil-greenhouse.io.example.com/x") == "other"


def test_parse_ats_ids():
    assert parse_ats_ids("https://boards.greenhouse.io/acme/jobs/123")[ "job_id"] == "123"
    assert parse_ats_ids("https://jobs.lever.co/acme/abc/apply") == {"ats": "lever", "board": "acme", "job_id": "abc"}
    assert parse_ats_ids("https://jobs.ashbyhq.com/acme/u-1")["board"] == "acme"


# --- answers ---------------------------------------------------------------
def test_answer_for():
    assert answer_for("First Name *", PROFILE) == "Jane"
    assert answer_for("Full name", PROFILE) == "Jane Doe"
    assert answer_for("Will you now or in the future require visa sponsorship?", PROFILE) == "No"
    assert answer_for("Are you legally authorized to work in the United States?", PROFILE) == "Yes"
    assert answer_for("Expected graduation date", PROFILE) == "May 2028"
    assert answer_for("Why do you want to work here?", PROFILE) is None


def test_pick_option():
    assert pick_option(["Select...", "Yes", "No"], "Yes") == 1
    assert pick_option(["Yes, I am authorized", "No, I am not"], "No") == 1
    assert pick_option(["Male", "Female", "I don't wish to answer"], "Decline to self-identify") == 2
    assert pick_option(["I identify as one or more of the classifications of protected veteran",
                        "I am not a protected veteran", "I don't wish to answer"],
                       "I am not a protected veteran") == 1
    assert pick_option(["Red", "Blue"], "Yes") is None
    assert pick_option(["High School", "Associate's Degree", "Bachelor's Degree", "Master's Degree"],
                       "Bachelor of Science") == 2


def test_answer_guards():
    # Long legal text that happens to mention "email" must not get the email address.
    assert answer_for("ELECTRONIC RECORD DISCLOSURE " + "please email us " * 20, PROFILE) is None
    # Work authorization answers are about the US only.
    assert answer_for("Are you legally able to work in Canada?", PROFILE) is None
    # Yes/no questions don't get non-yes/no profile values.
    assert answer_for("If in your final year, can your university push out your graduation date?", PROFILE) is None
    assert answer_for("Have you served in the military?", PROFILE) == "I am not a protected veteran"
