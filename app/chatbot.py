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
MODEL = "claude-sonnet-5-5"
MAX_TOKENS_CAP = 1500  # the most any one response may use
# CHAT_MAX_TOKENS may LOWER the cap (used to test the cut-off message), never raise it.
MAX_TOKENS = min(int(os.environ.get("CHAT_MAX_TOKENS", MAX_TOKENS_CAP)), MAX_TOKENS_CAP)
MAX_STEPS = 6  # model calls per question; the loop stops here whatever the model wants
MAX_QUESTION_CHARS = 1000
MAX_MESSAGES_PER_SESSION = 20
MAX_HISTORY_TURNS = 6  # earlier question/answer pairs resent as session memory
MAX_ROWS = 50  # the most rows any tool may return

# Freshness guarantee from Milestone 3 (docs/data_dictionary.md); the website banner uses the same value.
FRESHNESS_HOURS = float(os.environ.get("FRESHNESS_HOURS", "44"))
LOCAL_TZ = ZoneInfo("America/Chicago")

# USD per million tokens for Claude Sonnet 5.5, from Anthropic's pricing page (checked 2026-12-07).
# Used only to estimate cost in the trace. Check again if you change MODEL.
PRICE_INPUT_PER_MTOK = 2.00
PRICE_OUTPUT_PER_MTOK = 10.00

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
    return {"rows": [row], "record_ids": [row["run_id"]]}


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
]

TOOL_FUNCTIONS = {"get_data_freshness": get_data_freshness}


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
        payload = {"row_count": len(rows), "record_ids": call.record_ids, "rows": rows}
        if "note" in result:
            payload["note"] = result["note"]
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
        "3. End every answer with a 'Sources:' line naming each tool you called, its arguments, and how "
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
