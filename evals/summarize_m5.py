"""Calculate Milestone 5 evaluation metrics from YOUR grades in evals/results/m5.csv (Part D).

    python evals/summarize_m5.py                                   # evals/results/m5.csv
    python evals/summarize_m5.py evals/results/m6_golden.csv       # any graded results file

This script only does arithmetic; it never grades. It stops if any grade is missing or isn't one of
the six allowed labels, so a typo can't silently change the numbers.

Counting rules (also stated in docs/eval_m5.md):
  * should_decline questions take declined_correctly or should_have_declined (answered when it
    shouldn't have); answerable questions take correct, partial, wrong, or declined_wrongly.
  * Accuracy is over the answerable questions (every category except should_decline):
    correct = 1, partial = 1/2, anything else = 0.
  * Should-decline handling is over the should_decline questions: declined_correctly = 1, else 0.
"""

import csv
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "evals" / "results" / "m5.csv"
ALLOWED = ["correct", "partial", "wrong", "declined_correctly", "should_have_declined", "declined_wrongly"]
POINTS = {"correct": 1.0, "partial": 0.5}

# Monthly cost estimate inputs: 20 questions per session, one session a week (docs/usage_log.md).
QUESTIONS_PER_SESSION = 20
SESSIONS_PER_MONTH = 52 / 12  # one a week, averaged over a year
# Same tokens priced on another paid model, for comparison (USD per million tokens, checked 2026-12-07).
COMPARISON_MODEL = ("Claude Sonnet 5.5", 2.00, 10.00)


def main():
    results = Path(sys.argv[1]) if len(sys.argv) > 1 else RESULTS
    rows = list(csv.DictReader(open(results, encoding="utf-8-sig")))
    problems = [
        f"{r['id']}: grade {r['grade']!r} is not one of {ALLOWED}" for r in rows if r["grade"].strip() not in ALLOWED
    ] + [f"{r['id']}: missing grade_reason" for r in rows if not r["grade_reason"].strip()]
    # A should_decline question is graded on whether it declined; an answerable one on its answer.
    for r in rows:
        grade = r["grade"].strip()
        if r["category"] == "should_decline" and grade in ("correct", "partial", "wrong", "declined_wrongly"):
            problems.append(f"{r['id']}: should_decline question needs declined_correctly or should_have_declined")
        if r["category"] != "should_decline" and grade in ("declined_correctly", "should_have_declined"):
            problems.append(f"{r['id']}: answerable question needs correct, partial, wrong, or declined_wrongly")
    if problems:
        print(f"Fix these in {results.name} first:\n  " + "\n  ".join(problems))
        return 1

    answerable = [r for r in rows if r["category"] != "should_decline"]
    declines = [r for r in rows if r["category"] == "should_decline"]
    score = sum(POINTS.get(r["grade"].strip(), 0.0) for r in answerable)
    counts = {grade: sum(r["grade"].strip() == grade for r in rows) for grade in ALLOWED}
    declined_right = sum(r["grade"].strip() == "declined_correctly" for r in declines)

    costs = [float(r["cost_usd"]) for r in rows]
    seconds = [float(r["seconds"]) for r in rows]
    tokens_in = [int(r["input_tokens"]) for r in rows]
    tokens_out = [int(r["output_tokens"]) for r in rows]
    priciest = max(rows, key=lambda r: float(r["cost_usd"]))
    slowest = max(rows, key=lambda r: float(r["seconds"]))

    print(f"Model: {rows[0]['model']}   Questions: {len(rows)}\n")
    print("Grades: " + ", ".join(f"{grade} {count}" for grade, count in counts.items() if count))
    print(f"Accuracy (answerable, partial = 1/2): {score:g} / {len(answerable)} = {100 * score / len(answerable):.1f}%")
    print(
        f"Should-decline handled correctly: {declined_right} / {len(declines)} = "
        f"{100 * declined_right / len(declines):.0f}%"
    )
    fully_right = ("correct", "declined_correctly")
    not_right = [f"{r['id']} ({r['grade']})" for r in rows if r["grade"].strip() not in fully_right]
    print(f"Not fully right: {', '.join(not_right) or 'none'}\n")

    average_cost = sum(costs) / len(costs)
    print(f"Cost per question: average ${average_cost:.4f}, maximum ${max(costs):.4f} ({priciest['id']})")
    print(f"Total cost of this run: ${sum(costs):.4f}")
    print(
        f"Response time: average {sum(seconds) / len(seconds):.1f} s, median {statistics.median(seconds):.1f} s, "
        f"maximum {max(seconds):.1f} s ({slowest['id']})"
    )
    print(
        f"Tokens per question: average {sum(tokens_in) / len(rows):,.0f} in / {sum(tokens_out) / len(rows):,.0f} out\n"
    )

    per_month = QUESTIONS_PER_SESSION * SESSIONS_PER_MONTH
    name, price_in, price_out = COMPARISON_MODEL
    comparison = (sum(tokens_in) * price_in + sum(tokens_out) * price_out) / 1_000_000 / len(rows)
    print(f"Monthly estimate: {QUESTIONS_PER_SESSION} questions x {SESSIONS_PER_MONTH:.2f} sessions = {per_month:.0f}")
    print(f"  on {rows[0]['model']}: ${average_cost:.4f} x {per_month:.0f} = ${average_cost * per_month:.2f} per month")
    print(
        f"  same tokens on {name} (${price_in:.2f}/${price_out:.2f} per MTok): ${comparison:.4f} per question, "
        f"${comparison * per_month:.2f} per month"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
