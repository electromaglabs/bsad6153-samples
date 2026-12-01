# Code tour (Milestone 4, Part B1)

Written by the AI assistant (Claude) after building the app, against commit `91e7ed4` on `milestone-4`.
**Every claim below must be checked against the code by me.** Mark each one ✔ (correct) or ✘ (wrong), and
correct the wrong ones in the "Correction" column. Line numbers refer to the files as committed.

## `app/streamlit_app.py` (514 lines)

**What it does:** the whole public website. It shows the NexTech header, a freshness banner from `sync_runs`,
the "Applications near me" table with filters (Q5 town list), and an "Application details" panel for the
selected row (dates, services requested, consultant name, RFP documents), then the About section and footer.
All database access goes through one function, `_run()`; each `load_*()` function holds one query and is
cached with `st.cache_data`.

| # | Claim | Lines | ✔ / ✘ | Correction |
|---|---|---|---|---|
| 1 | **(c) Secrets read:** `load_dotenv()` loads `.env` into the environment (locally only; on Render the variables come from the service settings). | 34 | | |
| 2 | **(c) Secrets read:** `APP_DATABASE_URL` is read from the environment inside `_run()`, every time a query runs. It is the only secret the file reads. `FRESHNESS_HOURS` (line 39) is read too, but it is a setting, not a secret. | 79 | | |
| 3 | **(d) Errors handled:** if `APP_DATABASE_URL` is missing, `_run()` raises a `FriendlyError` with a plain message instead of crashing. | 80–81 | | |
| 4 | **(a) Connection opened:** the only database connection in the app is opened with `psycopg.connect(url, connect_timeout=10, prepare_threshold=None, row_factory=dict_row)`. The `with` block closes it after each query. | 84 | | |
| 5 | **(a) Read-only guard:** `conn.read_only = True` makes every transaction start as `BEGIN READ ONLY`, so a write would fail even if the role allowed it. | 85 | | |
| 6 | **(b) Queries run:** every query in the app runs on this single line, `conn.execute(sql, params).fetchall()`. Values are passed separately in `params`, never pasted into the SQL. | 86 | | |
| 7 | **(d) Errors handled:** `OperationalError` (can't connect, e.g. the database is down) → "We couldn't reach the database…". The real error goes to the server log with `log.exception`, not to the page. | 87–91 | | |
| 8 | **(d) Errors handled:** `InsufficientPrivilege` (permission denied) → "This information isn't available to the public site." | 92–94 | | |
| 9 | **(d) Errors handled:** any other `psycopg.Error` → "Something went wrong while loading the data…". `from None` hides the original exception chain. | 95–97 | | |
| 10 | **Caching:** six functions are decorated with `@st.cache_data(ttl=CACHE_TTL_SECONDS)`, and `CACHE_TTL_SECONDS = 60 * 60` (1 hour). Errors are raised, not returned, so they are never cached. | 43, 102, 113, 132, 168, 188, 213 | | |
| 11 | **(b) Query: freshness.** `load_sync_status()` reads the newest successful `finished_at` and the status of the latest run from `sync_runs`. No parameters. | 103–110 | | |
| 12 | **(b) Query: summary counts.** `load_summary()` counts certified applications in the chosen towns filed in the last 12 months, open now, and closing within 14 days. The towns go in as `%(towns)s`. | 114–129 (params 128) | | |
| 13 | **(b) Query: near-me list.** `load_near_me()` lists applications in the chosen towns with deadline, days left, consultant name, services requested and RFP document count. Towns, the open-only switch and the search text all go in as parameters. | 133–165 (params 164) | | |
| 14 | The search text has LIKE wildcards (`%`, `_`, `\`) escaped before it is used, so a visitor typing `%` matches a literal percent sign. | 135 | | |
| 15 | **(b) Query: one application.** `load_application()` reads the header for one application, by `%(n)s`. It does not select any contact column. | 169–185 | | |
| 16 | **(b) Query: services.** `load_services()` reads the service request lines for one application. | 189–210 | | |
| 17 | **(b) Query: RFP documents.** `load_documents()` lists each RFP document once, even if it is attached to several lines. | 214–230 | | |
| 18 | Some SQL strings are f-strings, but they only insert two fixed constants written in the file, `CONSULTANT_NAME_SQL` and `TODAY_SQL`. No visitor input ever goes into an f-string. | 58–61, 116, 137, 171 | | |
| 19 | `CONSULTANT_NAME_SQL` keeps only the first part of `consulting_firm_data` (the name), so the consultant's phone and email are never shown. | 58–60 | | |
| 20 | `TODAY_SQL` uses Oklahoma's date (`America/Chicago`) instead of the database's `current_date` (UTC), so "days left" doesn't change early in the evening. | 61 | | |
| 21 | **(d) Errors handled:** `safe()` calls a loader and, on `FriendlyError`, shows the message with `st.warning` and returns `None`. Every view calls the loaders through `safe()`. | 233–239, 293, 339, 347, 391, 431, 456 | | |
| 22 | **(d) Empty results:** each view shows a plain `st.info` message when there is nothing to show: no sync yet (298), no towns chosen (335), no matching applications (350), application not found (394), no services (433), no documents (458). | listed | | |
| 23 | The freshness banner turns into an orange "Data may be out of date" warning when the data is older than `FRESHNESS_HOURS` (44). | 292–318 | | |
| 24 | Clicking a row works through `st.dataframe(..., on_select="rerun", selection_mode="single-row")`; the selected row's application number is passed to `detail_view()`. | 363, 378–382 | | |

## `.streamlit/config.toml` (24 lines)

**What it does:** Streamlit settings: the theme colors from the logo, hiding error details, and limiting local
runs to this computer. It contains no secrets.

| # | Claim | Lines | ✔ / ✘ | Correction |
|---|---|---|---|---|
| 25 | **(d) Errors handled:** `showErrorDetails = "none"` stops Streamlit from showing a stack trace if the code ever crashes. | 14 | | |
| 26 | `address = "localhost"` makes a local run reachable only from this computer. Render's start command overrides it with `--server.address 0.0.0.0`. | 21 | | |
| 27 | **(a), (b), (c):** this file opens no connection, runs no query and reads no secret. | — | | |

## Summary of my checks

- Claims checked: __ of 27 · ✔ __ · ✘ __
- The ✘ I'll show in the screencast: #__
