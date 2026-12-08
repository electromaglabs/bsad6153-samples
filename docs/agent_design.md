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
| Cost per run | $0.05 | Checked after every model call; the run is saved as `stopped_cost` |
| Time per run | 60 seconds | Checked before every model call; the run is saved as `stopped_time` |
| Proposals per run | 3 | `save_proposal` refuses a fourth |
| Output tokens per call | 2,500 | Same cap as the Milestone 5 chatbot |

A run also ends normally (`completed`) when the model stops calling tools, or with status `declined` when it finds nothing worth proposing. Either way, the full trace is saved in `steps`.

## Tools
These are the five read-only Milestone 5 tools, unchanged: `get_data_freshness`, `find_open_bids`, `search_filings`, `get_equipment_demand` and `count_applications`. They connect as `app_reader`. The agent adds one new tool, `save_proposal(content, evidence)`, the only one that writes. It connects as `agent_writer` and can insert just three columns (`run_id`, `content`, `evidence`). Before it inserts anything, code checks that every application number in `evidence` exists in `applications` and was returned by a tool earlier in the same run. If any number fails the check, the proposal is rejected automatically and the rejection is logged in the trace.

## Should this be an agent?
It is a close call, and I chose an agent. The next step depends on what the agent finds. If the data is stale, the proposals should say so. If there are no open bids, the right move is to stop with nothing to propose. If there are open bids, the agent narrows to the ones near Alva or with a "No Preference" manufacturer, then compares what they ask for with overall equipment demand before choosing three. A user's focus ("Kansas only") also changes which tools are worth calling. The honest counter-argument is that a fixed pipeline could cover the common case: check freshness, run `find_open_bids` and `search_filings(near_alva=true)`, then make one LLM call to pick and explain three. That would be cheaper and more predictable. I keep the agent because the decline path and the user's focus would otherwise need hand-coded branches. The cost and step limits above keep the extra unpredictability bounded, and Part E measures whether it pays off.

## Proof: the database stops the agent (Part B)
*To be filled in with the commands and their output after the roles are created.*
