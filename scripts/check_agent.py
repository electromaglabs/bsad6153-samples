"""Check the agent's limits and evidence rule with a FAKE model and a FAKE database ($0, no risk).

    python scripts/check_agent.py

run_agent() accepts a client, a store, and a clock, so this script passes in stand-ins:
  * a "model" that replays a script of responses (tool calls, proposals, a final answer),
  * an in-memory store instead of agent_runs / agent_proposals,
  * a clock we can move forward, to test the time limit without waiting.
The real read-only tools are swapped for fakes that return chosen application numbers.

Exit code 0 when every check passes, 1 otherwise.
"""

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))  # so "import agent" finds app/agent.py

import agent  # noqa: E402  (must come after the sys.path change above)
import chatbot  # noqa: E402

failures = 0


def check(label, condition, detail=""):
    global failures
    print(f"  [{'PASS' if condition else 'FAIL'}] {label}" + (f"  ({detail})" if detail and not condition else ""))
    if not condition:
        failures += 1


# --- Fake model ---------------------------------------------------------------------------------
def tool_use(call_id, name, arguments):
    return SimpleNamespace(type="tool_use", id=call_id, name=name, input=arguments)


def response(content, stop_reason, input_tokens=1000, output_tokens=100):
    usage = SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens)
    return SimpleNamespace(content=content, stop_reason=stop_reason, usage=usage, model="fake-model")


def asks(*blocks, **usage):
    return response(list(blocks), "tool_use", **usage)


def final(text="Done."):
    return response([SimpleNamespace(type="text", text=text)], "end_turn")


def save(call_id, numbers, content="Prospect: a school that asked for Wi-Fi."):
    return tool_use(call_id, "save_proposal", {"content": content, "application_numbers": numbers})


class FakeClient:
    """Replays scripted responses (or calls a function for endless ones) and records each request."""

    def __init__(self, script, clock=None, seconds_per_call=0):
        self.script = list(script) if isinstance(script, list) else script
        self.calls = 0
        self.timeouts = []
        self.clock = clock
        self.seconds_per_call = seconds_per_call
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **request):
        self.calls += 1
        self.timeouts.append(request.get("timeout"))
        if self.clock:
            self.clock.now += self.seconds_per_call
        if callable(self.script):
            return self.script(self.calls)
        return self.script.pop(0)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


# --- Fake database ------------------------------------------------------------------------------
class FakeStore:
    def __init__(self, existing=("111", "222", "333", "444", "555"), runs_today=0):
        self.existing = set(existing)
        self.runs_today = runs_today
        self.runs = {}
        self.proposals = []

    def runs_in_last_day(self):
        return self.runs_today

    def start_run(self, goal):
        run_id = len(self.runs) + 1
        self.runs[run_id] = {"goal": goal, "status": "running", "steps": []}
        return run_id

    def save_progress(self, run_id, steps, tokens_in, tokens_out, cost_usd, status=None):
        run = self.runs[run_id]
        run.update(steps=list(steps), tokens_in=tokens_in, tokens_out=tokens_out, cost_usd=cost_usd)
        if status:
            run["status"] = status

    def existing_application_numbers(self, numbers):
        return self.existing & set(numbers)

    def insert_proposal(self, run_id, content, evidence):
        self.proposals.append({"run_id": run_id, "content": content, "evidence": evidence})
        return len(self.proposals)


# --- Fake tools: each returns the application numbers we choose ---------------------------------
def fake_lookup(numbers):
    def tool(**arguments):
        rows = [{"application_number": n} for n in numbers]
        return {
            "rows": rows,
            "record_ids": list(numbers),
            "record_id_type": "application_number",
            "total_matching": len(rows),
        }

    return tool


def fake_counts(**arguments):
    # 555 IS in the fake database, but it comes from a counting tool, not an application lookup.
    return {"rows": [{"n": 1}], "record_ids": ["555"], "record_id_type": "group"}


chatbot.TOOL_FUNCTIONS["find_open_bids"] = fake_lookup(["111", "222", "333", "444"])
chatbot.TOOL_FUNCTIONS["search_filings"] = fake_lookup(["999"])  # 999 is NOT in the fake database
chatbot.TOOL_FUNCTIONS["count_applications"] = fake_counts
FRESH = {"hours_since_last_success": 3, "is_stale": False, "freshness_guarantee_hours": 44}
chatbot.current_freshness = lambda: FRESH


def run(script, focus="", **kwargs):
    store = kwargs.pop("store", FakeStore())
    client = FakeClient(script, **kwargs)
    clock = kwargs.get("clock") or FakeClock()
    result = agent.run_agent(focus, client=client, store=store, clock=clock)
    return result, store, client


def types(result):
    return [step["type"] for step in result.steps]


# --- The checks ---------------------------------------------------------------------------------
print("1. A good proposal is saved; one citing a number no tool returned is rejected and logged")
result, store, client = run(
    [
        asks(tool_use("t1", "find_open_bids", {})),
        asks(save("p1", ["111", "222"]), save("p2", ["555"])),  # 555 exists, but no tool returned it
        final("Saved one proposal."),
    ]
)
check("status is completed", result.status == "completed", result.status)
check("exactly 1 proposal saved", len(store.proposals) == 1, len(store.proposals))
check("rejection logged in the trace", "proposal_rejected" in types(result))
check("rejection says why", "Not returned by any tool" in str(result.steps), str(result.steps)[-300:])
evidence = store.proposals[0]["evidence"]
check("evidence lists the numbers", evidence["application_numbers"] == ["111", "222"], evidence)
check(
    "evidence tool calls built by code from the trace",
    [c["name"] for c in evidence["tool_calls"]] == ["find_open_bids", "find_open_bids"],
    evidence,
)
saved_run = store.runs[1]
check("final trace saved to the run row", saved_run["steps"] == result.steps and saved_run["status"] == "completed")

print("2. A number a tool returned but that is NOT in the database is rejected")
result, store, _ = run(
    [
        asks(tool_use("t1", "search_filings", {"near_alva": True})),
        asks(save("p1", ["999"])),
        final("Nothing valid."),
    ]
)
check("nothing saved", store.proposals == [])
check("reason: not found in the database", "Not found in the database" in str(result.steps))
check("status is declined (no proposals)", result.status == "declined", result.status)

print("3. Bad formats, empty evidence, repeats, and IDs from a counting tool are rejected")
result, store, _ = run(
    [
        asks(tool_use("t1", "find_open_bids", {}), tool_use("t2", "count_applications", {})),
        asks(save("p1", ["abc"]), save("p2", []), save("p3", ["111"]), save("p4", ["111"]), save("p5", ["555"])),
        final(),
    ]
)
reasons = [s["reason"] for s in result.steps if s["type"] == "proposal_rejected"]
check("only the valid proposal saved", len(store.proposals) == 1, len(store.proposals))
check("bad format rejected", any("Not valid" in r for r in reasons), reasons)
check("empty evidence rejected", any("No application numbers" in r for r in reasons), reasons)
check("same filing twice rejected", any("Already used" in r for r in reasons), reasons)
check("ID from a non-application tool rejected", any("Not returned by any tool" in r for r in reasons), reasons)

print("4. A fourth proposal is refused")
result, store, _ = run(
    [
        asks(tool_use("t1", "find_open_bids", {})),
        asks(save("p1", ["111"]), save("p2", ["222"]), save("p3", ["333"]), save("p4", ["444"])),
        final(),
    ]
)
check("3 saved", len(store.proposals) == 3, len(store.proposals))
check("4th rejected with the limit reason", "at most 3 proposals" in str(result.steps))

print("5. Step limit: a model that never stops is cut off after 8 calls")
result, store, client = run(lambda n: asks(tool_use(f"t{n}", "find_open_bids", {"days_ahead": n})))
check("status is stopped_steps", result.status == "stopped_steps", result.status)
check("exactly 8 model calls", client.calls == agent.MAX_STEPS, client.calls)
check("run row marked stopped_steps", store.runs[1]["status"] == "stopped_steps")

print("6. Cost limit: a run that spends $0.05 or more stops at once")
expensive = asks(tool_use("t1", "find_open_bids", {}), input_tokens=600_000, output_tokens=0)  # $0.06
result, store, client = run([expensive, final()])
check("status is stopped_cost", result.status == "stopped_cost", result.status)
check("only 1 model call", client.calls == 1, client.calls)
check("the requested tool was NOT run", "tool" not in types(result), types(result))

print("7. Time limit: 25 s per call stops the run before a 4th call; each call gets only the time left")
clock = FakeClock()
result, store, client = run(
    lambda n: asks(tool_use(f"t{n}", "find_open_bids", {"days_ahead": n})), clock=clock, seconds_per_call=25
)
check("status is stopped_time", result.status == "stopped_time", result.status)
check("3 model calls (0 s, 25 s, 50 s; at 75 s no time is left)", client.calls == 3, client.calls)
check("timeouts shrink with the time left", client.timeouts == [60, 35, 10], client.timeouts)

print("8. Decline: nothing fits, the model saves nothing")
result, store, client = run(
    [asks(tool_use("t1", "find_open_bids", {"state": "KS"})), final("No open bids fit, so I saved no proposals.")]
)
check("status is declined", result.status == "declined", result.status)
check("summary kept", "saved no proposals" in result.summary)

print("9. Focus over the limit: no run, no API call")
result, store, client = run([final()], focus="x" * (agent.MAX_FOCUS_CHARS + 1))
check("status too_long", result.status == "too_long", result.status)
check("no API call, no run row", client.calls == 0 and store.runs == {})

print("10. A crash mid-run is marked failed and its trace is still saved (the traceback below is expected)")


def crash(n):
    if n == 1:
        return asks(tool_use("t1", "find_open_bids", {}))
    raise RuntimeError("boom")


result, store, client = run(crash)
check("status is failed", result.status == "failed", result.status)
check("trace saved, including the tool step", "tool" in [s["type"] for s in store.runs[1]["steps"]])

print("11. Daily limit: at 40 runs in 24 hours, no run row and no API call; at 39, the run goes ahead")
result, store, client = run([final()], store=FakeStore(runs_today=agent.MAX_RUNS_PER_DAY))
check("status daily_limit", result.status == "daily_limit", result.status)
check("no API call, no run row", client.calls == 0 and store.runs == {})
result, store, client = run([final("Nothing fits.")], store=FakeStore(runs_today=agent.MAX_RUNS_PER_DAY - 1))
check("one under the limit still runs", result.status == "declined" and client.calls == 1, result.status)

print()
if failures:
    print(f"[FAIL] {failures} check(s) failed.")
    sys.exit(1)
print("[ok] The agent's limits and evidence rule hold.")
