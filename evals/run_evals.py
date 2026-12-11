"""Ask the chatbot every golden question and record what happened (Milestone 5, Part D).

    python evals/run_evals.py                 # all questions -> evals/results/m5.csv + m5_review.md
    python evals/run_evals.py --only Q05,Q12  # a few questions -> a separate rerun file
    python evals/run_evals.py --overwrite     # replace an existing m5.csv (your grades would be lost)
    python evals/run_evals.py --label m6      # a later milestone -> evals/results/m6_golden.csv (m5.csv untouched)

For each question in evals/golden_questions.csv it:
  1. calls chatbot.ask(), the SAME function the website uses, with no session memory, so each
     answer stands alone;
  2. records the answer, status, tool calls, tokens, cost, response time, and model;
  3. runs the question's reference_sql as app_reader (READ ONLY transaction, Oklahoma time zone, the
     same "today" the tools use) and records the correct result next to the answer.

The grade and grade_reason columns are left empty: grading is done by hand, not by AI.
It pauses between questions and retries rate-limit and busy errors with growing waits.
"""

import argparse
import csv
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))  # so "import chatbot" finds app/chatbot.py

import chatbot  # noqa: E402  (must come after the sys.path change above)

load_dotenv(ROOT / ".env")

QUESTIONS_FILE = ROOT / "evals" / "golden_questions.csv"
RESULTS_DIR = ROOT / "evals" / "results"
RETRY_STATUSES = {"rate_limited", "busy", "connection"}
RETRY_WAITS = [10, 30, 60]  # seconds to wait before each retry
REFERENCE_ROWS_SHOWN = 15
COLUMNS = [
    "id", "category", "question", "status", "answer", "tools_used", "tool_calls", "steps",
    "input_tokens", "output_tokens", "cost_usd", "seconds", "model",
    "reference_row_count", "reference_result", "correct_behavior", "grade", "grade_reason", "run_at",
]  # fmt: skip


def ask_with_retries(question):
    """chatbot.ask(), retried when the API is rate-limiting or busy. Returns (result, attempts)."""
    result = chatbot.ask(question)
    attempts = 1
    for retry, wait in enumerate(RETRY_WAITS, start=1):
        if result.status not in RETRY_STATUSES:
            break
        print(f"      {result.status}; waiting {wait} s before retry {retry} of {len(RETRY_WAITS)}")
        time.sleep(wait)
        result = chatbot.ask(question)
        attempts += 1
    return result, attempts


def run_reference(conn, sql):
    """Run one reference query; returns (rows, error_text)."""
    if not sql.strip():
        return None, ""  # should_decline questions have no reference query
    try:
        return conn.execute(sql).fetchall(), ""
    except psycopg.Error as error:
        conn.rollback()
        return None, f"reference query failed: {error.__class__.__name__}"


def tool_calls_json(result):
    return json.dumps(
        [
            {
                "name": call.name,
                "arguments": call.arguments,
                "rows": call.row_count,
                "total_matching": call.total_matching,
                "error": call.error,
            }
            for call in result.tool_calls
        ]
    )


def markdown_table(rows):
    if not rows:
        return "_(no rows)_"
    columns = list(rows[0])
    cell = lambda value: str(value).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    lines += ["| " + " | ".join(cell(row[c]) for c in columns) + " |" for row in rows[:REFERENCE_ROWS_SHOWN]]
    return "\n".join(lines)


def review_section(question, result, ref_rows, ref_error):
    tools = ", ".join(f"`{c.name}({chatbot._format_arguments(c.arguments)})`" for c in result.tool_calls)
    if ref_rows is None:
        reference = ref_error or "_No reference query: this question should be declined._"
    else:
        shown = min(len(ref_rows), REFERENCE_ROWS_SHOWN)
        reference = f"{len(ref_rows)} rows (first {shown} shown)\n\n{markdown_table(ref_rows)}"
    return (
        f"## {question['id']} ({question['category']})\n\n"
        f"**Question:** {question['question']}\n\n"
        f"**Status:** {result.status} · **Tools:** {tools or 'none'} · "
        f"**Cost:** ${result.cost_usd:.4f} · **Time:** {result.seconds:.1f} s\n\n"
        f"**Chatbot answer:**\n\n{result.answer}\n\n"
        f"**Reference result:** {reference}\n\n"
        f"**Correct behavior:** {question['correct_behavior']}\n\n"
        "**Your grade:** ______ **Reason:** ______\n\n---\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="Comma-separated question IDs, e.g. Q05,Q12")
    parser.add_argument("--pause", type=float, default=2.0, help="Seconds between questions (default 2)")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing results file")
    parser.add_argument("--label", default="m5", help="Milestone label for the file names (default m5)")
    args = parser.parse_args()

    questions = list(csv.DictReader(open(QUESTIONS_FILE, encoding="utf-8")))
    if args.only:
        wanted = {q.strip().upper() for q in args.only.split(",")}
        questions = [q for q in questions if q["id"].upper() in wanted]
        if not questions:
            sys.exit(f"No questions match --only {args.only}")
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        output = RESULTS_DIR / f"{args.label}_rerun_{stamp}.csv"
    else:
        # m5.csv keeps its Milestone 5 name; later runs get _golden so they don't clash with m6.csv,
        # which holds the agent task results (evals/run_agent_evals.py).
        output = RESULTS_DIR / ("m5.csv" if args.label == "m5" else f"{args.label}_golden.csv")
        if output.exists() and not args.overwrite:
            sys.exit(f"{output.name} already exists and may hold your grades. Use --overwrite to replace it.")
    review = output.with_name(output.stem + "_review.md")

    print(f"Model {chatbot.MODEL}; {len(questions)} questions; writing {output.relative_to(ROOT)}\n")
    rows, sections = [], []
    with psycopg.connect(os.environ["APP_DATABASE_URL"], prepare_threshold=None, row_factory=dict_row) as conn:
        conn.read_only = True
        conn.execute("set time zone 'America/Chicago'")
        for number, question in enumerate(questions, start=1):
            if number > 1:
                time.sleep(args.pause)
            result, attempts = ask_with_retries(question["question"])
            ref_rows, ref_error = run_reference(conn, question["reference_sql"])
            retried = f" after {attempts} attempts" if attempts > 1 else ""
            print(
                f"{question['id']}: {result.status}{retried}, tools={[c.name for c in result.tool_calls]}, "
                f"tokens {result.input_tokens}/{result.output_tokens}, ${result.cost_usd:.4f}, "
                f"{result.seconds:.1f} s, reference rows={'-' if ref_rows is None else len(ref_rows)}"
                + (f" ({ref_error})" if ref_error else "")
            )
            rows.append(
                {
                    "id": question["id"],
                    "category": question["category"],
                    "question": question["question"],
                    "status": result.status,
                    "answer": result.answer,
                    "tools_used": "; ".join(call.name for call in result.tool_calls),
                    "tool_calls": tool_calls_json(result),
                    "steps": result.steps,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                    "cost_usd": f"{result.cost_usd:.6f}",
                    "seconds": result.seconds,
                    "model": result.model,
                    "reference_row_count": "" if ref_rows is None else len(ref_rows),
                    "reference_result": ref_error
                    or ("" if ref_rows is None else json.dumps(ref_rows[:REFERENCE_ROWS_SHOWN], default=str)),
                    "correct_behavior": question["correct_behavior"],
                    "grade": "",
                    "grade_reason": "",
                    "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
                }
            )
            sections.append(review_section(question, result, ref_rows, ref_error))

    RESULTS_DIR.mkdir(exist_ok=True)
    # utf-8-sig adds a marker so Excel opens the file as UTF-8 (the warning sign and arrows stay readable).
    with open(output, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    header = (
        f"# {args.label.upper()} evaluation review ({output.name})\n\n"
        f"Model {chatbot.MODEL}, run {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. Read each answer against the "
        "reference result and the correct behavior, then type your grade and reason into the CSV.\n\n"
        "Grades: correct, partial, wrong, declined_correctly, should_have_declined, declined_wrongly.\n\n---\n"
    )
    review.write_text(header + "\n".join(sections), encoding="utf-8")

    total = sum(float(r["cost_usd"]) for r in rows)
    print(f"\nTotal cost ${total:.4f}; average ${total / len(rows):.4f} per question.")
    print(f"Wrote {output.relative_to(ROOT)} and {review.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
