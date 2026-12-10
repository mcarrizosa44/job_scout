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
    ("Senior Manager, Analytics", 0.95), ("Senior Data Scientist", 0.85), ("Staff Data Scientist, Growth", 0.85),
    ("Analytics Manager, Marketing", 0.9), ("Lead Data Scientist, Applied AI", 0.95), ("Staff Analyst, AI", 0.9),
    ("Senior Product Analyst, Growth", 0.8), ("Manager, Consumer Insights", 0.9), ("AI Strategist", 0.9),
    ("Senior Data Scientist, Marketing Science", 0.8), ("Forward Deployed Data Scientist", 0.85),
    ("Lead Analyst, Retention", 0.8), ("Senior Analytics Engineer", 0.5), ("Product Manager, Consumer Insights", 0.7),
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
    if "AI" in title or "Forward" in title or "Data Scientist" in title:
        lines.append("- Hands-on experience building LLM tools, agents, and prompt engineering for business teams.")
    if "Manager" in title and "Product" not in title:
        lines.append("- Lead and mentor a team of analysts while staying hands-on (player-coach).")
    if "Insights" in title or "Customer" in title:
        lines.append("- Voice of customer programs, survey design, NPS and consumer insights.")
    if "Defense" in title:
        lines.append("- Must be a U.S. citizen with an active security clearance.")
    if random.random() < 0.9:
        lines.append(f"Compensation: ${lo}k - ${hi}k base plus equity.")
    lines += ["Benefits", "- Health, dental, vision.", "Equal opportunity employer."]
    return "\n".join(lines), picks


def reason_for(title, score):
    """Fictional fit reasons that match the role, so the demo reads believably."""
    t = title.lower()
    if score <= 4:
        return random.choice(["Experimentation-platform focus, a stated growth area rather than a strength.",
                              "More engineering than analysis; likely a poor fit."])
    if score <= 6:
        return "Adjacent role leaning toward analytics engineering; worth a skim, not a priority."
    strong = score >= 9
    if " ai" in " " + t or "forward deployed" in t or "strategist" in t:
        return ("Builds LLM tools for business teams, the same kind of work as her recent agent and workflow projects."
                if strong else "AI-focused role with a good skills match; less hands-on building than she'd like.")
    if "manager" in t:
        return ("Player-coach analytics role on a new team, with room to build the function from scratch."
                if strong else "Manager scope with a solid skills match; team size isn't stated.")
    if "insights" in t:
        return ("Consumer insights and voice-of-customer work that lines up with her brand research and NPS background."
                if strong else "Insights role with survey work; lighter on modeling than her recent experience.")
    if "data scientist" in t:
        return ("Growth data science on consumer behavior; matches her retention and creator-tier modeling."
                if strong else "Data science role with a good skills match; more experimentation than she prefers.")
    return ("Growth analytics at a growth-stage company; core skills and level both match."
            if strong else "Solid analytics match at a narrower scope than her level.")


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
        per_day, statuses, top_titles = {}, {}, {}
        for r in rows:
            d = r["first_seen"][:10]
            per_day[d] = per_day.get(d, 0) + 1
            if per_day[d] > 25:
                continue
            base, picks = fits[r["job_id"]]
            score = max(1, min(10, round(base * 10 + random.uniform(-1.5, 1.2))))
            title = con.execute("SELECT title FROM jobs WHERE job_id=?", (r["job_id"],)).fetchone()[0]
            wk = (r["first_seen"][:10] >= (today - timedelta(days=7)).isoformat()[:10], title)
            if score >= 9 and top_titles.get(wk):
                score = random.choice([7, 8])   # keep the demo shortlist varied: one top score per title per week
            if score >= 9:
                top_titles[wk] = True
            reason = reason_for(title, score)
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
        # feature a few headline roles at the top of this week's shortlist
        for title, score in [("Senior Manager, Analytics", 10), ("Senior Data Scientist", 10), ("Lead Data Scientist, Applied AI", 9)]:
            row = con.execute("""SELECT j.job_id FROM jobs j WHERE j.title=? AND j.filter_status='kept'
                                 ORDER BY j.first_seen DESC LIMIT 1""", (title,)).fetchone()
            if row:
                con.execute("UPDATE scores SET fit_score=?, fit_reason=?, gaps=? WHERE job_id=?",
                            (score, reason_for(title, score), "none" if score == 10 else "experimentation-heavy", row[0]))
                con.execute("UPDATE applications SET status='New' WHERE job_id=?", (row[0],))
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
