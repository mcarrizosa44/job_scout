import yaml
from pathlib import Path

from pipeline import filters, scoring

CFG = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "settings.yaml").read_text())


def job(title="Senior Product Analyst", location="Remote (US)", description="", **kw):
    return {"job_id": "t:1", "company": "Acme", "title": title, "location": location,
            "remote": int("remote" in location.lower()), "description": description, **kw}


def test_keeps_target_remote_role():
    assert filters.evaluate(job(description="Pay: $160k - $190k"), CFG)[0] == "kept"


def test_drops_director_titles():
    status, reason, _ = filters.evaluate(job(title="Director of Analytics"), CFG)
    assert status == "dropped" and "director" in reason


def test_drops_clearance():
    assert filters.evaluate(job(description="Must be a U.S. citizen with clearance."), CFG)[0] == "dropped"


def test_drops_pay_below_floor():
    status, reason, _ = filters.evaluate(job(description="$110,000 - $130,000"), CFG)
    assert status == "dropped" and "floor" in reason


def test_location_rules():
    assert filters.evaluate(job(location="Chicago, IL"), CFG)[0] == "kept"
    assert filters.evaluate(job(location="Austin, TX"), CFG)[0] == "dropped"
    assert filters.evaluate(job(location="Remote (Canada only)"), CFG)[0] == "dropped"


def test_pm_needs_insights_focus():
    assert filters.evaluate(job(title="Product Manager, Payments"), CFG)[0] == "dropped"
    assert filters.evaluate(job(title="Product Manager, Consumer Insights"), CFG)[0] == "kept"


def test_salary_parsing():
    assert filters.parse_salary("Base $150k–$180k plus equity") == (150_000, 180_000)
    assert filters.parse_salary("$165,000 to $210,000") == (165_000, 210_000)
    assert filters.parse_salary("401k match") == (None, None)


def test_flags():
    _, _, flags = filters.evaluate(job(description="Build LLM agents. Player-coach role. $170k-$200k"), CFG)
    assert "ai_priority" in flags and "player_coach" in flags


def test_budget_guard_estimates_before_spending():
    cfg = CFG["scoring"]
    est = scoring.estimate_cost(25, system_chars=12_000, avg_job_chars=3_500, cfg=cfg)
    assert est < cfg["daily_budget_usd"]  # default top-25 run fits the default budget


def test_engineering_titles_dropped():
    for t in ["Sr. AI Engineer", "Engineering Manager, Search", "Machine Learning Engineer", "Research Engineer, Pretraining"]:
        assert filters.evaluate(job(title=t), CFG)[0] == "dropped", t
    assert filters.evaluate(job(title="Senior Analytics Engineer"), CFG)[0] == "kept"


def test_city_listing_marked_remote_is_not_remote():
    assert filters.evaluate(job(title="Senior Data Scientist", location="Lincoln, NE", remote=1), CFG)[0] == "dropped"
    assert filters.evaluate(job(title="Senior Data Scientist", location="Edmonton, AB", remote=1), CFG)[0] == "dropped"
    assert filters.evaluate(job(title="Senior Data Scientist", location="Remote - USA", remote=1), CFG)[0] == "kept"
