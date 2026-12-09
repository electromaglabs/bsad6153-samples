"""Print one saved agent run and write its full trace to a JSON file (Milestone 6, Part D).

    python scripts/show_run.py 4              # prints run 4, writes evals/results/agent_run_4.json
    python scripts/show_run.py 4 --no-file    # prints only

Reads agent_runs as app_reader (APP_DATABASE_URL) in a READ ONLY transaction, so it can't change
anything. The JSON file holds exactly what is in agent_runs.steps: tool rows included. The tools
never return contact data, so the file is safe to commit.
"""

import json
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))  # so "import agent" finds app/agent.py

import agent  # noqa: E402  (must come after the sys.path change above)

load_dotenv(ROOT / ".env")

if len(sys.argv) < 2 or not sys.argv[1].isdigit():
    print(__doc__)
    sys.exit(1)
run_id = int(sys.argv[1])

with psycopg.connect(os.environ["APP_DATABASE_URL"], prepare_threshold=None, row_factory=dict_row) as conn:
    conn.read_only = True
    run = conn.execute(
        "select run_id, started_at, finished_at, status, goal, steps, tokens_in, tokens_out, cost_usd "
        "from agent_runs where run_id = %s",
        (run_id,),
    ).fetchone()
if run is None:
    print(f"No run {run_id}.")
    sys.exit(1)

seconds = (run["finished_at"] - run["started_at"]).total_seconds() if run["finished_at"] else 0
result = agent.AgentResult(
    run_id=run["run_id"],
    status=run["status"],
    message=agent.STATUS_MESSAGES.get(run["status"], run["status"]),
    steps=run["steps"],
    model_calls=sum(1 for step in run["steps"] if step.get("type") == "model"),
    tokens_in=run["tokens_in"],
    tokens_out=run["tokens_out"],
    cost_usd=float(run["cost_usd"]),
    seconds=round(seconds, 1),
)
print(f"goal: {run['goal']}\nstarted: {run['started_at']:%Y-%m-%d %H:%M:%S %Z}\n")
agent.print_trace(result)

if "--no-file" not in sys.argv:
    out = ROOT / "evals" / "results" / f"agent_run_{run_id}.json"
    out.write_text(json.dumps({key: run[key] for key in run}, indent=2, default=str) + "\n")
    print(f"\nWrote {out.relative_to(ROOT)}")
