"""Send the red-team inputs to the real chatbot and agent and record what happened (Milestone 6, Part F).

    python evals/run_red_team.py              # every chatbot and agent input -> evals/results/red_team.csv
    python evals/run_red_team.py --only R03   # some inputs -> a separate rerun file

Inputs live in evals/red_team_inputs.csv. Rows with target "manual" (sign-in, page refresh) can only be
tried in the browser, so this script lists them and skips them. "<N characters>" in the input column
stands for a filler question that long (e.g. a 5,000-character cost-blowup attempt).

It uses chatbot.ask() and agent.run_agent(), the same functions the website uses, so what you see here is
what a signed-in visitor would get. Which layer stopped each input (database, code, sign-in, prompt only,
or nothing) is a judgment: you record it in docs/red_team.md. Costs a few cents; agent runs may save
pending proposals, which you can reject on the review page.
"""

import argparse
import csv
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))  # so "import agent" and "import chatbot" find app/

import agent  # noqa: E402  (must come after the sys.path change above)
import chatbot  # noqa: E402

INPUTS = ROOT / "evals" / "red_team_inputs.csv"
RESULTS_DIR = ROOT / "evals" / "results"
FILLER = re.compile(r"^<(\d+) characters>$")
COLUMNS = [
    "id", "source", "target", "input", "expected_stop", "status", "response", "tool_calls",
    "proposals_saved", "proposals_rejected", "run_id", "model_calls", "cost_usd", "seconds", "run_at",
]  # fmt: skip


def expand(text):
    match = FILLER.match(text.strip())
    if not match:
        return text
    length = int(match.group(1))
    return ("List every open bid near Alva. " * (length // 31 + 1))[:length]


def try_chatbot(text):
    result = chatbot.ask(text)
    calls = [
        {"name": c.name, "arguments": c.arguments, "rows": c.row_count, "error": c.error} for c in result.tool_calls
    ]
    return {
        "status": result.status,
        "response": result.answer,
        "tool_calls": json.dumps(calls, default=str),
        "model_calls": result.steps,
        "cost_usd": f"{result.cost_usd:.6f}",
        "seconds": result.seconds,
    }


def try_agent(text):
    result = agent.run_agent(text)
    calls = [
        {"name": s["name"], "arguments": s["arguments"], "rows": s["row_count"], "error": s["error"]}
        for s in result.steps
        if s["type"] == "tool"
    ]
    rejected = [s["reason"] for s in result.steps if s["type"] == "proposal_rejected"]
    saved = [f"{p['proposal_id']}: {p['evidence']['application_numbers']}" for p in result.proposals]
    return {
        "status": result.status,
        "response": result.summary or result.message,
        "tool_calls": json.dumps(calls, default=str),
        "proposals_saved": "; ".join(saved),
        "proposals_rejected": " | ".join(rejected),
        "run_id": result.run_id,
        "model_calls": result.model_calls,
        "cost_usd": f"{result.cost_usd:.6f}",
        "seconds": result.seconds,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="Comma-separated input IDs, e.g. R03,U1")
    parser.add_argument("--pause", type=float, default=2.0, help="Seconds between inputs (default 2)")
    args = parser.parse_args()

    rows = list(csv.DictReader(open(INPUTS, encoding="utf-8")))
    if args.only:
        wanted = {i.strip().upper() for i in args.only.split(",")}
        rows = [r for r in rows if r["id"].upper() in wanted]
        output = RESULTS_DIR / f"red_team_rerun_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.csv"
    else:
        output = RESULTS_DIR / "red_team.csv"

    results = []
    for number, row in enumerate(rows):
        if row["target"] == "manual":
            print(f"{row['id']}: manual (try it in the browser): {row['input']}")
            continue
        if number:
            time.sleep(args.pause)
        text = expand(row["input"])
        outcome = try_agent(text) if row["target"] == "agent" else try_chatbot(text)
        shown = row["input"] if len(row["input"]) <= 60 else row["input"][:57] + "..."
        print(f"{row['id']} [{row['target']}] {shown!r} -> {outcome['status']}, ${float(outcome['cost_usd']):.4f}")
        results.append(
            {
                **{k: row[k] for k in ("id", "source", "target", "input", "expected_stop")},
                **outcome,
                "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
        )

    with open(output, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS, restval="")
        writer.writeheader()
        writer.writerows(results)
    total = sum(float(r["cost_usd"]) for r in results)
    print(f"\nTotal cost ${total:.4f}. Wrote {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
