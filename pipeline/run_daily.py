"""Daily run: fetch -> filter -> score -> save. Never applies to anything.

    python -m pipeline.run_daily              # normal run
    python -m pipeline.run_daily --no-llm     # free run, keyword scores only
    python -m pipeline.run_daily --limit 20   # only the first 20 watchlist companies (testing)
"""
import argparse
import csv
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from ingest import apify_source
from ingest.sources import FETCHERS
from pipeline import db, filters, scoring

ROOT = Path(__file__).resolve().parents[1]


def load_config():
    return yaml.safe_load((ROOT / "config" / "settings.yaml").read_text())


def watchlist_path():
    """Your full list (gitignored) if present, otherwise the public example."""
    p = ROOT / "config" / "watchlist.csv"
    return p if p.exists() else ROOT / "config" / "watchlist.example.csv"


def load_watchlist():
    return list(csv.DictReader(watchlist_path().open()))


def _recent(job, cutoff):
    ts = job.get("posted_at")
    if not ts:
        return True
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")) >= cutoff
    except ValueError:
        return True


def fetch_all(watchlist, lookback_hours, log=print):
    cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
    meta = {w["company"]: w for w in watchlist}
    api_rows = [w for w in watchlist if w["fetch_via"] == "public_api" and w.get("ats") in FETCHERS and w.get("slug")]
    jobs, errors = [], []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(FETCHERS[w["ats"]], w["company"], w["slug"]): w for w in api_rows}
        for f in as_completed(futs):
            try:
                jobs += f.result()
            except Exception as e:  # one company failing shouldn't stop the run
                errors.append(f"{futs[f]['company']}: {e.__class__.__name__}")
    apify_rows = [w for w in watchlist if w["fetch_via"] == "apify"]
    apify_jobs, apify_cost = apify_source.fetch(apify_rows, lookback_hours)
    jobs += apify_jobs
    for j in jobs:
        m = meta.get(j["company"], {})
        j.update(size_tier=m.get("size_tier"), segment=m.get("segment"), priority=m.get("priority"))
    recent = [j for j in jobs if _recent(j, cutoff)]
    log(f"Fetched {len(jobs)} postings from {len(api_rows)} companies "
        f"({len(recent)} new in last {lookback_hours}h; {len(errors)} fetch errors).")
    return recent, apify_cost, errors


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args(argv)

    cfg, watchlist = load_config(), load_watchlist()
    if args.limit:
        watchlist = watchlist[:args.limit]
    started = scoring.now()
    jobs, apify_cost, errors = fetch_all(watchlist, cfg["search"]["lookback_hours"])
    process(jobs, cfg, started=started, apify_cost=apify_cost, use_llm=not args.no_llm, notes="; ".join(errors[:20]))


def process(jobs, cfg, started=None, apify_cost=0.0, use_llm=True, db_path=db.DB_PATH, notes="", log=print):
    """Filter, dedupe, score and store. Split out so demo data can reuse it."""
    started = started or scoring.now()
    with db.connect(db_path) as con:
        seen_ids = {r[0] for r in con.execute("SELECT job_id FROM jobs")}
        seen_keys = {r[0] for r in con.execute("SELECT dedupe_key FROM jobs")}
        new, kept = [], []
        for j in jobs:
            key = filters.dedupe_key(j)
            if j["job_id"] in seen_ids or key in seen_keys:
                continue
            seen_ids.add(j["job_id"]); seen_keys.add(key)
            status, reason, flags = filters.evaluate(j, cfg)
            j.update(dedupe_key=key, filter_status=status, filter_reason=reason, flags=",".join(flags),
                     first_seen=j.get("first_seen") or started)
            new.append(j)
            if status == "kept":
                kept.append(j)

        cols = ["job_id", "dedupe_key", "company", "title", "location", "remote", "url", "description",
                "salary_min", "salary_max", "ats", "size_tier", "segment", "priority", "posted_at",
                "first_seen", "filter_status", "filter_reason", "flags"]
        con.executemany(f"INSERT OR IGNORE INTO jobs ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                        [[j.get(c) for c in cols] for j in new])
        con.executemany("INSERT OR IGNORE INTO applications (job_id, status, updated_at) VALUES (?, 'New', ?)",
                        [(j["job_id"], started) for j in kept])
        log(f"{len(new)} new after dedupe: {len(kept)} kept, {len(new) - len(kept)} dropped.")

        # ---- scoring
        sc = cfg["scoring"]
        resumes, profile = scoring.load_resumes(sc["resumes_dir"]), scoring.load_profile()
        # also score recent kept jobs that never got a Claude score (test runs, budget skips)
        backlog = [dict(r) for r in con.execute("""
            SELECT j.* FROM jobs j JOIN scores s USING(job_id)
            WHERE j.filter_status='kept' AND s.fit_score IS NULL AND j.first_seen >= datetime('now', '-3 days')""")]
        new_ids = {j["job_id"] for j in kept}
        kept = kept + [j for j in backlog if j["job_id"] not in new_ids]
        kw = scoring.keyword_scores(kept, resumes)
        ranked = sorted(kept, key=lambda j: (j.get("priority") == "high", kw.get(j["job_id"], ("", 0))[1]), reverse=True)
        to_llm = [j for j in ranked if kw[j["job_id"]][1] >= sc["llm_min_keyword_score"]][:sc["llm_top_n"]] if use_llm else []

        today = started[:10]
        spent = con.execute("SELECT COALESCE(SUM(llm_cost_usd),0) FROM runs WHERE started_at LIKE ?", (today + "%",)).fetchone()[0]
        llm, usage, cost = scoring.llm_score(to_llm, {k: v[0] for k, v in kw.items()}, resumes, profile, sc,
                                             spent_today=spent, log=log)

        for j in kept:
            best, ks = kw.get(j["job_id"], (None, None))
            r = llm.get(j["job_id"], {})
            con.execute("""INSERT OR REPLACE INTO scores
                (job_id, keyword_score, best_resume, fit_score, fit_reason, gaps, key_skills, scored_at)
                VALUES (?,?,?,?,?,?,?,?)""",
                (j["job_id"], ks, r.get("best_resume") if r.get("best_resume") in resumes else best,
                 r.get("fit_score"), r.get("fit_reason"), r.get("gaps"),
                 json.dumps(r.get("key_skills", [])), scoring.now()))

        con.execute("""INSERT INTO runs (started_at, fetched, new_jobs, kept, dropped, llm_scored, input_tokens,
                       output_tokens, cache_read_tokens, llm_cost_usd, apify_cost_usd, notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (started, len(jobs), len(new), len(kept), len(new) - len(kept), len(llm), usage["input"],
                     usage["output"], usage["cache_read"], cost, apify_cost, notes))
    log(f"Done. LLM ${cost:.4f} · Apify ${apify_cost:.2f}")


if __name__ == "__main__":
    main()
