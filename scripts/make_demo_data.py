"""Build data/demo.db: 30 days of fictional postings run through the real filters.

The companies and postings are invented so the public repo and the hosted demo
never show real job data. LLM fields are simulated (no API calls).

    python scripts/make_demo_data.py
"""
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import db, run_daily  # noqa: E402

random.seed(7)
DEMO = ROOT / "data" / "demo.db"

COMPANIES = [  # (name, size_tier, segment, priority) — all fictional
    ("Quillfeather", "startup", "ai-apps", "high"), ("Harborlight Health", "growth", "health", "high"),
    ("Tandem Loop", "startup", "smb-saas", "high"), ("Cobalt Orchard", "growth", "data-tools", ""),
    ("Fernway", "startup", "creator", ""), ("Juniper Ridge AI", "startup", "ai-apps", "high"),
    ("Mosaic Pantry", "growth", "consumer", ""), ("Kitebird", "startup", "martech", ""),
    ("Sundial Money", "growth", "fintech", ""), ("Larkspur Data", "startup", "data-infra", "high"),
    ("Pebblecrest", "large", "retail", ""), ("Overlook Health", "growth", "health", ""),
    ("Brindle & Co", "large", "insurance", ""), ("Halcyon Robotics", "growth", "robotics", ""),
    ("Waypost", "startup", "insights", "high"), ("Marigold Learning", "growth", "edtech", ""),
]
TITLES = [
    ("Senior Product Analyst, Growth", 0.75), ("Staff Analyst, AI", 0.9), ("AI Strategist, Customer Insights", 0.95),
    ("Analytics Lead, Marketing", 0.85), ("Senior Data Scientist, Consumer", 0.7), ("Voice of Customer Insights Lead", 0.95),
    ("Forward Deployed AI Analyst", 0.9), ("Applied AI Solutions Lead", 0.85), ("Senior Analytics Engineer", 0.5),
    ("Lead Analyst, Retention", 0.8), ("Product Manager, Consumer Insights", 0.7),
    # these should get filtered out
    ("Software Engineer, ML Infra", 0.1), ("Director of Analytics", 0.3), ("Data Analyst Intern", 0.1),
    ("Account Executive, Mid-Market", 0.0), ("Senior Data Scientist, Defense Programs", 0.4),
    ("Product Manager, Payments Platform", 0.2), ("Business Analyst II", 0.4),
]
LOCATIONS = ["Remote (US)", "Remote - United States", "Chicago, IL", "Chicago, IL (Hybrid)", "San Francisco, CA",
             "New York, NY", "Remote (Canada only)", "Austin, TX", "Remote"]
SKILLS = ["SQL", "Python", "LLM tooling", "prompt engineering", "retention analysis", "survey design",
          "segmentation", "Looker", "stakeholder storytelling", "marketing measurement", "NPS", "Streamlit",
          "agent workflows", "dbt", "A/B testing", "forecasting", "voice of customer", "team leadership"]


def description(title, fit):
    picks = random.sample(SKILLS, 6)
    lo = random.choice([95, 120, 135, 150, 165, 180, 190])
    hi = lo + random.choice([20, 35, 45, 60])
    lines = [
        "About the role", f"We're hiring a {title} to help teams make better decisions with data.",
        "What you'll do",
        *[f"- Own {s} for a fast-growing product area." for s in picks[:3]],
        "What we're looking for",
        *[f"- 5+ years with {s}." for s in picks[3:]],
    ]
    if "AI" in title or "Forward" in title:
        lines.append("- Hands-on experience building LLM tools, agents, and prompt engineering for business teams.")
    if "Insights" in title or "Customer" in title:
        lines.append("- Voice of customer programs, survey design, NPS and consumer insights.")
    if "Defense" in title:
        lines.append("- Must be a U.S. citizen with an active security clearance.")
    if random.random() < 0.8:
        lines.append(f"Compensation: ${lo}k - ${hi}k base plus equity.")
    lines += ["Benefits", "- Health, dental, vision.", "Equal opportunity employer."]
    return "\n".join(lines), picks


REASONS = {
    10: ["Builds LLM tools for business teams at an early-stage company, exactly the kind of work in her recent projects.",
         "Voice-of-customer lead with AI theme extraction; close to her brand research and NPS work.",
         "Player-coach analytics role on a new team, with room to build the function from scratch."],
    9: ["Applied AI role with heavy stakeholder work; strong match, slightly more client-facing than past roles.",
        "Consumer insights lead at a growth-stage company; skills match, team size unclear.",
        "Retention analytics with an AI tooling mandate; good level match."],
    8: ["Solid analytics lead match; AI is a smaller part of the role.",
        "Insights role with survey and NPS work; less modeling than recent experience."],
    7: ["Growth analytics role; skills match but the scope is narrower than her level."],
    6: ["Adjacent role leaning toward analytics engineering."],
    4: ["Experimentation-platform focus, which is a stated growth area rather than a strength."],
    1: ["More engineering than analysis; likely a poor fit."],
}
GAPS = ["none", "heavy dbt ownership", "experimentation-heavy", "healthcare claims data", "people management unclear",
        "on-site 4 days a week", "very senior SQL bar"]


def main():
    if DEMO.exists():
        DEMO.unlink()
    cfg = run_daily.load_config()
    today = datetime.now(timezone.utc).replace(hour=16, minute=0, second=0, microsecond=0)
    fits = {}
    for day in range(30, -1, -1):
        run_at = today - timedelta(days=day)
        jobs = []
        for i in range(random.randint(18, 34)):
            co, tier, seg, prio = random.choice(COMPANIES)
            title, base_fit = random.choice(TITLES)
            desc, picks = description(title, base_fit)
            jid = f"demo:{co.lower().replace(' ', '')}:{day}-{i}"
            loc = random.choice(LOCATIONS)
            jobs.append({"job_id": jid, "company": co, "title": title, "location": loc,
                         "remote": int("Remote" in loc), "url": "https://example.com/jobs/" + jid.split(":")[-1],
                         "description": desc, "salary_min": None, "salary_max": None, "ats": "demo",
                         "posted_at": run_at.isoformat(), "size_tier": tier, "segment": seg, "priority": prio,
                         "first_seen": run_at.isoformat(timespec="seconds")})
            fits[jid] = (base_fit, picks)
        run_daily.process(jobs, cfg, started=run_at.isoformat(timespec="seconds"), use_llm=False,
                          db_path=DEMO, log=lambda *_: None)

    # simulate the Claude stage for the top keyword matches each day, plus realistic statuses
    with db.connect(DEMO) as con:
        rows = con.execute("""SELECT j.job_id, j.first_seen, s.keyword_score FROM jobs j JOIN scores s USING(job_id)
                              ORDER BY j.first_seen, s.keyword_score DESC""").fetchall()
        per_day, statuses = {}, {}
        for r in rows:
            d = r["first_seen"][:10]
            per_day[d] = per_day.get(d, 0) + 1
            if per_day[d] > 25:
                continue
            base, picks = fits[r["job_id"]]
            score = max(1, min(10, round(base * 10 + random.uniform(-1.5, 1.2))))
            reason = random.choice(REASONS[max(k for k in REASONS if k <= score)])
            con.execute("UPDATE scores SET fit_score=?, fit_reason=?, gaps=?, key_skills=? WHERE job_id=?",
                        (score, reason, random.choice(GAPS if score < 9 else GAPS[:3]), json.dumps(picks[:5]), r["job_id"]))
            age = (today - datetime.fromisoformat(r["first_seen"])).days
            if age > 2 and score >= 8:
                statuses[r["job_id"]] = random.choice(["Applied", "Applied", "Applied", "Interviewing", "Skipped"])
            elif age > 2 and score <= 5:
                statuses[r["job_id"]] = "Skipped"
            elif age > 0 and score >= 7 and random.random() < 0.4:
                statuses[r["job_id"]] = "Reviewing"
        con.executemany("UPDATE applications SET status=? WHERE job_id=?", [(s, j) for j, s in statuses.items()])
        # realistic daily LLM cost for the runs table (≈25 jobs × ~2.2k tokens, batch + cache)
        for run in con.execute("SELECT run_id FROM runs").fetchall():
            n = random.randint(14, 25)
            inp, cached, out = n * random.randint(700, 1100), n * 3200, n * random.randint(150, 210)
            cost = 0.5 * (inp * 0.10 + out * 0.50 + cached * 0.01) / 1e6
            con.execute("""UPDATE runs SET llm_scored=?, input_tokens=?, output_tokens=?, cache_read_tokens=?,
                           llm_cost_usd=?, apify_cost_usd=? WHERE run_id=?""",
                        (n, inp, out, cached, cost, round(random.uniform(0.08, 0.32), 2), run["run_id"]))
        k = con.execute("SELECT COUNT(*) FROM jobs WHERE filter_status='kept'").fetchone()[0]
        t = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    print(f"demo.db: {t} postings, {k} kept, {len(statuses)} with a status")


if __name__ == "__main__":
    main()
