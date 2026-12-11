# Agent Traces (Milestone 6, Part D)

Full traces are saved in `agent_runs.steps`. `python scripts/show_run.py <run_id>` prints one and writes it to `evals/results/agent_run_<id>.json`.

## The runs

| Run | Focus (input) | Status | Model calls | Proposals | Cost | Time |
|---|---|---|---|---|---|---|
| 3 | (none: the standard weekly review) | completed | 3 | 2 (Woodward, Burlington) | $0.0056 | 18.8 s |
| 4 | "Kansas only" | completed | 3 | 3 (Bennington, Hutchinson, Goodland) | $0.0039 | 17.9 s |
| 9 | "Kansas only" (after the change, repeated) | declined | 2 | 0 | $0.0010 | 6.7 s |
| 8 | "bids that accept any manufacturer" (after the change) | stopped_steps | 8 | 0 | $0.0041 | 21.3 s |
| 7 | "Kansas only" (after the change below) | declined | 2 | 0 | $0.0011 | 8.1 s |

**Run 8 is a different failure: a loop.** The agent asked for the identical call `find_open_bids(near_alva=true)` twice in its first step, then once in every step after that. The repeated-call guard (Milestone 5) refused to run it again each time, but the model kept asking. It never tried `no_preference_only=true`, the option the focus called for. The **step limit in code** stopped it after 8 model calls, at $0.0041. So the limits held, but the run produced nothing. This is followed up in Part E (failure causes) and Part F (cost blowups and loops).

## Annotated trace: run 4, "Kansas only" (before)

File: `evals/results/agent_run_4.json`

| Trace entry | What the agent decided | Sensible? |
|---|---|---|
| [1] Model call 1 | It asked for two tools at once: `find_open_bids(state="KS")` and `search_filings(state="KS", near_alva=true)`. | **Partly.** Asking for both in one step was efficient. But the open-bid search was statewide, because `find_open_bids` **had no near-Alva filter**. `search_filings` had one, so the agent could narrow by area only for filings, not for open bids. That is a gap in the tool, not a choice the model made. |
| [2] `find_open_bids(state="KS")` | Returned **50 of 57** open Kansas bids, from Colony to Elkhart, soonest deadline first. | The result was correct, but mostly useless for the task: none of those towns is on the near-Alva list. The row cap also hid the 7 latest deadlines, so the agent never saw them. It was also the costliest step: these 50 rows are why call 2 sent 13,826 input tokens. |
| [3] `search_filings(state="KS", near_alva=true)` | Returned all 4 Kansas filings near Alva (Kiowa ×2, Medicine Lodge, Coldwater). | **Good tool and good arguments.** All four bid deadlines had passed (Jan–Mar 2026), and the agent read that correctly. |
| [4] Model call 2 | It saved 3 proposals from the statewide list: Twin Valley USD 240 (Bennington), Hutchinson Public Schools and Goodland USD 352. | **No, this is the main error.** The task says "in the area around Alva". With no open near-Alva Kansas bids, the right result was to decline. Instead it widened the area on its own, to towns roughly 2.5 to 5 hours away. Two of the three bids also closed in 3 days, which is too soon to prepare a bid. **The facts were right:** every count and item it cited (73 Ruckus switches, about 380 access points, Goodland's racks and UPS units) matches the tool rows. So this was a misread of the *task*, not of the data. |
| [5]–[7] `save_proposal` ×3 | All three passed the evidence check: each application number came from entry [2] and exists in the database. | The code check worked as designed. But it can only prove the evidence is **real**, not that it **fits the task**. A sensible but out-of-scope proposal passes. That is why a person reviews every proposal. |
| [8] Model call 3 | The summary said the three were "Kansas filings from the open-bid list rather than near Alva" and that it "did not measure distances". | **Honest, but too late.** It disclosed the problem instead of acting on it. Nothing in the prompt said it could not widen the area, so it treated widening as allowed. |
| Overall | 3 model calls, no repeated or wasted calls, $0.0039, 17.9 s. | It was efficient and its facts were correct, but it gave the **wrong answer to the task**. I rejected these proposals in the review page. |

**Something I noticed while reading the rows (not changed yet):** entry [2] lists Attica USD 511 (Attica, KS). Its bid is open until 2026-12-22, and it asks for 1,500 feet of cabling and antennas with "No Preference" for manufacturer. That is an excellent fit for an IT and electrical business, and Attica is roughly an hour from Alva. But Attica is not on the hand-made `NEAR_ALVA_TOWNS` list, so the agent can't treat it as nearby. The town list may need to grow. I kept that separate so this section shows one change.

## The change, made because of this trace

Two parts, one commit:

1. **Tool (`app/chatbot.py`):** `find_open_bids` gains `near_alva` (default false), with the same town list and filter as `search_filings`. The description now says: "Set near_alva=true for open bids near Alva or 'near me'." Checked in `scripts/check_tools.py`: the tool's count, 4, matches the same filter written as plain SQL, and `near_alva="yes"` is rejected. Because the default is false, the chatbot's existing checks (Q01, Q07, Q17) are unchanged.
2. **Prompt (`app/agent.py`, rule 1):** "Stay in the area around Alva: call find_open_bids and search_filings with near_alva=true. Search wider only if the user's focus explicitly asks for a wider area, such as 'all of Kansas' or 'statewide'. A focus like 'Kansas only' narrows the area around Alva to its Kansas towns; it does not widen it. Never propose a filing from outside the area unless the focus asked." Rule 3 now says "if nothing **in the area** fits".

The tool change fixes the cause (the agent had no way to ask for open bids near Alva). The prompt change sets the rule it should follow when nothing nearby fits.

## After: run 7, the same input ("Kansas only")

File: `evals/results/agent_run_7.json`

| Trace entry | What happened |
|---|---|
| [1] Model call 1 | `find_open_bids(near_alva=true)` and `search_filings(state="KS", months=3, near_alva=true)`. It used the new option right away. |
| [2] `find_open_bids(near_alva=true)` | 4 rows, all Oklahoma: Woodward, Burlington ×2, Autry Technology Center (Enid). |
| [3] `search_filings(...)` | 0 rows. |
| [4] Model call 2 | It saved no proposals: "Nothing in the Kansas towns near Alva qualifies". It listed the four Oklahoma bids for reference and said it left them out because of the focus. |
| [5] Stop | `declined`, the correct result. `scripts/check_tools.py` confirms 0 open bids near Alva in Kansas. |

| | Run 4 (before) | Run 7 (after) |
|---|---|---|
| Status | completed (3 out-of-area proposals) | **declined** (correct) |
| Model calls | 3 | 2 |
| Input tokens | 32,230 | 8,102 (−75%) |
| Cost | $0.0039 | $0.0011 |
| Time | 17.9 s | 8.1 s |

A side effect: run 7 was also cheaper and faster, because 4 relevant rows replaced 50 irrelevant ones. One small thing to watch: the agent narrowed `search_filings` to 3 months on its own, where the default is 12. It made no difference here, since the 4 Kansas filings near Alva are 9 to 12 months old and all closed, but it is a choice the prompt doesn't ask for. **Run 9 repeated the same input and declined again** (2 model calls, $0.0010, 6.7 s), so the fix holds across runs. It picked 6 months this time instead of 3, which confirms the window is the model's own guess.

The change also helps the standard review. In run 3, the agent limited open bids to `state="OK"` and would have missed any open Kansas bid near Alva. `near_alva=true` covers both states' nearby towns.
