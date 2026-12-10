"""Optional: Workday / custom careers sites via an Apify actor.

Only runs when APIFY_TOKEN is set, and only for watchlist rows with
fetch_via=apify. Costs are logged per run so the dashboard can show them.

Pick any Apify actor that takes a list of company careers URLs or names and
returns postings; set its id in APIFY_ACTOR. The mapping below expects the
common fields (title, company, location, url, description, postedAt) and
should be adjusted to the actor you choose.
"""
import os


def fetch(companies, lookback_hours=26):
    token = os.getenv("APIFY_TOKEN")
    actor = os.getenv("APIFY_ACTOR")
    if not token or not actor or not companies:
        return [], 0.0

    from apify_client import ApifyClient  # imported lazily so it's optional

    client = ApifyClient(token)
    run = client.actor(actor).call(run_input={
        "companies": [c["company"] for c in companies],
        "maxAgeHours": lookback_hours,
        "keywords": ["analyst", "analytics", "data scientist", "insights", "AI"],
    }, max_total_charge_usd=float(os.getenv("APIFY_MAX_USD_PER_RUN", "0.50")))

    meta = {c["company"].lower(): c for c in companies}
    jobs = []
    for item in client.dataset(run["defaultDatasetId"]).iterate_items():
        co = item.get("company") or item.get("companyName") or ""
        jobs.append({
            "job_id": f"apify:{item.get('id') or item.get('url')}",
            "company": meta.get(co.lower(), {}).get("company", co),
            "title": item.get("title", ""),
            "location": item.get("location", ""),
            "remote": int("remote" in (item.get("location") or "").lower()),
            "url": item.get("url"),
            "description": item.get("description", ""),
            "salary_min": item.get("salaryMin"),
            "salary_max": item.get("salaryMax"),
            "ats": "apify",
            "posted_at": item.get("postedAt"),
        })
    cost = float(run.get("usageTotalUsd") or 0.0)
    return jobs, cost
