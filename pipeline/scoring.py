"""Two-stage scoring, built so the daily LLM bill stays at pennies.

Stage 1 (free, every kept job): TF-IDF similarity between the job and each
tailored resume. Picks the best resume and gives a keyword score.

Stage 2 (Claude Haiku, top N only): extracts key skills and gives a 1-10 fit
score with a one-line reason and gaps. Cost controls:
  - only jobs that cleared the free filters AND rank in the top N by keyword score
  - job descriptions trimmed to the parts that matter
  - candidate profile + resumes sent as a cached system prompt (cache reads are 10% of input price)
  - Message Batches API (50% off) when enabled
  - a hard daily budget: the run estimates cost first and stops before going over
"""
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------- resumes

def load_resumes(resumes_dir):
    d = ROOT / resumes_dir
    files = [f for f in d.glob("*") if f.suffix.lower() in {".pdf", ".md", ".txt"} and f.stem.lower() != "readme"] if d.exists() else []
    if not files:
        d = ROOT / "resumes_example"          # demo resumes so the repo runs out of the box
    out = {}
    for p in sorted(d.iterdir()):
        if p.stem.lower() == "readme":
            continue
        if p.suffix.lower() == ".pdf":
            from pypdf import PdfReader
            out[p.stem] = "\n".join(pg.extract_text() or "" for pg in PdfReader(p).pages)
        elif p.suffix.lower() in {".txt", ".md"}:
            out[p.stem] = p.read_text()
    return out


def load_profile():
    for name in ("profile.md", "profile.example.md"):
        p = ROOT / "config" / name
        if p.exists():
            return p.read_text()
    return ""

# ---------------------------------------------------------------- stage 1

def keyword_scores(jobs, resumes):
    """Return {job_id: (best_resume, score)} using TF-IDF cosine similarity."""
    if not jobs or not resumes:
        return {}
    names = list(resumes)
    docs = [resumes[n] for n in names] + [f"{j['title']} {j['title']} {j['description']}" for j in jobs]
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=1, max_features=20000, sublinear_tf=True)
    m = vec.fit_transform(docs)
    sims = cosine_similarity(m[len(names):], m[:len(names)])
    return {j["job_id"]: (names[row.argmax()], float(row.max())) for j, row in zip(jobs, sims)}

# ---------------------------------------------------------------- stage 2

KEEP_SECTIONS = re.compile(r"(responsib|what you|you will|you'll|requirement|qualif|about you|"
                           r"must have|nice to have|preferred|skills|experience|compensation|salary)", re.I)


def trim_description(text, max_chars=3500):
    """Keep the role/requirements parts, drop boilerplate (benefits, EEO, about-us)."""
    if len(text) <= max_chars:
        return text
    lines = text.splitlines()
    keep, on = [], False
    for ln in lines:
        if len(ln) < 80 and KEEP_SECTIONS.search(ln):
            on = True
        elif len(ln) < 60 and re.search(r"(benefit|perks|equal opportunity|about us|our values|eeo)", ln, re.I):
            on = False
        if on:
            keep.append(ln)
    out = "\n".join(keep) if len("\n".join(keep)) > 800 else text
    return out[:max_chars]


SCORE_TOOL = {
    "name": "record_fit",
    "description": "Record how well this job fits the candidate.",
    "input_schema": {
        "type": "object",
        "properties": {
            "key_skills": {"type": "array", "items": {"type": "string"}, "maxItems": 8,
                           "description": "The most important skills the job asks for, short phrases."},
            "best_resume": {"type": "string", "description": "Name of the best-fit resume, exactly as given."},
            "fit_score": {"type": "integer", "minimum": 1, "maximum": 10},
            "fit_reason": {"type": "string", "description": "One sentence, max 25 words."},
            "gaps": {"type": "string", "description": "Biggest gap or risk, max 15 words, or 'none'."},
        },
        "required": ["key_skills", "best_resume", "fit_score", "fit_reason", "gaps"],
    },
}

RUBRIC = """You screen jobs for one candidate. Score fit 1-10:
9-10 apply today: core skills match, level matches, and it hits her stated priorities.
7-8 strong: most skills match, one notable gap.
5-6 possible: adjacent role or level mismatch.
1-4 skip.
Weigh her stated preferences, not just skills. Be terse."""


def _system_blocks(profile, resumes):
    resume_txt = "\n\n".join(f"### Resume: {n}\n{t[:6000]}" for n, t in resumes.items())
    return [
        {"type": "text", "text": RUBRIC},
        # cache everything that's identical across jobs; only the job text changes per request
        {"type": "text", "text": f"## Candidate profile\n{profile}\n\n## Resumes\n{resume_txt}",
         "cache_control": {"type": "ephemeral"}},
    ]


def _params(model, system, job, hint):
    return {
        "model": model,
        "max_tokens": 300,
        "system": system,
        "tools": [SCORE_TOOL],
        "tool_choice": {"type": "tool", "name": "record_fit"},
        "messages": [{"role": "user", "content":
                      f"Company: {job['company']}\nTitle: {job['title']}\nLocation: {job.get('location')}\n"
                      f"Keyword-match suggests resume: {hint}\n\n{trim_description(job['description'])}"}],
    }


def estimate_cost(n_jobs, system_chars, avg_job_chars, cfg):
    """Rough upper bound before spending anything (4 chars ≈ 1 token)."""
    p, sc = cfg["price_per_mtok"], cfg
    disc = sc["batch_discount"] if sc["use_batch_api"] else 1.0
    sys_tok, job_tok = system_chars / 4, avg_job_chars / 4 + 120
    # worst case: no cache hits at all
    inp = n_jobs * (sys_tok + job_tok) * p["input"] * disc
    out = n_jobs * 220 * p["output"] * disc
    return (inp + out) / 1e6


def actual_cost(usage, cfg):
    p, disc = cfg["price_per_mtok"], (cfg["batch_discount"] if cfg["use_batch_api"] else 1.0)
    return disc * (usage["input"] * p["input"] + usage["output"] * p["output"]
                   + usage["cache_write"] * p["cache_write"] + usage["cache_read"] * p["cache_read"]) / 1e6


def _parse(msg):
    for block in msg.content:
        if block.type == "tool_use":
            return block.input
    return None


def _add_usage(total, u):
    total["input"] += u.input_tokens
    total["output"] += u.output_tokens
    total["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
    total["cache_write"] += getattr(u, "cache_creation_input_tokens", 0) or 0


def llm_score(jobs, hints, resumes, profile, cfg, spent_today=0.0, log=print):
    """Score jobs with Claude. Returns ({job_id: result}, usage, cost_usd)."""
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    if not jobs:
        return {}, usage, 0.0
    if not os.getenv("ANTHROPIC_API_KEY"):
        log("ANTHROPIC_API_KEY not set; skipping LLM scoring (keyword scores still saved).")
        return {}, usage, 0.0

    system = _system_blocks(profile, resumes)
    sys_chars = sum(len(b["text"]) for b in system)
    budget_left = cfg["daily_budget_usd"] - spent_today
    avg = sum(len(trim_description(j["description"])) for j in jobs) / len(jobs)
    while jobs and estimate_cost(len(jobs), sys_chars, avg, cfg) > budget_left:
        jobs = jobs[:-1]                      # drop the lowest-ranked until the estimate fits
    if not jobs:
        log(f"Daily LLM budget reached (${cfg['daily_budget_usd']:.2f}); skipping.")
        return {}, usage, 0.0

    import anthropic
    client = anthropic.Anthropic()
    results = {}

    if cfg["use_batch_api"]:
        ids = {f"j{i}": j["job_id"] for i, j in enumerate(jobs)}
        batch = client.messages.batches.create(requests=[
            {"custom_id": cid, "params": _params(cfg["model"], system, j, hints[j["job_id"]])}
            for cid, j in zip(ids, jobs)])
        log(f"Submitted batch {batch.id} with {len(jobs)} jobs; waiting for results…")
        deadline = time.time() + 60 * 50
        while batch.processing_status != "ended" and time.time() < deadline:
            time.sleep(30)
            batch = client.messages.batches.retrieve(batch.id)
        if batch.processing_status != "ended":
            log("Batch still running after 50 min; results will be picked up next run.")
            return {}, usage, 0.0
        for entry in client.messages.batches.results(batch.id):
            if entry.result.type == "succeeded":
                msg = entry.result.message
                _add_usage(usage, msg.usage)
                parsed = _parse(msg)
                if parsed:
                    results[ids[entry.custom_id]] = parsed
    else:
        for j in jobs:
            msg = client.messages.create(**_params(cfg["model"], system, j, hints[j["job_id"]]))
            _add_usage(usage, msg.usage)
            parsed = _parse(msg)
            if parsed:
                results[j["job_id"]] = parsed

    cost = actual_cost(usage, cfg)
    log(f"LLM scored {len(results)} jobs for ${cost:.4f} "
        f"({usage['input']:,} in / {usage['output']:,} out / {usage['cache_read']:,} cached).")
    return results, usage, cost


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
