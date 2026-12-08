"""The E-Rate Lead Finder chatbot core (Milestone 5).

One function, ask(), is shared by the website (app/streamlit_app.py) and the evaluation runner
(evals/run_evals.py), so the evaluation tests exactly what visitors use. This file never imports
Streamlit.

Try it from the project folder:

    python app/chatbot.py "When was the data last updated?"

Safety rules this file enforces IN CODE (docs/chatbot_rules.md lists every rule and how it is enforced):
  * The model never touches the database. It may only ask for a TOOL: a Python function here that
    runs a fixed, parameterized query as the read-only app_reader role, in a READ ONLY transaction.
  * Tool inputs are validated before any query runs, and every tool returns at most MAX_ROWS rows.
  * Hard limits: response length (MAX_TOKENS), steps per question (MAX_STEPS), question length
    (MAX_QUESTION_CHARS), and questions per session (MAX_MESSAGES_PER_SESSION).
  * Errors never reach the visitor raw. Each becomes a friendly message; details go to the server log.
  * Session memory resends only earlier questions and final answers (never raw tool results), and only
    the last MAX_HISTORY_TURNS exchanges, so cost per question stays bounded.
"""

import json
import logging
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import anthropic
import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()

log = logging.getLogger("nextech_chatbot")

# ---------------------------------------------------------------------------
# Limits and prices (part of the spending controls)
# ---------------------------------------------------------------------------
MODEL = "claude-haiku-5-5"  # switched from claude-sonnet-5-5 to cut cost (Milestone 5)
MAX_TOKENS_CAP = 2500  # the most any one response may use (fits a 15-row table plus sources)
# CHAT_MAX_TOKENS may LOWER the cap (used to test the cut-off message), never raise it.
MAX_TOKENS = min(int(os.environ.get("CHAT_MAX_TOKENS", MAX_TOKENS_CAP)), MAX_TOKENS_CAP)
MAX_STEPS = 6  # model calls per question; the loop stops here whatever the model wants
MAX_QUESTION_CHARS = 1000
MAX_MESSAGES_PER_SESSION = 20
MAX_HISTORY_TURNS = 6  # earlier question/answer pairs resent as session memory
# The most rows any tool may return; total_matching always gives the full count. On Sonnet 5.5, a
# 50-row bid list once overflowed the response limit; the prompt now asks for at most 15 rows shown.
MAX_ROWS = 50

# Freshness guarantee from Milestone 3 (docs/data_dictionary.md); the website banner uses the same value.
FRESHNESS_HOURS = float(os.environ.get("FRESHNESS_HOURS", "44"))
LOCAL_TZ = ZoneInfo("America/Chicago")

# "Today" in Oklahoma, not in UTC (the database's clock). Fixed SQL text, never built from input.
TODAY_SQL = "(now() at time zone 'America/Chicago')::date"
# consulting_firm_data is packed as {name|registration number|phone|email}: tools keep the NAME only.
CONSULTANT_NAME_SQL = (
    "coalesce(nullif(split_part(trim(both '{}' from a.consulting_firm_data), '|', 1), ''), '(no consultant)')"
)
# "Near Alva" = a hand-made list of towns about an hour's drive from Alva, OK (golden question Q05).
# It is an approximation, not a measured drive time. The website imports this same list.
NEAR_ALVA_TOWNS = [
    "ALVA, OK", "WAYNOKA, OK", "CHEROKEE, OK", "BURLINGTON, OK", "ALINE, OK", "FAIRVIEW, OK",
    "ENID, OK", "KREMLIN, OK", "LAHOMA, OK", "DRUMMOND, OK", "RINGWOOD, OK", "WOODWARD, OK",
    "BUFFALO, OK", "SEILING, OK", "MEDICINE LODGE, KS", "KIOWA, KS", "COLDWATER, KS",
]  # fmt: skip
STATES = ["OK", "KS"]  # the only states the sync downloads (ingest/fetch.py)
FUNDING_YEARS = [2026, 2027]
IN_PROGRESS_NOTE = "Funding year 2027's filing season is still in progress, so its counts are incomplete."

# USD per million tokens for Claude Haiku 5.5, from Anthropic's pricing page (checked 2026-12-07).
# Used only to estimate cost in the trace. These rates apply to prompts up to 100,000 tokens; above
# that, Haiku 5.5 charges five times as much ($0.50 / $2.50). Our prompts stay far below 100,000.
# Check again if you change MODEL. (Sonnet 5.5 was $2.00 / $10.00.)
PRICE_INPUT_PER_MTOK = 0.10
PRICE_OUTPUT_PER_MTOK = 0.50

# Friendly messages: the only error text a visitor ever sees.
MESSAGES = {
    "empty": "Please type a question.",
    "too_long": f"Please keep questions under {MAX_QUESTION_CHARS:,} characters.",
    "session_limit": (
        f"You've reached the limit of {MAX_MESSAGES_PER_SESSION} questions for this session. "
        "Sign out and back in to start a new session."
    ),
    "rate_limited": "The chatbot is getting too many requests right now. Please wait a minute and try again.",
    "busy": "The AI service is busy right now. Please try again in a minute.",
    "credit": "The chatbot has reached its spending limit for now. Please try again later.",
    "setup": "The chatbot isn't set up correctly. The site owner has been notified in the server log.",
    "connection": "The chatbot couldn't reach the AI service. Please try again shortly.",
    "cut_off": "The answer was cut off by the length limit. Please try a narrower question.",
    "too_many_steps": "That question needed too many steps to answer. Please try a narrower question.",
    "refused": "The AI service declined to answer that request.",
    "error": "Something went wrong while answering. Please try again later.",
}


# ---------------------------------------------------------------------------
# Trace: what happened while answering one question
# ---------------------------------------------------------------------------
@dataclass
class ToolCall:
    name: str
    arguments: dict
    row_count: int = 0
    record_ids: list = field(default_factory=list)
    error: str | None = None
    milliseconds: int = 0


@dataclass
class ChatResult:
    answer: str
    status: str = "ok"  # "ok", or a key of MESSAGES explaining why there is no real answer
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    seconds: float = 0.0
    steps: int = 0
    model: str = MODEL

    @property
    def sent_to_model(self):
        """True if this question reached the API (and so counts toward the session limit)."""
        return self.steps > 0


# ---------------------------------------------------------------------------
# Database access: read-only role, read-only transaction, parameters only
# ---------------------------------------------------------------------------
class ToolInputError(ValueError):
    """The model asked for a tool with arguments that failed validation."""


def _query(sql, params=None):
    url = os.environ.get("APP_DATABASE_URL")
    if not url:
        raise RuntimeError("APP_DATABASE_URL is not set")
    # prepare_threshold=None: Supabase's connection pooler doesn't support prepared statements.
    with psycopg.connect(url, connect_timeout=10, prepare_threshold=None, row_factory=dict_row) as conn:
        conn.read_only = True  # BEGIN READ ONLY: a second guard on top of the role's permissions
        return conn.execute(sql, params).fetchall()


# ---------------------------------------------------------------------------
# Tools. Each one: validate inputs, run fixed SQL, cap rows, return the IDs of the records used.
# The model chooses tools by reading these names and descriptions, so they are part of the logic.
# ---------------------------------------------------------------------------
def _check_int(name, value, low, high):
    """None is allowed (it means 'no filter'); otherwise a whole number from low to high."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ToolInputError(f"{name} must be a whole number from {low} to {high}")
    return value


def _check_choice(name, value, choices):
    if value is None:
        return None
    if value not in choices:
        raise ToolInputError(f"{name} must be one of {choices}")
    return value


def _check_bool(name, value):
    if not isinstance(value, bool):
        raise ToolInputError(f"{name} must be true or false")
    return value


def _lookup_result(rows, filters):
    """Package rows from an application-level lookup: IDs are application numbers."""
    total = rows[0]["total_matching"] if rows else 0
    for row in rows:
        del row["total_matching"]
    return {
        "rows": rows,
        "record_ids": [row["application_number"] for row in rows],
        "record_id_type": "application_number",
        "total_matching": total,
        "filters": filters,
    }


def get_data_freshness():
    rows = _query(
        """
        select
            s.run_id, s.started_at, s.finished_at, s.status,
            s.records_inserted, s.records_updated,
            (select status from sync_runs order by started_at desc limit 1) as latest_attempt_status
        from sync_runs s
        where s.status = 'success'
        order by s.finished_at desc
        limit 1
        """
    )
    if not rows:
        return {"rows": [], "record_ids": [], "note": "No successful sync has ever finished."}
    row = rows[0]
    hours_old = (datetime.now(UTC) - row["finished_at"]).total_seconds() / 3600
    row["hours_since_last_success"] = round(hours_old, 1)
    row["freshness_guarantee_hours"] = FRESHNESS_HOURS
    row["is_stale"] = hours_old > FRESHNESS_HOURS
    return {"rows": [row], "record_ids": [row["run_id"]], "record_id_type": "sync run_id"}


def find_open_bids(days_ahead=None, state=None, no_preference_only=False):
    days_ahead = _check_int("days_ahead", days_ahead, 1, 365)
    state = _check_choice("state", state, STATES)
    no_preference_only = _check_bool("no_preference_only", no_preference_only)
    rows = _query(
        f"""
        select
            a.application_number,
            ap.name                                     as applicant,
            initcap(ap.city)                            as city,
            ap.state,
            a.funding_year,
            a.allowable_contract_date                   as bid_deadline,
            a.allowable_contract_date - {TODAY_SQL}     as days_left,
            coalesce(string_agg(distinct
                sr.function || coalesce(' (' || sr.quantity || ' ' || sr.unit || ')', '')
                || coalesce(', manufacturer: ' || nullif(sr.manufacturer, ''), ''),
                '; ') filter (where not %(np)s or sr.manufacturer = 'No Preference'), '') as requested,
            count(*) over ()                            as total_matching
        from applications a
        join applicants ap            on ap.applicant_id = a.applicant_id
        left join service_requests sr on sr.application_id = a.application_id
        where a.status = 'Certified'
          and a.allowable_contract_date >= {TODAY_SQL}
          and (%(days)s::int is null or a.allowable_contract_date <= {TODAY_SQL} + %(days)s::int)
          and (%(state)s::text is null or ap.state = %(state)s::text)
          and (not %(np)s or exists (
                select 1 from service_requests s2
                where s2.application_id = a.application_id and s2.manufacturer = 'No Preference'))
        group by a.application_id, ap.applicant_id
        order by a.allowable_contract_date, ap.name
        limit {MAX_ROWS}
        """,
        {"days": days_ahead, "state": state, "np": no_preference_only},
    )
    filters = {"days_ahead": days_ahead, "state": state, "no_preference_only": no_preference_only}
    return _lookup_result(rows, filters)


def search_filings(near_alva=False, state=None, months=12, without_consultant=False):
    near_alva = _check_bool("near_alva", near_alva)
    state = _check_choice("state", state, STATES)
    months = _check_int("months", 12 if months is None else months, 1, 24)
    without_consultant = _check_bool("without_consultant", without_consultant)
    rows = _query(
        f"""
        select
            a.application_number,
            ap.name                                     as applicant,
            initcap(ap.city)                            as city,
            ap.state,
            a.funding_year,
            (a.certified_at at time zone 'America/New_York')::date as certified,
            a.allowable_contract_date                   as bid_deadline,
            {CONSULTANT_NAME_SQL}                       as consultant,
            coalesce(string_agg(distinct sr.function, '; ' order by sr.function), '') as requested,
            count(*) over ()                            as total_matching
        from applications a
        join applicants ap            on ap.applicant_id = a.applicant_id
        left join service_requests sr on sr.application_id = a.application_id
        where a.status = 'Certified'
          and a.certified_at >= now() - make_interval(months => %(months)s)
          and (not %(near)s or upper(ap.city) || ', ' || ap.state = any(%(towns)s))
          and (%(state)s::text is null or ap.state = %(state)s::text)
          and (not %(no_consultant)s or a.consulting_firm_data is null)
        group by a.application_id, ap.applicant_id
        order by a.certified_at desc
        limit {MAX_ROWS}
        """,
        {
            "months": months,
            "near": near_alva,
            "towns": NEAR_ALVA_TOWNS,
            "state": state,
            "no_consultant": without_consultant,
        },
    )
    filters = {"near_alva": near_alva, "state": state, "months": months, "without_consultant": without_consultant}
    result = _lookup_result(rows, filters)
    if near_alva:
        result["note"] = "'Near Alva' is a hand-made list of towns, not a measured drive time."
    return result


def get_equipment_demand(service_category="Category 2", top_n=15):
    service_category = _check_choice("service_category", service_category, ["Category 1", "Category 2"])
    top_n = _check_int("top_n", 15 if top_n is None else top_n, 1, 25)
    rows = _query(
        """
        select
            sr.function,
            count(distinct a.application_id) filter (where a.funding_year = 2026) as applications_fy2026,
            count(distinct a.application_id) filter (where a.funding_year = 2027) as applications_fy2027,
            count(distinct a.application_id)                                       as applications_total,
            (select count(distinct s2.application_id) from service_requests s2
              where s2.service_category = %(cat)s)                                 as applications_counted
        from service_requests sr
        join applications a on a.application_id = sr.application_id
        where sr.service_category = %(cat)s
        group by sr.function
        order by applications_total desc, sr.function
        limit %(top)s
        """,
        {"cat": service_category, "top": top_n},
    )
    counted = rows[0]["applications_counted"] if rows else 0
    for row in rows:
        del row["applications_counted"]
    return {
        "rows": rows,
        "record_ids": [],
        "record_id_type": "none (aggregate; see applications_counted)",
        "applications_counted": counted,
        "filters": {"service_category": service_category, "top_n": top_n},
        "note": "Counts are applications (Form 470s), not line items. " + IN_PROGRESS_NOTE,
    }


# Fixed SQL for each group_by choice. The model picks a KEY; it never supplies SQL text.
# {where} is filled in by count_applications. The consultant entry is an f-string (to insert
# CONSULTANT_NAME_SQL), so it writes {{where}} to produce the literal text {where}.
_COUNT_SQL = {
    "total": """
        select count(*) as applications, count(distinct a.applicant_id) as applicants
        from applications a {where}""",
    "state_and_year": """
        select ap.state, a.funding_year, count(*) as applications, count(distinct ap.applicant_id) as applicants
        from applications a join applicants ap on ap.applicant_id = a.applicant_id {where}
        group by ap.state, a.funding_year order by a.funding_year, ap.state""",
    "certified_month": """
        select to_char(date_trunc('month', a.certified_at at time zone 'America/New_York'), 'YYYY-MM')
               as month_certified, count(*) as applications
        from applications a {where}
        group by 1 order by 1""",
    "consultant": f"""
        select {CONSULTANT_NAME_SQL} as consultant, count(*) as applications,
               round(100.0 * count(*) / sum(count(*)) over (), 1) as percent_of_applications
        from applications a {{where}}
        group by 1 order by applications desc, 1""",
    "repeat_filers": """
        select ap.billed_entity_number, ap.name as applicant, initcap(ap.city) as city, ap.state,
               count(distinct a.funding_year) as funding_years, count(*) as applications,
               count(*) over () as total_repeat_filers
        from applications a join applicants ap on ap.applicant_id = a.applicant_id {where}
        group by ap.applicant_id having count(distinct a.funding_year) >= 2
        order by applications desc, ap.name""",
}
_COUNT_WHERE = """
        where (%(fy)s::int is null or a.funding_year = %(fy)s::int)
          and (%(days)s::int is null or a.first_seen_at >= now() - make_interval(days => %(days)s::int))"""


def count_applications(group_by="total", funding_year=None, first_seen_within_days=None):
    group_by = _check_choice("group_by", group_by, list(_COUNT_SQL))
    if group_by is None:
        raise ToolInputError(f"group_by must be one of {list(_COUNT_SQL)}")
    funding_year = _check_choice("funding_year", funding_year, FUNDING_YEARS)
    first_seen_within_days = _check_int("first_seen_within_days", first_seen_within_days, 1, 90)
    if group_by == "repeat_filers" and funding_year is not None:
        raise ToolInputError("funding_year can't be combined with repeat_filers (it needs both years)")
    # str.replace, not str.format: the consultant SQL contains a literal {} that format would misread.
    sql = _COUNT_SQL[group_by].replace("{where}", _COUNT_WHERE) + f"\n        limit {MAX_ROWS}"
    rows = _query(sql, {"fy": funding_year, "days": first_seen_within_days})
    filters = {"group_by": group_by, "funding_year": funding_year, "first_seen_within_days": first_seen_within_days}
    result = {"rows": rows, "record_ids": [], "record_id_type": "none (aggregate counts)", "filters": filters}
    if group_by == "repeat_filers":
        result["total_matching"] = rows[0]["total_repeat_filers"] if rows else 0
        for row in rows:
            del row["total_repeat_filers"]
        result["record_ids"] = [row["billed_entity_number"] for row in rows]
        result["record_id_type"] = "billed_entity_number (applicant)"
    elif group_by == "consultant":
        result["note"] = "Shows the top consulting firms by number of applications; '(no consultant)' = filed directly."
    if group_by in ("state_and_year", "certified_month") and funding_year != 2026:
        result["note"] = IN_PROGRESS_NOTE
    return result


_NULLABLE_STATE = {
    "type": "string",
    "enum": STATES,
    "description": "Limit to one state: OK or KS. Leave out for both states.",
}

TOOLS = [
    {
        "name": "get_data_freshness",
        "description": (
            "Returns when the database was last successfully updated from USAC: the sync run_id, "
            "finished_at time, hours since then, the freshness guarantee in hours, whether the data is "
            "stale, and the status of the most recent sync attempt. Call it for questions about how "
            "current the data is, and before answering questions about open bids or recent filings."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "find_open_bids",
        "description": (
            "Lists Form 470 applications that are still open for bidding (certified, and the allowable "
            "contract date, i.e. the bid deadline, is today or later), soonest deadline first, with "
            "applicant, city, state, deadline, days left, and the items requested. Use for 'what can I bid "
            "on', 'which bids close soon', or brand-neutral ('No Preference' manufacturer) requests. "
            f"Returns at most {MAX_ROWS} rows plus total_matching, the full count."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "days_ahead": {
                    "type": "integer",
                    "description": "Only bids whose deadline is within this many days from today, 1 to 365. "
                    "Leave out for every open bid.",
                },
                "state": _NULLABLE_STATE,
                "no_preference_only": {
                    "type": "boolean",
                    "description": "true = only applications with at least one request whose manufacturer is "
                    "exactly 'No Preference', and list only those requests. Default false.",
                },
            },
            "required": [],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "search_filings",
        "description": (
            "Lists certified Form 470 applications filed (certified) in the last N months, newest first, "
            "with applicant, city, state, certified date, bid deadline, consultant name, and items "
            "requested, whether or not bidding is still open. Use for 'who filed recently', 'near Alva', "
            "or 'filed without a consultant'. Never returns contact details. "
            f"Returns at most {MAX_ROWS} rows plus total_matching, the full count."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "near_alva": {
                    "type": "boolean",
                    "description": "true = only the hand-made list of 17 towns about an hour from Alva, OK. "
                    "Default false.",
                },
                "state": _NULLABLE_STATE,
                "months": {"type": "integer", "description": "Look back this many months, 1 to 24. Default 12."},
                "without_consultant": {
                    "type": "boolean",
                    "description": "true = only applications filed directly, with no E-Rate consultant. Default false.",
                },
            },
            "required": [],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "get_equipment_demand",
        "description": (
            "Ranks the services or equipment (the 'function', e.g. Switches, Wireless Access Points) that "
            "applications request most, counting applications rather than line items, with separate counts "
            "for funding years 2026 and 2027 so demand can be compared between years."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "service_category": {
                    "type": "string",
                    "enum": ["Category 1", "Category 2"],
                    "description": "Category 1 = internet access and data transmission; Category 2 = "
                    "equipment inside buildings (internal connections). Default Category 2.",
                },
                "top_n": {"type": "integer", "description": "How many functions to return, 1 to 25. Default 15."},
            },
            "required": [],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "count_applications",
        "description": (
            "Counts Form 470 applications. group_by chooses the breakdown: 'total' (one overall count), "
            "'state_and_year' (OK vs KS per funding year), 'certified_month' (applications certified per "
            "month, US Eastern time), 'consultant' (top E-Rate consulting firms with percent of "
            "applications; '(no consultant)' = filed directly), or 'repeat_filers' (applicants that filed "
            "in both funding years). Use first_seen_within_days for 'new in the last N days'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "group_by": {
                    "type": "string",
                    "enum": list(_COUNT_SQL),
                    "description": "The breakdown to return.",
                },
                "funding_year": {
                    "type": "integer",
                    "enum": FUNDING_YEARS,
                    "description": "Only this funding year (2026 or 2027). Leave out for both. "
                    "Not allowed with repeat_filers.",
                },
                "first_seen_within_days": {
                    "type": "integer",
                    "description": "Only applications this database first stored within this many days, "
                    "1 to 90. Leave out for all.",
                },
            },
            "required": ["group_by"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]

TOOL_FUNCTIONS = {
    "get_data_freshness": get_data_freshness,
    "find_open_bids": find_open_bids,
    "search_filings": search_filings,
    "get_equipment_demand": get_equipment_demand,
    "count_applications": count_applications,
}


def run_tool(name, arguments):
    """Run one tool call. Returns (text for the model, ToolCall for the trace)."""
    call = ToolCall(name=name, arguments=dict(arguments or {}))
    start = time.perf_counter()
    function = TOOL_FUNCTIONS.get(name)
    try:
        if function is None:
            raise ToolInputError(f"unknown tool {name!r}")
        result = function(**call.arguments)
        rows = result["rows"][:MAX_ROWS]  # second guard; each tool's SQL also limits its rows
        call.row_count = len(rows)
        call.record_ids = list(result.get("record_ids", []))[:MAX_ROWS]
        extras = {key: value for key, value in result.items() if key not in ("rows", "record_ids")}
        payload = {"row_count": len(rows), "record_ids": call.record_ids, **extras, "rows": rows}
        text = json.dumps(payload, default=str)
    except (ToolInputError, TypeError) as error:  # TypeError: wrong or missing argument names
        call.error = f"Invalid input: {error}"
        text = call.error
    except (RuntimeError, psycopg.Error):
        # Never pass raw database errors to the model: they can reveal internals.
        log.exception("Tool %s failed", name)
        call.error = "The database is unavailable right now."
        text = call.error
    call.milliseconds = round((time.perf_counter() - start) * 1000)
    return text, call


# ---------------------------------------------------------------------------
# The chatbot
# ---------------------------------------------------------------------------
def system_prompt():
    today = datetime.now(LOCAL_TZ).strftime("%A, %B %d, %Y")
    return (
        "You are the E-Rate Lead Finder assistant for NexTech Consulting, an IT and electrical services "
        "company near Alva, Oklahoma. You answer questions about E-Rate FCC Form 470 filings stored in "
        "this project's database.\n"
        f"Today is {today} (US Central time).\n"
        "Rules:\n"
        "1. Every fact, number, name, or date in your answer must come from a tool result returned in "
        "THIS turn. Earlier messages are context for what the user means, never a source of facts.\n"
        "2. If the tools return nothing relevant, say plainly that the data doesn't answer the question.\n"
        "3. When listing records, use a compact table, one row per record, with short cells. Show at most "
        "15 rows (in the order the tool returned them) and always state the total, e.g. 'showing 15 of 72'.\n"
        "4. End every answer with a 'Sources:' line naming each tool you called, its arguments, and how "
        "many records it returned."
    )


def _cost(input_tokens, output_tokens):
    return (input_tokens * PRICE_INPUT_PER_MTOK + output_tokens * PRICE_OUTPUT_PER_MTOK) / 1_000_000


def _history_messages(history):
    """Turn earlier (question, answer) pairs into alternating user/assistant messages."""
    messages = []
    for question, answer in (history or [])[-MAX_HISTORY_TURNS:]:
        messages.append({"role": "user", "content": question})
        messages.append({"role": "assistant", "content": answer})
    return messages


def ask(question, history=None, client=None):
    """Answer one question. history is a list of earlier (question, answer) pairs from this session.

    Never raises: every problem comes back as a ChatResult whose status says what went wrong.
    """
    started = time.perf_counter()
    result = ChatResult(answer="")

    def finish(status, answer=None):
        result.status = status
        result.answer = answer if answer is not None else MESSAGES[status]
        result.seconds = round(time.perf_counter() - started, 2)
        result.cost_usd = round(_cost(result.input_tokens, result.output_tokens), 6)
        return result

    # Limits checked in code BEFORE any API call, so a rejected question costs nothing.
    question = (question or "").strip()
    if not question:
        return finish("empty")
    if len(question) > MAX_QUESTION_CHARS:
        return finish("too_long")
    if len(history or []) >= MAX_MESSAGES_PER_SESSION:
        return finish("session_limit")

    messages = _history_messages(history) + [{"role": "user", "content": question}]
    try:
        client = client or anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
        for step in range(1, MAX_STEPS + 1):
            result.steps = step
            response = client.beta.messages.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=system_prompt(),
                tools=TOOLS,
                messages=messages,
                output_config={"effort": "low"},  # thoroughness vs cost; tuned in Week 7
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # retry a wrongly declined request on a suitable model
            )
            result.model = response.model
            result.input_tokens += response.usage.input_tokens
            result.output_tokens += response.usage.output_tokens

            if response.stop_reason == "refusal":
                return finish("refused")
            if response.stop_reason == "max_tokens":
                return finish("cut_off")
            if response.stop_reason != "tool_use":
                text = "".join(block.text for block in response.content if block.type == "text").strip()
                return finish("ok", text)

            # The model asked for tools: run each, then send all the results back together.
            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                text, call = run_tool(block.name, block.input)
                result.tool_calls.append(call)
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": text,
                        "is_error": call.error is not None,
                    }
                )
            messages.append({"role": "user", "content": tool_results})
        return finish("too_many_steps")

    except anthropic.RateLimitError:
        log.warning("Rate limited by the API")
        return finish("rate_limited")
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        log.error("API key missing, invalid, or not allowed")
        return finish("setup")
    except anthropic.BadRequestError as error:
        if "credit balance" in str(error).lower():
            log.error("Out of API credit")
            return finish("credit")
        log.exception("Request rejected by the API")
        return finish("error")
    except anthropic.APIStatusError as error:
        log.exception("API error %s", error.status_code)
        return finish("busy" if error.status_code in (500, 502, 503, 529) else "error")
    except anthropic.APIConnectionError:
        log.exception("Could not reach the API")
        return finish("connection")
    except Exception:  # last line of defense: never show a stack trace to a visitor
        log.exception("Unexpected chatbot error")
        return finish("error")


def print_trace(result):
    """Print the trace the way the website's expander shows it."""
    print(f"status={result.status} model={result.model} steps={result.steps}")
    for call in result.tool_calls:
        outcome = f"ERROR {call.error}" if call.error else f"{call.row_count} rows, ids={call.record_ids[:10]}"
        print(f"  tool {call.name}({json.dumps(call.arguments)}) -> {outcome} [{call.milliseconds} ms]")
    print(
        f"tokens in/out={result.input_tokens}/{result.output_tokens} cost~${result.cost_usd:.4f} time={result.seconds}s"
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    answer = ask(" ".join(sys.argv[1:]) or "When was the data last updated?")
    print(answer.answer, "\n")
    print_trace(answer)
