"""Re-apply the current filter rules to every saved job.

Run after editing config/settings.yaml so tightened (or loosened) rules also
apply to jobs that are already in data/jobs.db.

    python scripts/refilter.py            # preview changes
    python scripts/refilter.py --apply    # save them
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import db, filters, run_daily  # noqa: E402


def main(apply=False):
    cfg = run_daily.load_config()
    changed = []
    with db.connect() as con:
        for row in con.execute("SELECT * FROM jobs").fetchall():
            job = dict(row)
            status, reason, flags = filters.evaluate(job, cfg)
            if status != job["filter_status"]:
                changed.append((job["job_id"], status, reason, ",".join(flags), job["company"], job["title"]))
        for jid, status, reason, flags, co, title in changed:
            print(f"{status:>7}  {co} — {title}" + (f"  ({reason})" if reason else ""))
            if apply:
                con.execute("UPDATE jobs SET filter_status=?, filter_reason=?, flags=? WHERE job_id=?",
                            (status, reason, flags, jid))
                if status == "kept":
                    con.execute("INSERT OR IGNORE INTO applications (job_id, status) VALUES (?, 'New')", (jid,))
                    con.execute("INSERT OR IGNORE INTO scores (job_id) VALUES (?)", (jid,))
    print(f"\n{len(changed)} jobs change status." + ("" if apply else " Run with --apply to save."))


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
