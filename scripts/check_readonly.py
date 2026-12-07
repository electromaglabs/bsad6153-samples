"""Show that the website's database credentials cannot write (Milestone 4, Part B3).

Uses APP_DATABASE_URL, the same read-only connection the deployed site uses, and tries one insert into
sync_runs. Expected result: "permission denied". Nothing is ever written, and the URL is never printed.
"""

import os
import sys

import psycopg
from dotenv import load_dotenv

load_dotenv()

url = os.environ.get("APP_DATABASE_URL")
if not url:
    sys.exit("APP_DATABASE_URL is not set in .env")

with psycopg.connect(url, connect_timeout=10, prepare_threshold=None) as conn:
    print("Connected as:", conn.execute("select current_user").fetchone()[0])
    try:
        conn.execute("insert into sync_runs (status, trigger) values (%s, %s)", ("failed", "manual"))
        conn.rollback()  # never keep it, even if it somehow succeeded
        print("UNEXPECTED: the insert was allowed (rolled back). The role is NOT read-only.")
        sys.exit(1)
    except psycopg.errors.InsufficientPrivilege as err:
        print("Write refused, as expected:", str(err).splitlines()[0])
