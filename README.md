# Agentic Job Application System

Finds new internships every day and fills in the applications for you. **It never submits:** you review each filled form and click Submit yourself.

It automates three daily searches:

| Search | Sources (all free) |
|---|---|
| Atlanta internships, last 24h, on LinkedIn and Glassdoor | LinkedIn, Glassdoor, Indeed (via [JobSpy](https://github.com/speedyapply/JobSpy)) |
| "Atlanta intern" on the web, past day: postings the job boards miss | Google Jobs, past-day web search over company career sites and Greenhouse / Lever / Ashby / Workday, Atlanta rows of the Simplify internship list |
| Software and technology internships anywhere in the US, last 24h | LinkedIn, Glassdoor, Indeed, and the [SimplifyJobs](https://github.com/SimplifyJobs/Summer2027-Internships) community list |

Results are filtered (intern titles only; senior, PhD and non-US roles dropped), merged across sources, and shown in a local dashboard. Atlanta roles are listed first.

## Setup

```sh
uv sync
uv run jobagent dashboard         # open http://127.0.0.1:8000/profile and fill in your details
```

The Profile page saves to `config/profile.yaml`, and uploaded resumes go to `data/documents/`. You can also copy `config/profile.example.yaml` to `config/profile.yaml` and edit it by hand; saving from the page keeps your extra keys but drops comments.

`config/profile.yaml` and everything in `data/`, including the Chrome profile that holds your logins, are git-ignored.

## Daily use

```sh
uv run jobagent discover          # search everything now (takes a few minutes)
uv run jobagent dashboard         # open http://127.0.0.1:8000
```

In the dashboard:

- **New** lists today's postings. Click **Save**, **Skip** or **Mark applied** as you triage.
- **Auto-fill** opens the application in a dedicated Chrome window and fills in your details, resume and standard questions (work authorization, sponsorship, EEO). Questions it can't answer are **outlined in red**. A green banner says how many fields need you. Review the form, click Submit, then click **Mark applied**.
- **Find new jobs** runs discovery in the background.

The first time Auto-fill opens Chrome, sign in to LinkedIn, Google and any Workday accounts you use. The dedicated profile in `data/chrome-profile` remembers them.

### Run it on a schedule

```sh
./launchd/install.sh              # runs discovery at 8:00 and 17:00, with a macOS notification
./launchd/install.sh --uninstall
```

Logs go to `data/logs/discover.log`.

## What auto-fill covers

| Application site | Support |
|---|---|
| Greenhouse, Lever, Ashby | Full: opens the form page, fills fields, uploads your resume |
| Workday, iCIMS, SmartRecruiters, company sites | Best effort: fills any field with a recognisable label. Sites that need an account are left for you |
| LinkedIn / Glassdoor / Indeed links | Opens the posting. Click through to the company's application and run Auto-fill there, or apply by hand |

Filter the dashboard by **Auto-fill supported** to see only the fully supported ones.

### Optional: AI answers for free-text questions

Turn on **Draft remaining answers with AI** on the Profile page (`llm.enabled` in `profile.yaml`) and Claude will draft answers for the fields the rule-based filler leaves blank, such as "Why this company?" and unusual dropdowns. It only uses facts from your profile, and you still review everything. It needs Anthropic credentials (`ant auth login`, or set `ANTHROPIC_API_KEY`) and costs a few cents per application. Server-side refusal fallback is turned on. It's off by default, so everything else stays free.

## Commands

```sh
uv run jobagent discover --dry-run                 # print what would be added, save nothing
uv run jobagent discover --only simplify,web       # some sources only
uv run jobagent fill 42                            # auto-fill job #42
uv run jobagent status                             # counts by status
uv run pytest                                      # tests
```

## Tuning

Edit `config/searches.yaml` to change:

- search terms and locations;
- the Atlanta-metro city list;
- title include/exclude words;
- countries to drop;
- the Simplify categories.

## Notes and limits

- LinkedIn and Glassdoor rate-limit scrapers. Twice a day with ~50 results per query works. Running much more often can get requests blocked for a while. A blocked source is reported in the dashboard's "Searched … ago" panel, and the other sources still run.
- Free web search is noisier than Google, so some rows from the "web" source may be aggregator pages. Skip them.
- Review every auto-filled form before submitting. Label matching is good but not perfect.
