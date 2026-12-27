import pytest
from fastapi.testclient import TestClient

from jobagent import config, db
from jobagent.apply.answers import answer_for, intentionally_blank
from jobagent.dashboard import app as dash
from jobagent.models import Job

BASE = {"first_name": "José", "last_name": "Doe", "email": "j@x.com"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name, path in {"CONFIG_DIR": "config", "DATA_DIR": "data", "DB_PATH": "data/jobs.db",
                       "SCREENS_DIR": "data/screens", "LOG_DIR": "data/logs"}.items():
        monkeypatch.setattr(config, name, tmp_path / path)
    return TestClient(dash.app, base_url="http://127.0.0.1:8000")


def add_job(**kw):
    defaults = dict(title="Data Intern", company="Acme", location="Atlanta, GA",
                    url="https://jobs.lever.co/acme/1", source="linkedin", scope="atlanta")
    with db.connect() as conn:
        db.upsert_job(conn, Job(**{**defaults, **kw}))
        return conn.execute("SELECT MAX(id) FROM jobs").fetchone()[0]


def test_profile_round_trip_keeps_unknown_keys_and_order(client):
    config.save_profile({"custom": "keep me", "llm": {"enabled": True, "model": "m"}})
    r = client.post("/profile", data={
        **BASE, "graduation_year": "2028",
        "experience.title": ["Analyst", ""], "experience.company": ["Beta", ""], "experience.location": ["", ""],
        "experience.start": ["May 2026", ""], "experience.end": ["", ""], "experience.description": ["a\r\nb", ""],
    }, files={"resume": ("../../My Resume.pdf", b"%PDF-1")})
    assert r.status_code == 200 and "Profile saved" in r.text and "José" in r.text
    p = config.load_profile()
    assert p["custom"] == "keep me" and p["llm"] == {"enabled": False, "model": "m"}
    assert p["graduation_year"] == "2028"
    assert len(p["experience"]) == 1 and p["experience"][0]["description"] == "a\nb"
    assert p["resume_path"] == str(config.DATA_DIR / "documents" / "resume" / "My Resume.pdf")
    assert client.get("/profile/files/resume").content == b"%PDF-1"
    client.post("/profile", data={**BASE, "remove_resume": "on"})
    assert config.load_profile()["resume_path"] == ""


def test_bad_profile_is_not_saved_but_input_is_kept(client):
    r = client.post("/profile", data={**BASE, "email": "nope", "school": "Typed School"},
                    files={"resume": ("cv.exe", b"x")})
    assert r.status_code == 422 and "Typed School" in r.text and "Use a PDF" in r.text
    assert config.profile_or_empty() == {}


def test_other_sites_cannot_reach_the_dashboard(client):
    assert client.post("/profile", data=BASE, headers={"origin": "https://evil.example"}).status_code == 403
    assert client.get("/profile", headers={"host": "evil.example"}).status_code == 403
    assert client.post("/profile", data=BASE, headers={"origin": "http://127.0.0.1:8000"}).status_code == 200


def test_status_and_filters(client):
    i = add_job()
    assert "Data Intern" in client.get("/?loc=atlanta&q=acme").text
    assert "No jobs match" in client.get("/?loc=boston").text
    r = client.post(f"/jobs/{i}/status", data={"status": "applied"}).json()
    assert r["counts"]["applied"] == 1 and r["counts"]["new"] == 0
    assert client.post(f"/jobs/{i}/status", data={"status": "x"}).status_code == 400
    assert client.get("/jobs/999").status_code == 404


def test_description_is_sanitised(client):
    i = add_job(url="javascript:alert(1)", description="**Bold** <script>x</script> [a](javascript:x) ![p](https://t/x.png)")
    html = client.get(f"/jobs/{i}").text
    assert "<strong>Bold</strong>" in html
    assert "<script>" not in html and 'href="javascript' not in html and "<img" not in html


def test_fill_needs_a_profile(client, monkeypatch):
    calls = []
    monkeypatch.setattr(dash, "_spawn", lambda *a: calls.append(a) or True)
    i = add_job()
    assert client.post(f"/jobs/{i}/fill").status_code == 409 and not calls
    config.save_profile(BASE)
    assert client.post(f"/jobs/{i}/fill").json()["started"] and len(calls) == 1


def test_current_job_answers():
    p = {"experience": [{"company": "Old", "title": "A", "end": "2024"}, {"company": "Now", "title": "B", "end": ""}],
         "skills": "Python"}
    assert answer_for("Current company", p) == "Now"
    assert answer_for("Current title", p) == "B"
    assert answer_for("Skills", p) == "Python"
    assert answer_for("Current company", {}) is None


def test_unset_eligibility_answers_are_flagged():
    assert not intentionally_blank("Will you require visa sponsorship?", {})
    assert intentionally_blank("GPA", {})
