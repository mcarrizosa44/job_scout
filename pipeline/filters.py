"""Rule-based filters. Free, fast, and where most of the value is.

Each job gets kept or dropped with a human-readable reason, so the dashboard
can show exactly why something was cut (and you can tune the rules).
"""
import re

SALARY_RE = re.compile(
    r"\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d)?\s?[kK])\s*(?:-|–|—|to)\s*\$?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d)?\s?[kK])")


def _money(s):
    s = s.replace(",", "").replace(" ", "").lower()
    return int(float(s[:-1]) * 1000) if s.endswith("k") else int(s)


def parse_salary(text):
    """Return (min, max) of the first annual-looking range in the text, else (None, None)."""
    for m in SALARY_RE.finditer(text or ""):
        lo, hi = _money(m.group(1)), _money(m.group(2))
        if 40_000 <= lo <= hi <= 1_000_000:
            return lo, hi
    return None, None


def _any(patterns, text):
    return next((p for p in patterns if re.search(p, text, re.I)), None)


def _label(pattern):
    """Regex -> readable text for the 'why was this dropped' column."""
    return re.sub(r"\\b|\\|[()?^$]", "", pattern).replace(".", "")


def evaluate(job, cfg):
    """Return (status, reason, flags). Order matters: cheapest checks first."""
    title, desc, loc = job["title"], job.get("description") or "", job.get("location") or ""
    s = cfg["search"]

    if not _any(s["include_titles"], title):
        return "dropped", "title not in target roles", []
    hit = _any(s["exclude_titles"], title)
    if hit:
        return "dropped", f"title excluded ({_label(hit)})", []
    if re.search(r"product manager", title, re.I) and not _any(s["pm_allowed_if"], title + " " + desc[:1500]):
        return "dropped", "PM role without insights/analytics focus", []

    lc = cfg["location"]
    is_remote = bool(job.get("remote")) or bool(re.search(r"remote", loc, re.I))
    in_city = any(c in loc.lower() for c in lc["allowed_cities"])
    if not (is_remote and lc["remote_ok"]) and not in_city:
        return "dropped", f"location ({loc or 'unknown'})", []
    if is_remote and not in_city:
        region = _any(lc["blocked_remote_regions"], loc)
        if region:
            return "dropped", f"remote outside US ({_label(region)})", []

    hit = _any(cfg["dealbreakers"], desc)
    if hit:
        return "dropped", "clearance or citizenship required", []

    if not job.get("salary_max"):
        job["salary_min"], job["salary_max"] = parse_salary(desc)
    floor = cfg["compensation"]["base_floor_usd"]
    if job.get("salary_max") and job["salary_max"] < floor:
        return "dropped", f"pay below floor (max ${job['salary_max']:,})", []

    flags = [name for name, pats in cfg["flags"].items() if _any(pats, title + " " + desc)]
    if not job.get("salary_max"):
        flags.append("no_salary_listed")
    return "kept", None, flags


def dedupe_key(job):
    norm = lambda x: re.sub(r"[^a-z0-9]", "", (x or "").lower())
    return f"{norm(job['company'])}|{norm(job['title'])}|{norm(job.get('location'))}"
