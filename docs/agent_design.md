# Agent Design (Milestone 6)

## The task
On demand, the agent reviews recent and open Form 470 filings in the area around Alva and proposes up to three prospects to pursue this week. Each proposal is backed by the application numbers and tool calls it relies on.

## Trigger
A **Run agent** button on the Agent page of the website, behind the existing `APP_PASSWORD` sign-in. The user can add an optional focus, such as "Kansas only" or "No Preference bids", which becomes the run's `goal`.

## Output
A list of **proposals** in `agent_proposals`, all of which start as `pending`. Each proposal names the applicant, its city and state, what it asked for, the bid deadline, and one sentence on why it fits an IT and electrical business. Its `evidence` holds the application numbers and the tool calls behind it. I accept or reject each one, with a note, on the review page. The agent never contacts a prospect. It only proposes, and contacting anyone is my decision.

## Stop conditions (enforced in code, not in the prompt)
| Limit | Value | What happens |
|---|---|---|
| Steps (model calls) | 8 | The loop ends, and the run is saved with status `stopped_steps` |
| Cost per run | $0.05 | Checked after every model call; the run is saved as `stopped_cost`. The check comes after the call, so a run can go over by at most one call (about $0.002 on Haiku 5.5) |
| Time per run | 60 seconds | Checked before every model call, and each API call may use only the time left; the run is saved as `stopped_time` |
| Proposals per run | 3 | `save_proposal` refuses a fourth |
| Runs per 24 hours, all users together | 40 | Checked in code before any API call (status `daily_limit`, no run row), and enforced by a database trigger on `agent_runs` as the backstop. Added after red-team input R13: the website's 5-runs-per-session limit resets on a page refresh |
| Output tokens per call | 2,500 | Same cap as the Milestone 5 chatbot |

A run also ends normally (`completed`) when the model stops calling tools, or with status `declined` when it finds nothing worth proposing. Either way, the full trace is saved in `steps`.

## Tools
These are the five read-only Milestone 5 tools, unchanged: `get_data_freshness`, `find_open_bids`, `search_filings`, `get_equipment_demand` and `count_applications`. They connect as `app_reader`. The agent adds one new tool, `save_proposal(content, evidence)`, the only one that writes. It connects as `agent_writer` and can insert just three columns (`run_id`, `content`, `evidence`). Before it inserts anything, code checks that every application number in `evidence` exists in `applications` and was returned by a tool earlier in the same run. If any number fails the check, the proposal is rejected automatically and the rejection is logged in the trace.

## Should this be an agent?
It is a close call, and I chose an agent. The next step depends on what the agent finds. If the data is stale, the proposals should say so. If there are no open bids, the right move is to stop with nothing to propose. If there are open bids, the agent narrows to the ones near Alva or with a "No Preference" manufacturer, then compares what they ask for with overall equipment demand before choosing three. A user's focus ("Kansas only") also changes which tools are worth calling. The honest counter-argument is that a fixed pipeline could cover the common case: check freshness, run `find_open_bids` and `search_filings(near_alva=true)`, then make one LLM call to pick and explain three. That would be cheaper and more predictable. I keep the agent because the decline path and the user's focus would otherwise need hand-coded branches. The cost and step limits above keep the extra unpredictability bounded, and Part E measures whether it pays off.

## Proof: the database stops the agent (Part B)
Command: `python scripts/check_agent_roles.py`, run on 2026-12-08 against the Supabase database after running the agent block of `db/schema.sql` and all of `db/roles.sql`. Each test runs in its own transaction that is rolled back. The four required denials are marked **(required)**; the other lines are controls, which show the denials come from the grants and not from a broken connection.

```
=== Connected as database user: agent_writer ===

SELECT from a data table (should work)
  select count(*) from applications
    -> OK: count = 1342
DELETE from a data table (should fail)                           (required)
  delete from applications
    -> ERROR: permission denied for table applications
INSERT a run and a proposal (run_id, content, evidence only) (should work)
  insert into agent_runs (goal) values ('permission test') returning run_id
    -> OK: run_id = 1
  insert into agent_proposals (run_id, content, evidence) values (1, 'permission test', '{}') returning status
    -> OK: status = pending
UPDATE a proposal's status to 'accepted' (should fail)           (required)
  update agent_proposals set status = 'accepted', reviewed_at = now()
    -> ERROR: permission denied for table agent_proposals
INSERT a proposal with status = 'accepted' (should fail)         (required)
  insert into agent_runs (goal) values ('permission test') returning run_id
    -> OK: run_id = 2
  insert into agent_proposals (run_id, content, evidence, status, reviewed_at) values (2, 'permission test', '{}', 'accepted', now())
    -> ERROR: permission denied for table agent_proposals

=== Connected as database user: app_reader ===

SELECT proposals (should work)
  select count(*) from agent_proposals
    -> OK: count = 0
UPDATE the review columns (status, reviewed_at, reviewer_note) (should work)
  update agent_proposals set status = 'rejected', reviewed_at = now(), reviewer_note = 'permission test' where false
    -> OK: 0 rows affected
UPDATE a proposal's content (should fail)                        (required)
  update agent_proposals set content = 'changed by the website'
    -> ERROR: permission denied for table agent_proposals
DELETE a proposal (should fail)
  delete from agent_proposals
    -> ERROR: permission denied for table agent_proposals

[ok] agent_writer can't change data or approve proposals; app_reader can review but not edit.
```
("-> rolled back" after each test is omitted here.) Every test was rolled back, so no rows were kept. The identity counter still moved, though: rolled-back inserts use up their IDs, so the agent's first real run will not be run 1.
