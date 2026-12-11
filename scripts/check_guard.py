"""Check the repeated-call guard in chatbot.ask() with a FAKE model: no API calls, no database ($0).

    python scripts/check_guard.py

ask() accepts a client argument, so this script passes in a stand-in "model" that replays a script of
responses (for example, asking for the same tool call three times). The real tools and the freshness
check are swapped for counters, so we can see exactly how many times a tool really ran.

Exit code 0 when every check passes, 1 otherwise.
"""

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))  # so "import chatbot" finds app/chatbot.py

import chatbot  # noqa: E402  (must come after the sys.path change above)

failures = 0


def tool_use(call_id, name, arguments):
    return SimpleNamespace(type="tool_use", id=call_id, name=name, input=arguments)


def response(content, stop_reason):
    usage = SimpleNamespace(input_tokens=100, output_tokens=10)
    return SimpleNamespace(content=content, stop_reason=stop_reason, usage=usage, model="fake-model")


def final(text):
    return response([SimpleNamespace(type="text", text=text)], "end_turn")


class FakeClient:
    """Replays scripted responses and remembers every request it was sent."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **request):
        self.requests.append([dict(m) for m in request["messages"]])
        return self.script.pop(0)


runs = {}


def fake_tool(name):
    def tool(**arguments):
        runs[name] = runs.get(name, 0) + 1
        return {"rows": [{"n": 1}], "record_ids": [], "record_id_type": "test"}

    return tool


def check(label, ok, detail=""):
    global failures
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f" ({detail})" if detail and not ok else ""))


def main():
    # Swap the real tools and freshness check for offline stand-ins.
    chatbot.TOOL_FUNCTIONS = {name: fake_tool(name) for name in chatbot.TOOL_FUNCTIONS}
    chatbot.current_freshness = lambda: None

    print("Scenario 1: the model asks for the same call three times\n")
    runs.clear()
    same = {"months": 12, "without_consultant": False}
    reordered = {"without_consultant": False, "months": 12}  # same arguments, different key order
    client = FakeClient(
        [
            response([tool_use("a", "search_filings", same)], "tool_use"),
            response([tool_use("b", "search_filings", same)], "tool_use"),
            response([tool_use("c", "search_filings", reordered)], "tool_use"),
            final("Done."),
        ]
    )
    result = chatbot.ask("Which schools near Alva filed recently?", client=client)
    check("the tool really ran only once", runs.get("search_filings") == 1, f"ran {runs.get('search_filings')}")
    errors = [call.error for call in result.tool_calls]
    repeated = chatbot.REPEATED_CALL_ERROR
    check("calls 2 and 3 recorded as repeated", errors == [None, repeated, repeated], str(errors))
    last_results = client.requests[-1][-1]["content"]
    check("the model was told it was a repeat (is_error)", last_results[0]["is_error"] is True)
    check("different key order still counts as a repeat", result.tool_calls[2].error == chatbot.REPEATED_CALL_ERROR)
    check("the answer still finished normally", result.status == "ok", result.status)
    check("Sources line collapses the repeats", "× 2" in result.sources, result.sources)
    print(f"      {result.sources}\n")

    print("Scenario 2: the same tool with DIFFERENT arguments (like Q03)\n")
    runs.clear()
    client = FakeClient(
        [
            response(
                [
                    tool_use("d", "count_applications", {"group_by": "consultant"}),
                    tool_use("e", "count_applications", {"group_by": "total"}),
                ],
                "tool_use",
            ),
            final("Done."),
        ]
    )
    result = chatbot.ask("How many applications use a consultant?", client=client)
    check("both calls ran", runs.get("count_applications") == 2, f"ran {runs.get('count_applications')}")
    check("neither was flagged", all(call.error is None for call in result.tool_calls))

    print("\nScenario 3: a new question starts with a clean slate\n")
    runs.clear()
    client = FakeClient([response([tool_use("f", "search_filings", same)], "tool_use"), final("Done.")])
    result = chatbot.ask("Which schools near Alva filed recently?", client=client)
    check("a call repeated from an EARLIER question still runs", runs.get("search_filings") == 1)

    print(f"\n{'All checks passed.' if failures == 0 else f'{failures} check(s) failed.'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
