"""Fetch postings from the free public job-board APIs and normalize them.

Every fetcher returns a list of dicts with the same keys, so the rest of the
pipeline never cares which ATS a job came from.
"""
import html
import re
from datetime import datetime, timezone

import requests

TIMEOUT = 30
UA = {"User-Agent": "job-scout/1.0 (personal job search)"}


def _clean(text):
    """HTML -> plain text, short enough to keep token counts low later."""
    text = html.unescape(text or "")
    text = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _job(company, ats, slug, jid, title, location, url, description, posted_at,
         remote=None, salary_min=None, salary_max=None):
    loc = (location or "").strip()
    return {
        "job_id": f"{ats}:{slug}:{jid}",
        "company": company,
        "title": (title or "").strip(),
        "location": loc,
        "remote": remote if remote is not None else int(bool(re.search(r"remote|anywhere", loc, re.I))),
        "url": url,
        "description": _clean(description),
        "salary_min": salary_min,
        "salary_max": salary_max,
        "ats": ats,
        "posted_at": posted_at,
    }


def greenhouse(company, slug):
    r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
                     params={"content": "true"}, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    return [_job(company, "greenhouse", slug, j["id"], j["title"],
                 (j.get("location") or {}).get("name"), j["absolute_url"],
                 j.get("content"), j.get("updated_at") or j.get("first_published"))
            for j in r.json().get("jobs", [])]


def lever(company, slug):
    r = requests.get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"},
                     headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for j in r.json():
        cats = j.get("categories") or {}
        sal = j.get("salaryRange") or {}
        desc = (j.get("descriptionPlain") or "") + "\n" + "\n".join(
            f"{l.get('text', '')}\n{_clean(l.get('content'))}" for l in j.get("lists", []))
        posted = datetime.fromtimestamp(j["createdAt"] / 1000, tz=timezone.utc).isoformat() if j.get("createdAt") else None
        out.append(_job(company, "lever", slug, j["id"], j.get("text"), cats.get("location"),
                        j.get("hostedUrl"), desc, posted,
                        remote=int(j.get("workplaceType") == "remote") if j.get("workplaceType") else None,
                        salary_min=sal.get("min"), salary_max=sal.get("max")))
    return out


def ashby(company, slug):
    r = requests.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
                     params={"includeCompensation": "true"}, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        smin = smax = None
        for comp in (j.get("compensation") or {}).get("summaryComponents", []) or []:
            if comp.get("compensationType") == "Salary":
                smin, smax = comp.get("minValue"), comp.get("maxValue")
        out.append(_job(company, "ashby", slug, j["id"], j.get("title"), j.get("location"),
                        j.get("jobUrl"), j.get("descriptionHtml") or j.get("descriptionPlain"),
                        j.get("publishedAt"), remote=int(bool(j.get("isRemote"))),
                        salary_min=smin, salary_max=smax))
    return out


def smartrecruiters(company, slug):
    base = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
    r = requests.get(base, params={"limit": 100}, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for j in r.json().get("content", []):
        loc = j.get("location") or {}
        # list endpoint has no description; fetch detail only for titles worth it (done lazily in run_daily)
        out.append(_job(company, "smartrecruiters", slug, j["id"], j.get("name"),
                        ", ".join(filter(None, [loc.get("city"), loc.get("region")])),
                        f"https://jobs.smartrecruiters.com/{slug}/{j['id']}", "", j.get("releasedDate"),
                        remote=int(bool(loc.get("remote")))))
    return out


FETCHERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters}
