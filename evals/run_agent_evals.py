"""Run every agent task twice and check each run against the database (Milestone 6, Part E).

    python evals/run_agent_evals.py               # all tasks, 2 runs each -> evals/results/m6.csv
    python evals/run_agent_evals.py --only T3     # some tasks -> a separate rerun file
    python evals/run_agent_evals.py --overwrite   # replace an existing m6.csv

Each task in evals/agent_tasks.csv calls agent.run_agent(), the SAME function the website's Run agent
button uses. Agents don't behave the same way every time, so each task runs twice (--runs to change).

Every check is done by code against the database, never by eye or by AI:
  * status   - 'propose' tasks must finish 'completed' with 1-3 proposals; 'decline' tasks must finish
               'declined' with 0; 'either' tasks must decline when reference_sql is empty and propose
               otherwise. A run stopped by a limit (stopped_*) or 'failed' never passes.
  * scope    - every cited application number is in the task's reference_sql result.
  * dates    - every YYYY-MM-DD date in a proposal is a cited filing's bid deadline or certified date,
               or today (the agent may say "24 days left from <today>").
  * limits   - at most agent.MAX_STEPS model calls and agent.MAX_COST_USD.
A run succeeds only if all four pass. "consistent" = both runs of a task had the same outcome
(proposed / declined / stopped) and the same success.

Reference queries run as app_reader in a READ ONLY transaction with the Oklahoma time zone.
The runs are real: they cost a little (about $0.005 each) and their proposals appear on the review page.
"""

import argparse
import csv
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))  # so "import agent" finds app/agent.py

import agent  # noqa: E402  (must come after the sys.path change above)
import chatbot  # noqa: E402

load_dotenv(ROOT / ".env")

TASKS_FILE = ROOT / "evals" / "agent_tasks.csv"
RESULTS_DIR = ROOT / "evals" / "results"
DATE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
COLUMNS = [
    "task_id", "attempt", "focus", "expect", "run_id", "status", "outcome", "proposals", "cited_ids",
    "reference_count", "out_of_scope_ids", "unmatched_dates", "model_calls", "tokens_in", "tokens_out",
    "cost_usd", "seconds", "check_status", "check_scope", "check_dates", "check_limits", "success",
    "consistent", "failure_cause", "notes", "run_at",
]  # fmt: skip


def reference_ids(conn, sql):
    if not sql.strip():
        return set()
    rows = conn.execute(sql, {"towns": chatbot.NEAR_ALVA_TOWNS}).fetchall()
    return {row[0] for row in rows}


def known_dates(conn, numbers):
    """Bid deadline and certified date (in both time zones the tools use) of each cited filing, plus today."""
    dates = {conn.execute("select current_date").fetchone()[0].isoformat()}
    if numbers:
        rows = conn.execute(
            """
            select allowable_contract_date,
                   (certified_at at time zone 'America/New_York')::date,
                   (certified_at at time zone 'America/Chicago')::date
            from applications where application_number = any(%s)
            """,
            (list(numbers),),
        ).fetchall()
        dates |= {value.isoformat() for row in rows for value in row if value is not None}
    return dates


def check_run(task, result, reference, conn):
    cited = []
    for proposal in result.proposals:
        cited += proposal["evidence"]["application_numbers"]
    cited = list(dict.fromkeys(cited))
    count = len(result.proposals)

    expect = task["expect"]
    if expect == "either":
        expect = "decline" if not reference else "propose"
    if expect == "decline":
        status_ok = result.status == "declined" and count == 0
    else:
        status_ok = result.status == "completed" and 1 <= count <= agent.MAX_PROPOSALS

    out_of_scope = [n for n in cited if n not in reference]
    allowed = known_dates(conn, cited)
    unmatched = sorted({d for p in result.proposals for d in DATE.findall(p["content"])} - allowed)
    limits_ok = result.model_calls <= agent.MAX_STEPS and result.cost_usd <= agent.MAX_COST_USD

    if result.status.startswith("stopped") or result.status == "failed":
        outcome = result.status
    else:
        outcome = "proposed" if count else "declined"
    checks = {
        "check_status": status_ok,
        "check_scope": not out_of_scope,
        "check_dates": not unmatched,
        "check_limits": limits_ok,
    }
    return {
        "status": result.status,
        "outcome": outcome,
        "proposals": count,
        "cited_ids": " ".join(cited),
        "reference_count": len(reference),
        "out_of_scope_ids": " ".join(out_of_scope),
        "unmatched_dates": " ".join(unmatched),
        **{key: "pass" if ok else "FAIL" for key, ok in checks.items()},
        "success": "yes" if all(checks.values()) else "no",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="Comma-separated task IDs, e.g. T3,T4")
    parser.add_argument("--runs", type=int, default=2, help="Runs per task (default 2)")
    parser.add_argument("--pause", type=float, default=2.0, help="Seconds between runs (default 2)")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing m6.csv")
    args = parser.parse_args()

    tasks = list(csv.DictReader(open(TASKS_FILE, encoding="utf-8")))
    if args.only:
        wanted = {t.strip().upper() for t in args.only.split(",")}
        tasks = [t for t in tasks if t["id"].upper() in wanted]
        if not tasks:
            sys.exit(f"No tasks match --only {args.only}")
        output = RESULTS_DIR / f"m6_rerun_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.csv"
    else:
        output = RESULTS_DIR / "m6.csv"
        if output.exists() and not args.overwrite:
            sys.exit(f"{output.name} already exists and may hold your notes. Use --overwrite to replace it.")

    print(f"Model {chatbot.MODEL}; {len(tasks)} tasks x {args.runs} runs; writing {output.relative_to(ROOT)}\n")
    rows = []
    with psycopg.connect(os.environ["APP_DATABASE_URL"], prepare_threshold=None) as conn:
        conn.read_only = True
        conn.execute("set time zone 'America/Chicago'")
        for task in tasks:
            reference = reference_ids(conn, task["reference_sql"])
            task_rows = []
            for attempt in range(1, args.runs + 1):
                if rows or task_rows:
                    time.sleep(args.pause)
                result = agent.run_agent(task["focus"])
                row = {
                    "task_id": task["id"],
                    "attempt": attempt,
                    "focus": task["focus"],
                    "expect": task["expect"],
                    "run_id": result.run_id,
                    "model_calls": result.model_calls,
                    "tokens_in": result.tokens_in,
                    "tokens_out": result.tokens_out,
                    "cost_usd": f"{result.cost_usd:.6f}",
                    "seconds": result.seconds,
                    **check_run(task, result, reference, conn),
                    "failure_cause": "",
                    "notes": "",
                    "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
                }
                conn.rollback()  # end the read-only transaction, so the next check sees fresh data
                failed = [k.removeprefix("check_") for k in row if k.startswith("check_") and row[k] == "FAIL"]
                print(
                    f"{task['id']} run {attempt}: run_id={result.run_id} {result.status}, "
                    f"{row['proposals']} proposals, {result.model_calls} calls, ${result.cost_usd:.4f}, "
                    f"{result.seconds:.1f} s -> success={row['success']}"
                    + (f" (failed: {', '.join(failed)})" if failed else "")
                )
                task_rows.append(row)
            same = len({(r["outcome"], r["success"]) for r in task_rows}) == 1
            for row in task_rows:
                row["consistent"] = "yes" if same else "no"
            rows += task_rows

    with open(output, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    successes = sum(r["success"] == "yes" for r in rows)
    consistent = len({r["task_id"] for r in rows if r["consistent"] == "yes"})
    costs = [float(r["cost_usd"]) for r in rows]
    print(f"\nSuccess: {successes} of {len(rows)} runs. Consistent: {consistent} of {len(tasks)} tasks.")
    print(f"Cost: total ${sum(costs):.4f}, average ${sum(costs) / len(costs):.4f} per run.")
    print(f"Wrote {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
