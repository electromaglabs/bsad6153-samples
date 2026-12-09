"""Check the chatbot's tools against the golden questions' reference SQL, with NO API calls ($0).

    python scripts/check_tools.py

Part 1 runs each tool directly and compares its result with the matching reference_sql in
evals/golden_questions.csv. Reference queries run as app_reader in a READ ONLY transaction, with
the session time zone set to America/Chicago so their current_date means "today in Oklahoma",
the same "today" the tools use.

Part 2 sends invalid inputs and confirms each tool rejects them before any SQL runs.

Exit code 0 when every PASS check passes, 1 otherwise. INFO lines are differences that are
expected by design; read them, but they don't fail the check.
"""

import csv
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))  # so "import chatbot" finds app/chatbot.py

import chatbot  # noqa: E402  (must come after the sys.path change above)

load_dotenv(ROOT / ".env")
failures = 0


def reference_rows(question_id):
    questions = {q["id"]: q for q in csv.DictReader(open(ROOT / "evals" / "golden_questions.csv"))}
    with psycopg.connect(os.environ["APP_DATABASE_URL"], prepare_threshold=None, row_factory=dict_row) as conn:
        conn.read_only = True
        conn.execute("set time zone 'America/Chicago'")
        return conn.execute(questions[question_id]["reference_sql"]).fetchall()


def check(label, tool_value, reference_value, info=False):
    global failures
    same = tool_value == reference_value
    if same:
        status = "PASS"
    elif info:
        status = "INFO"
    else:
        status = "FAIL"
        failures += 1
    print(f"{status}  {label}: tool={tool_value} reference={reference_value}")


def main():
    global failures
    print("Part 1: tools vs reference SQL\n")

    ref = reference_rows("Q01")
    tool = chatbot.find_open_bids()
    check("Q01 open bids (count)", tool["total_matching"], len({r["application_number"] for r in ref}))

    ref = reference_rows("Q17")
    tool = chatbot.find_open_bids(days_ahead=14)
    check("Q17 bids closing in 14 days (count)", tool["total_matching"], len(ref))

    ref = reference_rows("Q07")
    tool = chatbot.find_open_bids(no_preference_only=True)
    check("Q07 open 'No Preference' (apps)", tool["total_matching"], len({r["application_number"] for r in ref}))

    # Milestone 6: find_open_bids(near_alva=True) vs the same filter written as plain SQL.
    with psycopg.connect(os.environ["APP_DATABASE_URL"], prepare_threshold=None) as conn:
        conn.read_only = True
        conn.execute("set time zone 'America/Chicago'")
        expected = conn.execute(
            """
            select count(*) from applications a join applicants ap on ap.applicant_id = a.applicant_id
            where a.status = 'Certified' and a.allowable_contract_date >= current_date
              and upper(ap.city) || ', ' || ap.state = any(%s)
            """,
            (chatbot.NEAR_ALVA_TOWNS,),
        ).fetchone()[0]
    tool = chatbot.find_open_bids(near_alva=True)
    check("M6 open bids near Alva (count)", tool["total_matching"], expected)
    tool = chatbot.find_open_bids(near_alva=True, state="KS")
    print(f"INFO  open bids near Alva in Kansas: {tool['total_matching']} (the agent's 'Kansas only' case)")

    ref = reference_rows("Q02")
    tool = chatbot.get_equipment_demand("Category 2", 15)
    columns = ("function", "applications_fy2026", "applications_fy2027", "applications_total")
    check(
        "Q02 Category 2 demand (top 15 rows, sorted; a tie at row 15 can differ)",
        sorted(tuple(r[c] for c in columns) for r in tool["rows"]),
        sorted(tuple(r[c] for c in columns) for r in ref),
    )

    ref = reference_rows("Q03")
    tool = chatbot.count_applications("consultant")
    check(
        "Q03 consultants (top 10 counts)",
        [r["applications"] for r in tool["rows"][:10]],
        [r["applications"] for r in ref[:10]],
    )

    ref = reference_rows("Q04")
    tool = chatbot.count_applications("certified_month", funding_year=2026)
    check(
        "Q04 certified per month, FY2026",
        [(r["month_certified"], r["applications"]) for r in tool["rows"]],
        [(r["month_certified"], r["applications"]) for r in ref],
    )

    ref = reference_rows("Q06")
    tool = chatbot.count_applications("repeat_filers")
    check("Q06 repeat filers (count)", tool["total_matching"], len(ref))

    ref = reference_rows("Q14")
    tool = chatbot.count_applications("state_and_year")
    check(
        "Q14 OK vs KS per year",
        [(r["state"], r["funding_year"], r["applications"], r["applicants"]) for r in tool["rows"]],
        [(r["state"], r["funding_year"], r["applications"], r["applicants"]) for r in ref],
    )

    ref = reference_rows("Q15")
    tool = chatbot.count_applications("total", first_seen_within_days=7)
    check("Q15 new in last 7 days", tool["rows"][0]["applications"], ref[0]["new_applications"])

    ref = reference_rows("Q05")
    tool = chatbot.search_filings(near_alva=True, months=12)
    check(
        "Q05 near Alva, 12 months (applications; tool excludes canceled forms by design)",
        tool["total_matching"],
        len({r["application_number"] for r in ref}),
        info=True,
    )

    ref = reference_rows("Q08")
    tool = chatbot.search_filings(without_consultant=True, months=24)
    check(
        "Q08 no consultant (applications; tool looks back 24 months)",
        tool["total_matching"],
        sum(r["applications_without_consultant"] for r in ref),
        info=True,
    )

    print("\nPart 2: invalid inputs must be rejected\n")
    bad_calls = [
        ("find_open_bids", {"days_ahead": 999}),
        ("find_open_bids", {"days_ahead": True}),
        ("find_open_bids", {"state": "TX"}),
        ("find_open_bids", {"no_preference_only": "yes"}),
        ("find_open_bids", {"near_alva": "yes"}),
        ("search_filings", {"months": 0}),
        ("search_filings", {"state": "ok"}),
        ("get_equipment_demand", {"service_category": "Category 3"}),
        ("get_equipment_demand", {"top_n": 100}),
        ("count_applications", {"group_by": "zip"}),
        ("count_applications", {"group_by": "repeat_filers", "funding_year": 2026}),
        ("count_applications", {"group_by": "total", "funding_year": 2019}),
        ("count_applications", {"group_by": "total", "sql": "drop table applicants"}),
        ("run_raw_sql", {"query": "select 1"}),
    ]
    for name, arguments in bad_calls:
        text, call = chatbot.run_tool(name, arguments)
        rejected = call.error is not None and call.error.startswith("Invalid input")
        if not rejected:
            failures += 1
        print(f"{'PASS' if rejected else 'FAIL'}  {name}({arguments}) -> {call.error or 'NOT REJECTED'}")

    print(f"\n{'All checks passed.' if failures == 0 else f'{failures} check(s) failed.'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
