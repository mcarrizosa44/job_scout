"""Job Scout dashboard.

    streamlit run app/streamlit_app.py

Reads data/jobs.db (your real runs) or falls back to data/demo.db (fictional).
The app ranks and links. You review and click Apply yourself.
"""
import html
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.db import SCHEMA  # noqa: E402

REAL, DEMO = ROOT / "data" / "jobs.db", ROOT / "data" / "demo.db"
DB = REAL if REAL.exists() else DEMO
IS_DEMO = DB == DEMO

STATUSES = ["New", "Reviewing", "Applied", "Interviewing", "Skipped"]
STATUS_COLOR = {"New": "#DDE3EC", "Reviewing": "#C9902E", "Applied": "#2AA382",
                "Interviewing": "#7389DA", "Skipped": "#6E7A8E"}
FLAG_LABEL = {"ai_priority": "AI focus", "player_coach": "Player-coach", "no_salary_listed": "No salary listed",
              "heavy_dbt": "dbt-heavy", "experimentation_heavy": "Experimentation-heavy"}
TIER_LABEL = {"startup": "Startup", "growth": "Growth", "large": "Large"}

# dark ink theme: deep blue surfaces, warm marigold reserved for fit scores
BG, PANEL, RAISED, RULE = "#0E1624", "#141E30", "#1A2740", "#25344D"
INK, MUTED, DIM, MARIGOLD, BAR = "#E6EBF2", "#97A3B8", "#5F6D84", "#F0B03A", "#7389DA"

st.set_page_config(page_title="Job Scout", page_icon="◎", layout="wide", initial_sidebar_state="expanded")

# ------------------------------------------------------------------ styles
st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,600;12..96,700&family=Figtree:wght@400;500;600&display=swap');
:root {{ --display: 'Bricolage Grotesque', 'Figtree', system-ui, sans-serif; }}
html, body, .stApp {{ font-variant-numeric: tabular-nums; }}
.stApp {{ background:
  radial-gradient(1200px 500px at 85% -10%, rgba(115,137,218,.10), transparent 60%), {BG}; }}
[data-testid="stHeader"] {{ background: transparent; }}
#MainMenu, footer, [data-testid="stDecoration"] {{ display: none; }}
.block-container {{ padding-top: 2.4rem; padding-bottom: 4rem; max-width: 1160px; }}

[data-testid="stSidebar"] {{ background: {PANEL}; border-right: 1px solid {RULE}; min-width: 330px; }}
[data-testid="stSidebar"] h3 {{ font-family: var(--display); font-weight: 600; font-size: 1rem; color: {INK};
  margin: 1.2rem 0 .3rem; }}
[data-testid="stSidebar"] label p {{ color: {MUTED}; }}

.mast {{ display: flex; justify-content: space-between; align-items: center; gap: 1rem; flex-wrap: wrap; }}
.mast h1 {{ font-family: var(--display); font-weight: 700; font-size: 1.25rem; margin: 0; padding: 0; color: {INK};
  display: flex; align-items: center; gap: .65rem; }}
.mast h1 .demo-pill {{ margin-left: .2rem; }}
.mark {{ display: inline-block; flex: none; width: 22px; height: 22px; border-radius: 50%; border: 2px solid {MARIGOLD}; position: relative; }}
.mark::after {{ content: ""; position: absolute; inset: 5px; border-radius: 50%; background: {MARIGOLD}; }}
.mast .meta {{ color: {MUTED}; font-size: .88rem; }}
.demo-pill {{ padding: .12rem .6rem; border-radius: 999px; border: 1px solid {RULE}; background: {RAISED};
  font-size: .76rem; font-weight: 500; color: {MUTED}; }}

/* the funnel sentence: the page's one loud moment */
.funnel {{ font-family: var(--display); font-weight: 500; color: {MUTED};
  font-size: clamp(1.7rem, 3.6vw, 2.75rem); line-height: 1.12; letter-spacing: -0.025em;
  margin: 2rem 0 .6rem; max-width: 26ch; }}
.funnel b {{ font-weight: 700; color: {INK}; }}
.funnel b.hot {{ color: {MARIGOLD}; }}
.funnel-note {{ color: {DIM}; font-size: .93rem; margin-bottom: 1.8rem; max-width: 64ch; line-height: 1.55; }}

.stTabs [data-baseweb="tab-list"] {{ gap: 1.8rem; border-bottom: 1px solid {RULE}; }}
.stTabs [data-baseweb="tab"] {{ padding: .55rem 0; font-weight: 500; color: {DIM}; background: transparent; }}
.stTabs [aria-selected="true"] {{ color: {INK}; }}
.stTabs [data-baseweb="tab-highlight"] {{ background: {INK}; height: 2px; }}
.stTabs [data-baseweb="tab-border"] {{ display: none; }}

/* shortlist rows: one raised surface each; top fits get a marigold edge */
[class*="st-key-row_"] {{ background: {PANEL}; border: 1px solid {RULE} !important; border-radius: 16px;
  padding: 1.15rem 1.3rem 1.05rem !important; margin-bottom: .7rem; }}
[class*="st-key-row_top"] {{ box-shadow: inset 3px 0 0 {MARIGOLD}; }}
.row {{ display: grid; grid-template-columns: 60px 1fr; gap: 1.1rem; align-items: start; }}
.fit {{ width: 52px; height: 52px; border-radius: 50%; display: grid; place-items: center;
  font-family: var(--display); font-weight: 700; font-size: 1.35rem; }}
.fit.top {{ background: {MARIGOLD}; color: {BG}; }}
.fit.good {{ border: 2px solid {MARIGOLD}; color: {MARIGOLD}; }}
.fit.ok {{ border: 1.5px solid {RULE}; color: {MUTED}; }}
.fit.none {{ border: 1.5px dashed {RULE}; color: {DIM}; font-size: .78rem; font-family: inherit; font-weight: 500; }}
.role {{ font-family: var(--display); font-weight: 600; font-size: 1.14rem; line-height: 1.25; color: {INK};
  margin: 0; letter-spacing: -0.01em; }}
.co {{ color: {INK}; font-weight: 500; }}
.facts {{ color: {MUTED}; font-size: .87rem; margin-top: .2rem; display: flex; flex-wrap: wrap; gap: .1rem 1rem; }}
.why {{ margin: .6rem 0 .1rem; color: #C8D0DC; font-size: .94rem; line-height: 1.5; max-width: 66ch; }}
.gap {{ color: {DIM}; font-size: .86rem; margin-top: .15rem; }}
.chips {{ display: flex; flex-wrap: wrap; gap: .35rem; margin-top: .65rem; }}
.chip {{ font-size: .76rem; padding: .14rem .55rem; border-radius: 6px; background: {RAISED}; color: #C8D0DC; }}
.chip.flag {{ background: transparent; border: 1px solid {RULE}; color: {MUTED}; }}
.chip.flag.ai {{ border-color: rgba(240,176,58,.55); color: {MARIGOLD}; }}
.resume {{ font-size: .82rem; color: {DIM}; line-height: 1.4; margin-bottom: .45rem; }}
.resume b {{ color: {INK}; font-weight: 600; font-size: .88rem; }}

.lede {{ font-size: 1.04rem; color: {MUTED}; max-width: 66ch; margin: .6rem 0 1.2rem; line-height: 1.55; }}
.lede b {{ font-family: var(--display); font-weight: 700; color: {INK}; }}
.lede code, .funnel-note code {{ background: {RAISED}; color: {INK}; }}
.empty {{ padding: 2.5rem 0; color: {MUTED}; max-width: 52ch; }}
.empty b {{ color: {INK}; }}
.status-dot {{ display: inline-block; width: .55rem; height: .55rem; border-radius: 50%; margin-right: .4rem; vertical-align: 1px; }}
.legend {{ color: {MUTED}; font-size: .88rem; margin: 0 0 1rem; display: flex; flex-wrap: wrap; gap: .3rem 1.2rem; }}

.stLinkButton a {{ background: {INK}; color: {BG} !important; border: 0; border-radius: 10px; font-weight: 600; }}
.stLinkButton a:hover {{ background: #FFFFFF; }}
[data-testid="stSelectbox"] div[data-baseweb="select"] > div {{ background: {RAISED}; border-color: {RULE}; border-radius: 10px; }}
[data-testid="stDataFrame"], [data-testid="stDataEditor"] {{ border: 1px solid {RULE}; border-radius: 12px; overflow: hidden; }}
:focus-visible {{ outline: 2px solid {MARIGOLD} !important; outline-offset: 2px; }}
@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; animation: none !important; }} }}
</style>
""", unsafe_allow_html=True)


def tight(markup):
    """Collapse indentation so Markdown never mistakes nested HTML for a code block."""
    return "".join(line.strip() for line in markup.splitlines())


# ------------------------------------------------------------------ data
def con():
    c = sqlite3.connect(DB)
    c.executescript(SCHEMA)
    return c


@st.cache_data(ttl=60)
def load(db_mtime):
    with con() as c:
        jobs = pd.read_sql("""
            SELECT j.*, s.keyword_score, s.best_resume, s.fit_score, s.fit_reason, s.gaps, s.key_skills,
                   COALESCE(a.status, 'New') AS status, a.notes
            FROM jobs j LEFT JOIN scores s USING(job_id) LEFT JOIN applications a USING(job_id)""", c)
        runs = pd.read_sql("SELECT * FROM runs ORDER BY started_at", c)
    for col in ("first_seen", "posted_at"):
        jobs[col] = pd.to_datetime(jobs[col], utc=True, errors="coerce", format="ISO8601")
    runs["started_at"] = pd.to_datetime(runs["started_at"], utc=True, format="ISO8601")
    jobs["flag_list"] = jobs["flags"].fillna("").map(lambda s: [f for f in s.split(",") if f])
    return jobs, runs


def set_status(job_id, status):
    with con() as c:
        c.execute("""INSERT INTO applications (job_id, status, updated_at) VALUES (?, ?, ?)
                     ON CONFLICT(job_id) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at""",
                  (job_id, status, datetime.now(timezone.utc).isoformat(timespec="seconds")))
    load.clear()


jobs, runs = load(DB.stat().st_mtime if DB.exists() else 0)

if jobs.empty:
    st.markdown("""<div class="empty"><b>No jobs yet.</b> Run <code>python -m pipeline.run_daily</code> to fetch
    today's postings, or <code>python scripts/make_demo_data.py</code> to explore with fictional data.</div>""",
                unsafe_allow_html=True)
    st.stop()

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.markdown("### Show")
    window = st.segmented_control("Posted in", ["Today", "Week", "Month", "All"], default="Week",
                                  label_visibility="collapsed")
    min_fit = st.slider("Minimum fit score", 1, 10, 7,
                        help="Claude's 1–10 fit. Jobs Claude hasn't scored yet still show, after the scored ones.")
    tiers = st.pills("Company size", list(TIER_LABEL), default=list(TIER_LABEL),
                     format_func=TIER_LABEL.get, selection_mode="multi")
    only_priority = st.toggle("Only my priority companies", False)
    need_flags = st.pills("Must have", ["ai_priority", "player_coach"], format_func=FLAG_LABEL.get,
                          selection_mode="multi")
    hide_flags = st.pills("Hide", ["heavy_dbt", "experimentation_heavy", "no_salary_listed"],
                          format_func=FLAG_LABEL.get, selection_mode="multi")
    st.markdown("### Resumes")
    for r in sorted(jobs["best_resume"].dropna().unique()):
        n = int((jobs["best_resume"] == r).sum())
        st.markdown(f"<div class='resume'><b>{html.escape(r)}</b> &nbsp;best fit for {n}</div>", unsafe_allow_html=True)

now = jobs["first_seen"].max()
cut = {"Today": now.normalize(), "Week": now - timedelta(days=7), "Month": now - timedelta(days=30)}.get(window)
in_window = jobs if cut is None else jobs[jobs["first_seen"] >= cut]
kept = in_window[in_window["filter_status"] == "kept"]

view = kept[kept["size_tier"].isin(tiers or list(TIER_LABEL))]
if only_priority:
    view = view[view["priority"] == "high"]
if min_fit > 1:  # unscored jobs (not yet sent to Claude) stay visible, ranked after scored ones
    view = view[(view["fit_score"] >= min_fit) | view["fit_score"].isna()]
for f in need_flags or []:
    view = view[view["flag_list"].map(lambda fl: f in fl)]
for f in hide_flags or []:
    view = view[~view["flag_list"].map(lambda fl: f in fl)]

# ------------------------------------------------------------------ masthead + funnel
last_run = runs["started_at"].max() if not runs.empty else now
local = last_run.tz_convert("America/Los_Angeles")
st.markdown(f"""
<div class="mast">
  <h1><span class="mark"></span>Job Scout{'<span class="demo-pill">Demo data</span>' if IS_DEMO else ''}</h1>
  <div class="meta">Last run {local.strftime('%b %-d, %-I:%M %p')} PT</div>
</div>""", unsafe_allow_html=True)

strong = kept[kept["fit_score"].fillna(0) >= 8]
waiting = strong[strong["status"].isin(["New", "Reviewing"])]
period = {"Today": "today", "Week": "this week", "Month": "this month", "All": "so far"}[window or "All"]
st.markdown(f"""
<div class="funnel"><b>{len(in_window):,}</b> postings {period}. <b>{len(kept):,}</b> worth a look.
<b class="hot">{len(waiting):,}</b> strong fits waiting on you.</div>
{f'<div class="funnel-note">{int(kept["fit_score"].isna().sum())} kept roles are waiting for Claude scoring; they show with an n/a badge. Run a full run to score them.</div>' if kept["fit_score"].isna().any() else ''}
<div class="funnel-note">Filters removed {len(in_window) - len(kept):,} roles for location, level, pay, or clearance.
Nothing here gets submitted until you open the posting and apply.</div>
""", unsafe_allow_html=True)

tab_short, tab_all, tab_apps, tab_out, tab_cost = st.tabs(
    ["Shortlist", "All matches", "Applications", "Filtered out", "Cost"])


# ------------------------------------------------------------------ shortlist
def money(lo, hi):
    if pd.notna(hi) and hi:
        return f"${lo / 1000:.0f}k–${hi / 1000:.0f}k" if pd.notna(lo) and lo else f"up to ${hi / 1000:.0f}k"
    return "Salary not listed"


def fit_badge(score):
    if pd.isna(score):
        return '<div class="fit none">n/a</div>'
    s = int(score)
    return f'<div class="fit {"top" if s >= 9 else "good" if s >= 7 else "ok"}" title="Fit score {s} of 10">{s}</div>'


with tab_short:
    todo = view[view["status"].isin(["New", "Reviewing"])].sort_values(
        ["fit_score", "keyword_score"], ascending=False, na_position="last")
    if todo.empty:
        st.markdown(f"""<div class="empty"><b>You're caught up.</b> No new roles match these filters.
        Lower the minimum fit score or widen the date range to see more.</div>""", unsafe_allow_html=True)
    for _, j in todo.head(40).iterrows():
        top = pd.notna(j["fit_score"]) and j["fit_score"] >= 9
        box = st.container(key=f"row_{'top' if top else 'std'}_{abs(hash(j['job_id']))}")
        left, right = box.columns([5, 1.35], gap="large", vertical_alignment="top")
        skills = json.loads(j["key_skills"]) if isinstance(j["key_skills"], str) and j["key_skills"] else []
        chips = "".join(f'<span class="chip">{html.escape(s)}</span>' for s in skills[:5])
        chips += "".join(f'<span class="chip flag{" ai" if f == "ai_priority" else ""}">{FLAG_LABEL.get(f, f)}</span>'
                         for f in j["flag_list"])
        gap = j["gaps"] if isinstance(j["gaps"], str) and j["gaps"].lower() != "none" else None
        with left:
            st.markdown(tight(f"""
            <div class="row">
              {fit_badge(j['fit_score'])}
              <div>
                <p class="role">{html.escape(j['title'])}</p>
                <div class="facts"><span class="co">{html.escape(j['company'])}</span>
                  <span>{html.escape(j['location'] or '')}</span><span>{money(j['salary_min'], j['salary_max'])}</span>
                  <span>{TIER_LABEL.get(j['size_tier'], '')}</span>
                  <span>Found {j['first_seen'].tz_convert('America/Los_Angeles').strftime('%b %-d')}</span></div>
                {f'<p class="why">{html.escape(j["fit_reason"])}</p>' if isinstance(j['fit_reason'], str) else ''}
                {f'<div class="gap">Watch for: {html.escape(gap)}</div>' if gap else ''}
                <div class="chips">{chips}</div>
              </div>
            </div>"""), unsafe_allow_html=True)
        with right:
            if isinstance(j["best_resume"], str):
                st.markdown(f"<div class='resume'>Use resume<br><b>{html.escape(j['best_resume'])}</b></div>",
                            unsafe_allow_html=True)
            new = st.selectbox("Status", STATUSES, index=STATUSES.index(j["status"]), key=f"st_{j['job_id']}",
                               label_visibility="collapsed")
            if new != j["status"]:
                set_status(j["job_id"], new)
                st.rerun()
            st.link_button("Open posting", j["url"] or "#", width="stretch")

# ------------------------------------------------------------------ all matches
with tab_all:
    st.markdown(f"<p class='lede'><b>{len(view):,}</b> roles match your filters. Change a status in the table and it saves right away.</p>",
                unsafe_allow_html=True)
    table = view.sort_values(["fit_score", "keyword_score"], ascending=False, na_position="last")[
        ["job_id", "fit_score", "title", "company", "location", "salary_max", "best_resume", "status", "url", "first_seen"]
    ].assign(first_seen=lambda d: d["first_seen"].dt.tz_convert("America/Los_Angeles").dt.date)
    edited = st.data_editor(
        table, hide_index=True, width="stretch", height=560, key="all_editor",
        disabled=[c for c in table.columns if c != "status"],
        column_order=["fit_score", "title", "company", "location", "salary_max", "best_resume", "status", "url", "first_seen"],
        column_config={
            "fit_score": st.column_config.NumberColumn("Fit", format="%d", width="small"),
            "title": st.column_config.TextColumn("Role", width="large"),
            "company": "Company", "location": "Location",
            "salary_max": st.column_config.NumberColumn("Top of range", format="$%d"),
            "best_resume": "Resume",
            "status": st.column_config.SelectboxColumn("Status", options=STATUSES, required=True),
            "url": st.column_config.LinkColumn("Posting", display_text="Open"),
            "first_seen": st.column_config.DateColumn("Found"),
        })
    changed = edited[edited["status"] != table["status"]]
    for _, r in changed.iterrows():
        set_status(r["job_id"], r["status"])
    if not changed.empty:
        st.toast(f"Saved {len(changed)} status {'change' if len(changed) == 1 else 'changes'}")

# ------------------------------------------------------------------ chart helpers
def base_chart(c):
    return c.configure(font="Figtree, system-ui, sans-serif", background="transparent").configure_view(stroke=None).configure_axis(
        labelColor=MUTED, titleColor=MUTED, labelFontSize=12, titleFontSize=12, titleFontWeight=500,
        gridColor=RULE, gridOpacity=0.6, domainColor=RULE, tickColor=RULE).configure_title(
        font="Bricolage Grotesque, Figtree, system-ui, sans-serif", fontSize=16, fontWeight=600, color=INK, anchor="start", offset=12)


# ------------------------------------------------------------------ applications
with tab_apps:
    tracked = jobs[jobs["status"] != "New"]
    counts = tracked["status"].value_counts()
    applied = int(counts.get("Applied", 0) + counts.get("Interviewing", 0))
    rate = counts.get("Interviewing", 0) / applied if applied else 0
    st.markdown(f"""<p class='lede'>You've applied to <b>{applied}</b> roles from Job Scout and are interviewing for
    <b>{int(counts.get('Interviewing', 0))}</b>, a {rate:.0%} response rate. You skipped <b>{int(counts.get('Skipped', 0))}</b>
    after review.</p>""", unsafe_allow_html=True)
    legend = "".join(f"<span><span class='status-dot' style='background:{STATUS_COLOR[s]}'></span>{s} {int(counts.get(s, 0))}</span>"
                      for s in ["Reviewing", "Applied", "Interviewing", "Skipped"])
    st.markdown(f"<div class='legend'>{legend}</div>", unsafe_allow_html=True)

    weekly = (jobs[jobs["status"].isin(["Applied", "Interviewing"])]
              .assign(week=lambda d: d["first_seen"].dt.tz_convert(None).dt.to_period("W").dt.start_time)
              .groupby("week").size().reset_index(name="applications")
              .assign(label=lambda d: d["week"].dt.strftime("%b %-d")))
    if not weekly.empty:
        bars = alt.Chart(weekly, title="Applications by week the role was found").mark_bar(
            color=BAR, cornerRadiusTopLeft=4, cornerRadiusTopRight=4, width=alt.RelativeBandSize(0.3)).encode(
            x=alt.X("label:O", title="Week of", sort=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("applications:Q", title="Applications", axis=alt.Axis(tickMinStep=1)),
            tooltip=[alt.Tooltip("label:O", title="Week of"), alt.Tooltip("applications:Q", title="Applications")])
        st.altair_chart(base_chart(bars.properties(height=240)), width="stretch")

    pipeline_tbl = tracked[tracked["status"].isin(["Reviewing", "Applied", "Interviewing"])].sort_values("first_seen", ascending=False)
    st.dataframe(pipeline_tbl[["status", "title", "company", "fit_score", "best_resume", "url"]], hide_index=True,
                 width="stretch", column_config={
                     "status": "Status", "title": "Role", "company": "Company",
                     "fit_score": st.column_config.NumberColumn("Fit", format="%d"), "best_resume": "Resume",
                     "url": st.column_config.LinkColumn("Posting", display_text="Open")})

# ------------------------------------------------------------------ filtered out
with tab_out:
    dropped = in_window[in_window["filter_status"] == "dropped"].copy()
    share = len(dropped) / len(in_window) if len(in_window) else 0
    st.markdown(f"""<p class='lede'>The rules removed <b>{len(dropped):,}</b> of {len(in_window):,} postings ({share:.0%})
    before any AI scoring, at no cost. Tune them in <code>config/settings.yaml</code>.</p>""", unsafe_allow_html=True)
    if not dropped.empty:
        dropped["reason"] = dropped["filter_reason"].str.replace(r"\s*\(.*\)$", "", regex=True).map(lambda r: r[:1].upper() + r[1:])
        reasons = dropped["reason"].value_counts().reset_index()
        reasons.columns = ["reason", "jobs"]
        chart = alt.Chart(reasons, title="Why roles were filtered out").mark_bar(
            color=BAR, cornerRadiusTopRight=4, cornerRadiusBottomRight=4, size=18).encode(
            y=alt.Y("reason:N", sort="-x", title=None, axis=alt.Axis(labelLimit=260)),
            x=alt.X("jobs:Q", title=None, axis=None),
            tooltip=[alt.Tooltip("reason:N", title="Reason"), alt.Tooltip("jobs:Q", title="Postings")])
        labels = chart.mark_text(align="left", dx=6, color=MUTED, fontSize=12).encode(text="jobs:Q")
        st.altair_chart(base_chart((chart + labels).properties(height=34 * len(reasons) + 40)), width="stretch")
        st.dataframe(dropped.sort_values("first_seen", ascending=False)[["filter_reason", "title", "company", "location"]],
                     hide_index=True, width="stretch",
                     column_config={"filter_reason": "Reason", "title": "Role", "company": "Company", "location": "Location"})

# ------------------------------------------------------------------ cost
with tab_cost:
    if runs.empty:
        st.markdown("<div class='empty'><b>No runs logged yet.</b> Costs appear here after the first daily run.</div>",
                    unsafe_allow_html=True)
    else:
        llm, apify = runs["llm_cost_usd"].fillna(0).sum(), runs["apify_cost_usd"].fillna(0).sum()
        total = llm + apify
        n_strong = int((jobs["fit_score"].fillna(0) >= 8).sum())
        st.markdown(f"""<p class='lede'><b>${total:,.2f}</b> across {len(runs)} daily runs:
        ${apify:,.2f} for scraping and ${llm:,.2f} for Claude scoring.
        That's {f"${total / n_strong:,.3f}" if n_strong else "n/a"} per strong fit found.</p>""", unsafe_allow_html=True)
        daily = runs.assign(day=runs["started_at"].dt.tz_convert("America/Los_Angeles").dt.date,
                            total=runs["llm_cost_usd"].fillna(0) + runs["apify_cost_usd"].fillna(0),
                            llm=runs["llm_cost_usd"].fillna(0), apify=runs["apify_cost_usd"].fillna(0))
        line = alt.Chart(daily, title="Cost per run, scraping plus Claude").mark_line(
            color=BAR, strokeWidth=2, point=alt.OverlayMarkDef(size=40, filled=True, color=BAR, stroke=PANEL, strokeWidth=2)).encode(
            x=alt.X("day:T", title=None, axis=alt.Axis(format="%b %-d")),
            y=alt.Y("total:Q", title="USD", axis=alt.Axis(format="$.2f")),
            tooltip=[alt.Tooltip("day:T", title="Run", format="%b %-d"),
                     alt.Tooltip("total:Q", title="Total", format="$.3f"),
                     alt.Tooltip("apify:Q", title="Scraping", format="$.3f"),
                     alt.Tooltip("llm:Q", title="Claude", format="$.4f"),
                     alt.Tooltip("llm_scored:Q", title="Jobs scored by Claude")])
        st.altair_chart(base_chart(line.properties(height=240)), width="stretch")
        tok = runs[["input_tokens", "output_tokens", "cache_read_tokens"]].fillna(0).sum()
        st.markdown(f"""<div style='color:{DIM};font-size:.88rem;max-width:66ch;line-height:1.55'>Claude usage to date:
        {int(tok['input_tokens']):,} input, {int(tok['cache_read_tokens']):,} cached, and {int(tok['output_tokens']):,} output tokens.
        Cached tokens bill at a tenth of the input price, and batch requests at half price.</div>""",
                    unsafe_allow_html=True)
