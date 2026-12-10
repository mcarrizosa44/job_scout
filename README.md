# Job Scout

A personal AI recruiter. Every morning it pulls new data, analytics, and AI roles from the job boards of a few hundred companies. It filters out roles that don't fit, scores the rest against my tailored resumes, and puts the shortlist on one dashboard.

It never applies to anything. It handles the searching and sorting, and I review every role before I click Apply.

![Shortlist](docs/shortlist.png)

## Why I built it

Job searching was taking hours a day, and most of that time went into reading postings I'd reject in ten seconds. The lesson that shaped the design: **most of the value is in filtering, not scraping.** Pulling 1,000 postings is easy. Cutting them down to the dozens worth my time is the hard part, and that part can be done mostly without AI, for free.

## How it works

```
watchlist (companies + their ATS)
        │
        ▼
1. Fetch      Greenhouse, Lever, Ashby, SmartRecruiters public job-board APIs (free)
              + optional Apify actor for Workday / custom careers sites
        │
        ▼
2. Filter     rules in config/settings.yaml: title, level, location, pay floor,
              clearance/citizenship, dedupe against everything seen before      ← free, removes most postings
        │
        ▼
3. Score      stage 1: TF-IDF match against each resume → best resume + keyword score   ← free, every job
              stage 2: Claude Haiku on the top 25 only → key skills, 1–10 fit, reason, gaps
        │
        ▼
4. Review     Streamlit dashboard: shortlist, status tracking, filter audit, cost
```

## Keeping AI costs near zero

| Lever | Effect |
|---|---|
| Rule filters run before any model call | Most postings never reach Claude |
| Free TF-IDF ranking picks which jobs get scored | Only the top 25 per day go to the model |
| Claude Haiku 5.5, the smallest current model | $0.10 input / $0.50 output per million tokens |
| Prompt caching on the profile + resumes | Repeated context bills at 10% of the input price |
| Message Batches API | 50% off; results usually land in minutes |
| Job descriptions trimmed to role + requirements | Benefits and EEO boilerplate never get sent |
| Hard daily budget (`daily_budget_usd`) | The run estimates cost first and stops before going over |

A typical day scores about 25 jobs for well under a cent. Every run logs tokens and cost to the database, and the **Cost** tab charts it.

## Setup

```bash
git clone https://github.com/mcarrizosa44/job-scout && cd job-scout
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env                    # add ANTHROPIC_API_KEY (and APIFY_TOKEN if you use it)
cp config/profile.example.md config/profile.md     # who you are, what you want, what to avoid
cp config/watchlist.example.csv config/watchlist.csv  # then add your own companies
# drop your tailored resumes (.pdf/.md/.txt) into resumes/

python ingest/discover_ats.py           # finds each company's ATS and job-board slug (run once)
python -m pipeline.run_daily            # first run
streamlit run app/streamlit_app.py      # dashboard
```

Want to look around first? `python scripts/make_demo_data.py` builds 30 days of fictional postings, and the app opens them automatically when there's no real data.

### Run it every morning

```bash
./scripts/schedule_mac.sh               # 8:00 AM daily via launchd; logs to data/daily.log
```

It runs on your own machine, so your resumes, profile, and job history stay local.

## Configuration

Everything lives in `config/settings.yaml`: target titles, excluded titles, the rule that PM roles only pass with an insights or analytics focus, allowed locations, the pay floor, dealbreakers, the flags shown as chips (AI focus, player-coach, dbt-heavy, experimentation-heavy), and the scoring budget.

## Privacy

This public repo contains only code, a sample watchlist, and fictional demo data. `.gitignore` keeps these out of git: your watchlist, profile, resumes, `.env`, and `data/jobs.db`.

## Project layout

```
config/      settings.yaml, watchlist.example.csv, profile.example.md
ingest/      sources.py (ATS fetchers), discover_ats.py, apify_source.py
pipeline/    filters.py, scoring.py, db.py, run_daily.py
app/         streamlit_app.py
scripts/     make_demo_data.py, schedule_mac.sh
tests/       filter, salary-parsing, and budget tests
```

Built with Python, SQLite, scikit-learn, the Claude API, and Streamlit, with a lot of help from Claude Code.
