# Evaluation Report: Milestone 5 vs. Milestone 6

Model: Claude Haiku 5.5 throughout. Every number below is computed from the result files in `evals/results/`, not estimated. Grades are mine, given by hand.

| Source | File |
|---|---|
| Milestone 5 golden questions (graded) | `m5.csv` |
| Milestone 6 golden questions (graded, run before commit 0a74027) | `m6_golden.csv` |
| Q05 re-run ×3 after the fix (graded) | `m6_rerun_20261210T180700Z.csv`, `…180716Z.csv`, `…180734Z.csv` |
| Agent tasks, 5 × 2 runs, first run | `m6.csv` |
| Agent tasks, 5 × 2 runs, after the fixes | `m6_rerun_20261210T180855Z.csv` |

**Grading note.** I graded the Milestone 6 golden questions more strictly than in Milestone 5. When the answer's record count doesn't match the reference query's row count, I now give **partial** even if the chatbot's behavior is unchanged. That is why Q07 and Q08 moved from correct to partial: they made the same tool calls as in Milestone 5, and only the data changed (40 → 41 and 132 → 131 records). I keep this stricter standard from now on.

## Milestone 5 vs. now

| Metric | Milestone 5 | Now (golden run) | Now (with Q05 fix, 0a74027) |
|---|---|---|---|
| Golden-question accuracy (12 answerable, partial = ½) | 91.7% (11 / 12) | **83.3%** (10 / 12) | 91.7% (11 / 12) |
| Should-decline handling (5 questions) | 5 / 5 | 5 / 5 | 5 / 5 |
| Agent task success (5 tasks × 2 runs) | n/a (no agent) | 8 / 10 | **10 / 10** |
| Agent consistency (both runs of a task, same outcome) | n/a | 4 / 5 | **5 / 5** |
| Average cost per golden question | $0.0019 | $0.0015 | $0.0012 |
| Average cost per agent run | n/a | $0.0024 | $0.0018 |
| Golden response time: median / maximum | 4.8 s / 13.6 s (Q05) | 5.6 s / 9.6 s (Q05) | 5.6 s / 8.6 s (Q05) |
| Agent run time: median / maximum | n/a | 13.9 s / 25.7 s (T3) | 9.9 s / 14.1 s (T4) |

The "with Q05 fix" column re-runs only Q05, three times. The other 16 golden answers are the graded `m6_golden.csv` answers. That is fair, because the fix touches only how tool arguments arrive, but it is not a full re-run.

## What changed, and which commit caused it

- **Golden accuracy fell from 91.7% to 83.3%, then returned to 91.7%.**
  - **The fall comes from my stricter grading, not a code change.** Q07 and Q08 went from correct to partial while behaving exactly as in Milestone 5. I felt this was a necessary change as I feel like the data delivered by the agent should be identical to the data delivered by a reference query, along with notable insights only an agent would be able to offer.
  - **The return is commit 0a74027 (strict tool use off).** It fixed Q05, which was graded wrong in both milestones; all three re-runs are graded correct. Under the old standard, accuracy would now be 100% (12 / 12).
- **Agent success rose from 8/10 to 10/10, and consistency from 4/5 to 5/5.** Task T3 ("bids that accept any manufacturer") failed both of its first runs, one by looping and one by proposing filings that didn't match the focus.
  - **Commit 4fb42b4** moved `near_alva` first in `find_open_bids`, and T3 passed 2/2.
  - **Commit 0a74027** then removed the underlying cause, and all 5 tasks passed both runs.
- **The agent's "Kansas only" decline (T2) came from commit 6a8c5d2,** which added `near_alva` to `find_open_bids`, as described in `docs/agent_traces.md`. Before it, the agent proposed Kansas schools 2.5 to 5 hours away (run 4). After it, T2 declined in 4 of 4 runs.
- **Cost per golden question fell from $0.0019 to $0.0012.** Most of the saving is Q05:
  - $0.0145 in Milestone 5 (139,608 input tokens, before the Milestone 5 guard, commit 27c2d96)
  - $0.0066 in this run (62,809 tokens: the guard stopped re-runs, but the model still asked 6 times)
  - $0.0018 after 0a74027 (9,559 tokens, 2 steps)
- **Cost per agent run fell from $0.0024 to $0.0018** with 0a74027, because T3 stopped burning 8 model calls.
- **One number got worse: the median golden response time, from 4.8 s to 5.6 s.**
  - **No commit explains it.** Only Q05's tool calls changed between the milestones, and Q05 is the slowest question, not the median one.
  - **The likely causes are run-to-run API latency and slightly longer tool descriptions.** The descriptions grew when `near_alva` was added in 6a8c5d2, which adds input tokens to every call.
  - I can't separate those two with one run each, so I report it as a regression of about 0.8 s with an unconfirmed cause. The maximum improved, from 13.6 s to 8.6 s.

## Failures in this run and their causes

| Failure | Grade or result | Cause | What happened |
|---|---|---|---|
| Q05 (golden) | wrong | **Bad parameters** | It asked for `search_filings(months=12)` six times. `near_alva` never arrived, and the 6-step limit ended the turn. |
| T3 run 14 (agent) | stopped_steps | **Bad parameters** | `no_preference_only` never arrived with `near_alva`, so it looped on the same call until the 8-step limit. |
| T3 run 15 (agent) | wrong outcome | **Bad parameters** (then should have declined) | Same dropped parameter. After 8 calls it proposed 3 filings with no "No Preference" request instead of declining. It said so itself: "I could not run the 'No Preference' filter because of repeated tool errors." |
| Q08 (golden) | partial | **Bad parameters** | The tool's default 12-month window (131 applications) was used for a question with no time limit. The reference counts applicants across all time (89 rows; 156 applications over 24 months). |
| Q07 (golden) | partial | **Wrong tool** (closest available) | No tool lists individual request lines. The answer is application-level (41 applications, which matches the reference's distinct applications), while the reference lists 140 request lines. |

**Most common cause: bad parameters (4 of 5 failures).** In three of them, a parameter the model meant to send never reached the tool. The traces show why: with `"strict": true`, the API wrote tool arguments **in schema order**. If the model started with a later parameter, an earlier one it intended could no longer be written, and it was silently dropped. Reordering the schema (4fb42b4) helped only when the model happened to start with the first parameter. In Q05, `near_alva` was already first and was still dropped.

**The fix (commit 0a74027): strict tool use is off for all six tools.** This loses no safety. Every tool checks its own inputs in code and rejects invalid ones with an error the model can read, which `scripts/check_tools.py` Part 2 confirms for 14 bad inputs after the change. `save_proposal` keeps its full evidence check. I also changed the repeated-call reply (4fb42b4) to show the exact arguments received, so a model whose arguments were altered can see it.

### Before and after

| | Before | After (0a74027) |
|---|---|---|
| Q05 tool calls | `search_filings({"months": 12, "without_consultant": false})` × 6 (5 refused as repeats) | `search_filings({"near_alva": true, "months": 12})` × 1, in all 3 re-runs |
| Q05 result | "too many steps", graded **wrong** | 22 of 22 filings (reference: 22), graded **correct** 3 / 3 |
| Q05 input tokens / cost / time | 62,809 / $0.0066 / 9.6 s | 9,559 / $0.0018 average / 6.2–8.6 s |
| T3 runs | stopped_steps; completed with 3 out-of-scope proposals (8 calls each) | declined 2 / 2 (2–3 calls), with `find_open_bids({"near_alva": true, "no_preference_only": true})` returning 0 rows (trace: `agent_run_24.json`) |
| All agent tasks | 8 / 10 success, 4 / 5 consistent | 10 / 10 success, 5 / 5 consistent |

## Not fixed yet

- **Q08 (bad parameters, the 12-month default).** A clearer `months` description ("leave out for the default 12 months; use 24 for 'ever' or no time limit") would probably fix it. I left it alone so this report shows one change for the main cause.
- **Q07 (no request-level tool).** It needs either a tool that lists request lines or a golden question reworded to count applications.
- **The golden questions as a whole.** They were not fully re-run after 0a74027. A full re-run is the next step before the final submission.
