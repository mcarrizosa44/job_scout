"""Find which applicant tracking system each watchlist company uses.

For each company, tries its slug candidates against the public job-board APIs
(Greenhouse, Lever, Ashby, SmartRecruiters). The first one that returns jobs
is written back to config/watchlist.csv (ats, slug). Companies with no hit are
marked fetch_via=apify (usually Workday or a custom careers site).

Run once, then re-run occasionally (companies switch ATS):
    python ingest/discover_ats.py
"""
import csv
import time
from pathlib import Path

import requests

_CFG = Path(__file__).resolve().parents[1] / "config"
WATCHLIST = _CFG / "watchlist.csv" if (_CFG / "watchlist.csv").exists() else _CFG / "watchlist.example.csv"

PROBES = {
    "greenhouse": ("https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", lambda j: j.get("jobs")),
    "ashby": ("https://api.ashbyhq.com/posting-api/job-board/{slug}", lambda j: j.get("jobs")),
    "lever": ("https://api.lever.co/v0/postings/{slug}?mode=json&limit=1", lambda j: j if isinstance(j, list) else None),
    "smartrecruiters": ("https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=1", lambda j: j.get("content")),
}


def probe(slug):
    for ats, (url, extract) in PROBES.items():
        try:
            r = requests.get(url.format(slug=slug), timeout=15)
            if r.ok and extract(r.json()):
                return ats
        except (requests.RequestException, ValueError):
            pass
        time.sleep(0.2)  # be polite
    return None


def main(force=False):
    rows = list(csv.DictReader(WATCHLIST.open()))
    for row in rows:
        if row["ats"] and not force:
            continue
        for slug in row["slug_candidates"].split("|"):
            ats = probe(slug)
            if ats:
                row.update(ats=ats, slug=slug, fetch_via="public_api")
                break
        else:
            row.update(ats="unknown", slug="", fetch_via="apify")
        print(f"{row['company']:<28} {row['ats']:<16} {row['slug']}")

    with WATCHLIST.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)

    found = sum(r["fetch_via"] == "public_api" for r in rows)
    print(f"\n{found}/{len(rows)} companies on a free public API; {len(rows) - found} go to Apify.")


if __name__ == "__main__":
    import sys
    main(force="--force" in sys.argv)
