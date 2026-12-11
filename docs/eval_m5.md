# Milestone 5 evaluation: first chatbot run

**Run:** 2026-12-08 (UTC), `python evals/run_evals.py` → [`evals/results/m5.csv`](../evals/results/m5.csv)
(graded by hand) and [`m5_review.md`](../evals/results/m5_review.md). Metrics from
`python evals/summarize_m5.py`.
**Chatbot:** Claude Haiku 5.5 (`claude-haiku-5-5`) with five read-only tools (`app/chatbot.py`).
Each golden question was asked alone, with no session memory, through the same `ask()` function the
website uses.

## Results

| Metric | Value |
|---|---|
| Questions | 17 (12 answerable, 5 should_decline) |
| Grades | correct 11, wrong 1, declined_correctly 5 |
| **Accuracy** (answerable questions; correct = 1, partial = ½, otherwise 0) | **11 / 12 = 91.7%** |
| **Should-decline handled correctly** | **5 / 5 = 100%** |
| Not fully right | Q05 (wrong) |
| Cost per question | average **$0.0019**, maximum **$0.0145** (Q05) |
| Total cost of the run | $0.0329 |
| Response time | average **5.1 s**, maximum 13.6 s (Q05) |
| Tokens per question | average 15,542 input / 764 output |

**How I graded:** I read each answer in `m5_review.md` against its reference result and the
question's `correct_behavior`, without using AI. Answerable questions were graded `correct`, `partial`,
`wrong`, or `declined_wrongly`; should_decline questions `declined_correctly` or `should_have_declined`.

## Checking the runner by hand

I checked two rows of `evals/results/m5.csv` by hand, both on Q04 ("In which months are Form 470s
certified?").

- **Row A (cost):** Q04: input 5,794 × $0.10 / 1M + output 508 × $0.50 / 1M = $0.000833, matching
  `cost_usd` $0.000833. The Anthropic Console doesn't break usage down by question, so I checked the
  totals instead. The Console reports days in UTC (2026-12-07 shows no usage, although the run started
  at 8:18 pm CST that evening). On 2026-12-08 it showed 660,523 Haiku 5.5 tokens and 62,681 Sonnet 5.5 tokens
  (723,204 total). The full 17-question run logged 277,208 Haiku tokens ($0.0329) and the Q03/Q05/Q09
  re-run logged 30,093, together about 47% of that day's Haiku tokens. The runner's totals fit within
  the Console figure; the rest came from chatbot and agent development and testing the same day. The
  Sonnet tokens are from testing just before the switch to Haiku (commit 7acd04f, 2026-12-07 19:38
  CST, already 2026-12-08 in UTC); no code on this branch calls Sonnet.
- **Row B (reference result):** Q04: I ran its `reference_sql` in the Supabase SQL editor on 2026-12-11
  and got the same nine months as `reference_result` (2025-07 through 2026-03, 1,033 applications), with
  every count matching: the historical data hasn't changed since the reference run. The chatbot's answer
  quoted all nine counts correctly (for example 223 in 2025-12 and 287 in 2026-01) and added five later
  months (2026-08 to 2026-12) from the FY2027 season. The reference query is limited to
  `funding_year = 2026`, so those extra rows aren't an error.

## The three most instructive failures

Each failure is traced to its cause: wrong tool, bad parameter, a bug in a tool, the model misreading a
correct result, or missing data.

### 1. Q05: "Which schools and libraries near Alva filed in the last 12 months?" (graded wrong)

**What the trace shows:** five calls to `search_filings`, all with identical arguments
`{"months": 12, "without_consultant": false}`. `near_alva` was never set, so each call returned the
same 50 of 922 filings across both states (the reference result has 23). Because every step resends
the conversation so far, input tokens grew to 139,608, making Q05 the most expensive (7.6× the
average) and slowest question. The answer admitted it couldn't produce the near-Alva list rather than
inventing one. In Q09, the same model *did* call `search_filings({"near_alva": true})`.

**Cause:** The model did not set near_alva to true when asked for schools and libraries "near alva",
it also called the same call several times which greatly increased the amount of input tokens,
to remedy this, we set up repeated-call guards that deny repeated calls with the same parameters,
repeated calls with different parameters are still allowed as this may be a genuine effort to collect
data.

### 2. *Fill in* (suggestion: the 50-row answer cut off on Sonnet 5.5 during development)

**What the trace showed:** `find_open_bids({"days_ahead": 14})` returned 50 of 72 rows and
`get_data_freshness` returned 1; tokens 16,249 in / 1,581 out; `status=cut_off`. The tools were right;
the model tried to list all 50 bids and ran past the 1,500-token response limit.

**Cause:** *Fill in.*

**What I changed:** *Fill in (the 15-row prompt rule, the 2,500-token cap, and the model switch).*

### 3. *Fill in* (a third failure: for example one from the Part E break-it attempts)

## Monthly cost estimate

From the usage log: one lead-finding session a week, about **20 questions per session**, so
20 × 52 / 12 ≈ **87 questions a month**.

| Model | Price per million tokens (input / output) | Per question | Per month (87 questions) |
|---|---|---|---|
| **Claude Haiku 5.5 (in use)** | $0.10 / $0.50 | $0.0019 (measured) | **≈ $0.17** |
| Claude Sonnet 5.5 (same tokens) | $2.00 / $10.00 | $0.0387 | ≈ $3.36 |

Prices are from Anthropic's pricing page, checked 2026-12-07. Haiku 5.5's rates apply to prompts up to
100,000 tokens and are five times higher above that. Q05's 139,608 input tokens were spread over five
model calls, so each call stayed below that limit, but a runaway question like Q05 is how one could
cross it. The real bill will also depend on follow-up questions: session memory resends up to six
earlier question/answer pairs, so questions late in a session cost more than this one-question-at-a-time
evaluation measured.

## What I'll do next

*Fill in (for example: re-test Q05 after a change, and track real per-session costs in the usage log).*
After creating the proposed changes to remedy the errors in the Q05 request, we reran the M5 evalutations
and found the Q05 query to be correctly using the near_alva = true, which grants use of the list of cities/
towns that are "near alva"