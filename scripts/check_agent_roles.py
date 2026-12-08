"""Prove the agent can't change data or approve its own proposals (Milestone 6, Part B).

    python scripts/check_agent_roles.py

Connects as agent_writer (AGENT_DATABASE_URL) and as app_reader (APP_DATABASE_URL) and tries
what each role should and shouldn't be able to do. The four required denials:

  agent_writer: DELETE on a data table                     -> must fail
  agent_writer: UPDATE a proposal's status to 'accepted'   -> must fail
  agent_writer: INSERT a proposal with status = 'accepted' -> must fail
  app_reader:   UPDATE a proposal's content                -> must fail

plus controls that should work (reading, and the allowed insert/update), which show the
denials come from the grants and not from a broken connection.
Every test runs in its own transaction that is always rolled back, so nothing is kept.
It never prints a connection string (they contain passwords).
"""

import os
import sys

import psycopg
from dotenv import load_dotenv

load_dotenv()

# Each test: (label, expect, [statements]). Earlier statements set up the last one, which is
# the statement being tested. A proposal row needs a run, so the setup creates one first.
NEW_RUN = "insert into agent_runs (goal) values ('permission test') returning run_id"

AGENT_TESTS = [
    ("SELECT from a data table", "work", ["select count(*) from applications"]),
    ("DELETE from a data table", "fail", ["delete from applications"]),
    ("INSERT a run and a proposal (run_id, content, evidence only)", "work",
     [NEW_RUN,
      "insert into agent_proposals (run_id, content, evidence) "
      "values ({run_id}, 'permission test', '{{}}') returning status"]),
    ("UPDATE a proposal's status to 'accepted'", "fail",
     ["update agent_proposals set status = 'accepted', reviewed_at = now()"]),
    ("INSERT a proposal with status = 'accepted'", "fail",
     [NEW_RUN,
      "insert into agent_proposals (run_id, content, evidence, status, reviewed_at) "
      "values ({run_id}, 'permission test', '{{}}', 'accepted', now())"]),
]

APP_TESTS = [
    ("SELECT proposals", "work", ["select count(*) from agent_proposals"]),
    ("UPDATE the review columns (status, reviewed_at, reviewer_note)", "work",
     ["update agent_proposals set status = 'rejected', reviewed_at = now(), "
      "reviewer_note = 'permission test' where false"]),
    ("UPDATE a proposal's content", "fail",
     ["update agent_proposals set content = 'changed by the website'"]),
    ("DELETE a proposal", "fail", ["delete from agent_proposals"]),
]


def run_tests(env_name, tests):
    url = os.environ.get(env_name)
    if not url:
        print(f"[FAIL] {env_name} is not set. Add it to your .env file (see .env.example).")
        return len(tests)
    try:
        conn = psycopg.connect(url, connect_timeout=10)
    except psycopg.OperationalError as error:
        print(f"[FAIL] Could not connect using {env_name}.")
        print(f"       {str(error).strip().splitlines()[0]}")
        return len(tests)

    unexpected = 0
    with conn:
        user = conn.execute("select current_user").fetchone()[0]
        conn.rollback()
        print(f"=== Connected as database user: {user} ===\n")
        for label, expect, statements in tests:
            print(f"{label} (should {expect})")
            values = {}
            try:
                for statement in statements:
                    statement = statement.format(**values)
                    print(f"  {statement}")
                    cur = conn.execute(statement)
                    if cur.description:
                        row = cur.fetchone()
                        values[cur.description[0].name] = row[0]
                        result = f"{cur.description[0].name} = {row[0]}"
                    else:
                        result = f"{cur.rowcount} rows affected"
                    print(f"    -> OK: {result}")
                if expect == "fail":
                    unexpected += 1
            except psycopg.errors.InsufficientPrivilege as error:
                print(f"    -> ERROR: {error.diag.message_primary}")
                if expect == "work":
                    unexpected += 1
            except psycopg.Error as error:
                # A different error (e.g. a CHECK constraint) is not proof of a missing privilege.
                print(f"    -> OTHER ERROR (not a permission denial): {error.diag.message_primary}")
                unexpected += 1
            finally:
                conn.rollback()  # undo anything, always
            print("  -> rolled back\n")
    return unexpected


problems = run_tests("AGENT_DATABASE_URL", AGENT_TESTS) + run_tests("APP_DATABASE_URL", APP_TESTS)
if problems:
    print(f"[FAIL] {problems} result(s) were not what the roles should allow. Check db/roles.sql.")
    sys.exit(1)
print("[ok] agent_writer can't change data or approve proposals; app_reader can review but not edit.")
