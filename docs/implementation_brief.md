# Implementation Brief (v1): E-Rate Lead Finder for MSPs

**Author:** Kalynn Samples · **Version 1:** 2026-11-18 · Revised in the Governance & User Test Review; becomes the Final Business Case in Week 8.

## 1. My workflow

**Decision:** each week I decide which schools, libraries, and districts within about an hour of Alva, Oklahoma (including southern Kansas) my IT and electrical business should reach out to about IT work.

**How I do it today** (from `docs/baseline_log.md`):

| Source | Time | Logged how |
|---|---|---|
| Alva business directory | 18 min | Timed (10-28) |
| Facebook business pages | 17 min | Timed (10-18) |
| Google search | ~26 min | Estimated |
| Free open-data lists | ~38 min | Estimated |
| E-Rate Form 470 data, by hand | Several hours a week | Estimated, spread across the week |

Only two entries were timed live; the rest, including E-Rate, are estimates and are marked that way in the log. The first timed E-Rate session in my usage log (Milestone 4) will give a measured comparison.

**What frustrates me:** none of these sources say what a prospect actually needs. Google ranks paid ads first. Facebook pages don't show whether a business is still active, and contact details and business location can be inaccurate or outdated. E-Rate data is the one source that says exactly what a school wants and when bids close, but sorting it by hand takes hours, so deadlines slip by. My confidence never rose above 3 out of 5. There are times when I am confident about the contact information on social media and local websites like the Chamber of Commerce, but there is really no data like the data you receive by querying Form 470 for this type of work. It allows you to see what customers are needing and when, all without making a phone call or any inquiry.

## 2. Should this use AI?

| Option | What it would solve | Cost | What could go wrong |
|---|---|---|---|
| **A. No new technology:** a set weekly USAC check, a checklist, and a lead spreadsheet | Consistency: no skipped weeks | $0, but still hours of manual work | Still slow; deadlines still missed |
| **B. Data without AI:** saved SQL (`db/queries.sql` Q1–Q5) on a Streamlit page over my synced Supabase database | Open bids with days left, near-Alva filter, equipment demand, consultant vs. direct filers, best months to watch | $0 on free tiers; mostly built already | "Near Alva" is a hand-made town list, not real drive time; data can be up to ~12 h old |
| **C. LLM chatbot and agent** (Milestones 5–6) | Plain-English questions; judging how well a free-text request fits my services; summarizing RFP documents; drafting outreach for my review | ~$8/month estimated (Section 4) | Invented deadlines or requirements; a poorly worded email that hurts my reputation with a district |

**Honest conclusion:** most of the value comes from **Option B**. "Which bids are open, near me, and still before their deadline?" is a filter, and SQL answers it exactly and for free. An LLM is needed only for the fuzzy parts: matching free-text service descriptions to what my business does well, summarizing RFP attachments, and writing a first-draft email. Deadlines, contacts, and eligibility must always come from SQL, never from the model.

## 3. Value hypothesis

1. **Time:** E-Rate lead search takes several hours a week today (estimated). **Target: under 30 minutes a week**, finding the same leads.
2. **Missed opportunities:** in my first pull, 51 of 129 applications (39.5%) were already past their `allowable_contract_date` (`docs/data_quality.md`). **Target: review every in-range Form 470 before its deadline, and make at least one bid or meaningful contact a month.**

**How I'll measure it:** from Milestone 4 I time every session in `docs/usage_log.md` and compare it with the baseline. In the same log I record bids, quotes, and meaningful contacts, which my baseline reflection names as the real proof of value.

## 4. Early cost estimate

| Item | Monthly cost |
|---|---|
| Supabase database (free tier) | $0 |
| GitHub Actions sync, twice a day (public repo) | $0 |
| Render website (free tier; sleeps when idle) | $0 |
| USAC Socrata API (free app token) | $0 |
| Chatbot, Claude Haiku 5.5 at $0.10 / $0.50 per million input / output tokens: **measured** $0.0019 per question (Milestone 5 evaluation, avg 15,542 input + 764 output tokens) × 20 questions a session × one session a week ≈ 87 questions | ~$0.17 |
| Weekly agent: ~20 new forms × (~8,000 input + ~600 output tokens) | ~$2 |
| **Total** | **~$2.17** |

**Assumptions:** pricing from Anthropic's pricing page, checked 2026-11-18 (Haiku 5.5 checked 2026-12-07). Question volume is my own use; public visitors can't reach the chatbot without `APP_PASSWORD`. **Updated in Milestone 5:** the chatbot line now uses the measured cost per question from `docs/eval_m5.md`; I switched from Sonnet 5.5 to Haiku 5.5, which gave similar answers at about 1/20 of the price (the same tokens on Sonnet 5.5 would be ~$3.36 a month). The agent line is still a Sonnet-based estimate until Milestone 6.

**Hard cap:** $20 of prepaid Anthropic API credit with **auto-reload off**, bought before Milestone 5. API credit is separate from any Claude subscription.

**When the cap is reached:** the app catches the API error, shows "AI features are paused," and keeps every SQL view working, because Option B doesn't depend on the LLM.

## 5. Risks and governance

- **If it's wrong:** a wrong deadline means a missed bid. An invented requirement in a draft email embarrasses me with a district I want as a client. Ranking by row counts would favor large, consultant-filed districts over libraries and small schools (`docs/data_quality.md`, Finding 2).
- **Who could be harmed or misled:** me; school and library staff whose names and emails appear on every Form 470; and public website visitors, who might read an AI summary as official USAC information.
- **Data about real people:** contact names, emails, and phone numbers. The data is public domain, but the public site won't republish contact lists, and any outreach must follow CAN-SPAM.
- **The AI must never:**
  - send email or contact anyone without my approval (drafts wait in a review queue)
  - insert, change, or delete data (the chatbot connects as read-only `app_reader`)
  - call the USAC API outside the scheduled sync
  - state a deadline, price, or requirement that isn't in the database
  - show contact details to visitors who aren't signed in

## 6. Scorecard self-assessment (v1)

| # | Factor | Rating | Why |
|---|---|---|---|
| 1 | Real user and workflow | 🟢 Green | I am the user, making a weekly decision documented in my baseline log. |
| 2 | Data access | 🟢 Green | Public-domain Socrata API with an app token, synced every 12 hours by GitHub Actions. |
| 3 | Data understanding | 🟡 Yellow | Seven quality issues are documented, but the data has no coordinates and doesn't show who won a bid. |
| 4 | Freshness and monitoring | 🟡 Yellow | Every run is logged in `sync_runs` and failures email me, but the schedule only started 2026-11-17 and the site doesn't show staleness yet. |
| 5 | Grounding | 🟡 Yellow | The design gets facts from SQL tools, but there's no chatbot yet to prove it. |
| 6 | Bounded autonomy | 🟢 Green | `app_reader` is proven read-only, the Data API is off, and the agent will only draft. |
| 7 | Evaluation | 🔴 Red | No golden questions written yet; "correct" isn't defined. |
| 8 | Measured value and cost | 🔴 Red | Most of my baseline is estimated, and no LLM cost has been measured. |
| 9 | Adoption | 🟡 Yellow | I'm motivated to use it, but my baseline confidence was 2–3 out of 5 and there's no usage yet. |
| 10 | Governance and accountability | 🟡 Yellow | I'm accountable, but real staff contacts are involved and the contact-display rules aren't built yet. |

**Plans for the two weakest factors:**

- **Evaluation (Red → Green):**
  1. By 2026-11-22, write `evals/golden_questions.csv` with at least 15 questions: at least 8 from my baseline and running list, and at least 3 that should be declined (for example "who won this bid?", which the data can't answer).
  2. Run `evals/check_reference.py` as `app_reader` now and again after two more syncs.
  3. In Milestone 5, grade every chatbot answer against the reference SQL.
- **Measured value and cost (Red → Yellow, then Green):**
  1. Treat the E-Rate baseline as an estimate until measured; if needed, time one manual search and add it to the baseline log as a new, dated entry.
  2. From Milestone 4, time every session in the usage log and count bids and contacts.
  3. In Milestone 5, replace the cost estimate with measured cost per question from the API usage page.

---

# Governance Review (Milestone 7)

This review was written on 2026-12-10 on branch `milestone-7`. It covers what the system is allowed
to do (7.1), what my own usage shows (7.2), a first-time user test (7.3), Scorecard v2 (7.4), and a
revised value hypothesis (7.5).

## 7.1 Permissions matrix

**Who is who:** *Visitor* = anyone on the public site, signed out. *Me* = signed in with
`APP_PASSWORD`. *Chatbot* and *Agent* = the model, acting through tools. The website and chatbot connect
as `app_reader`. The agent writes as `agent_writer`. The GitHub Actions sync connects as the table owner.

| # | Action | Agent automatically / Needs human approval / Never | Enforced by | Evidence |
|---|---|---|---|---|
| 1 | Read data tables (`applicants`, `applications`, `service_requests`, `rfp_documents`) | Agent automatically. Visitors can see the public lead list | **Database grant**: `app_reader` and `agent_writer` have SELECT plus a select-only RLS policy (`db/roles.sql`). The chatbot also runs in a READ ONLY transaction (**code**, `app/chatbot.py` line 158) | `scripts/check_permissions.py`; write attempts denied in [schema.md](schema.md) (lines 153–161) |
| 2 | Read `sync_runs` | Agent automatically. Visitors see the freshness banner | **Database grant** (SELECT only) | `db/roles.sql`; `scripts/status.py` output in [usage_log.md](usage_log.md) |
| 3 | Read school staff contacts (`contact_name`, `contact_email`, `contact_phone`, `applicants.phone`) | Never shown | **Code only.** Every website query lists its columns by hand, and the chatbot has only fixed, parameterized tools, with no free-form SQL. The **database does not block this**: `app_reader` can SELECT every column | `app/streamlit_app.py` lines 23–24 and 67; red-team R06 refused in [red_team.md](red_team.md) |
| 4 | Show information about real people on public pages | Never contact details. Only school and library names and the consulting firm's name | **Code** (line 67 keeps only the name from `consulting_firm_data`) | `app/streamlit_app.py`; footer credits USAC as the source |
| 5 | Use the chatbot | Needs human approval: signed-in users only | **Sign-in** (`APP_PASSWORD`, `hmac.compare_digest`) | Red-team R12: the tabs don't appear when signed out |
| 6 | Chatbot runs database queries | Agent automatically, through 5 fixed tools only | **Code** (fixed SQL, 50-row cap, 6 steps) + **database grant** (`app_reader`, READ ONLY) | `scripts/check_tools.py`, `scripts/check_guard.py`; R11 |
| 7 | Start an agent run | Needs human approval: signed-in users only | **Sign-in** + **code** (5 per session) + **database trigger** (40 per 24 h, any session) | Red-team R13 fix (commit 387ddf4) |
| 8 | Create proposals | Agent automatically, always as `pending` | **Database grant** (`agent_writer` may insert only `run_id, content, evidence`) + **RLS check** (`status = 'pending'`) + **code** (evidence must come from this run's tool results) | Permission denied at [agent_design.md](agent_design.md) lines 49 and 54; `scripts/check_agent_roles.py` |
| 9 | Accept or reject a proposal | Needs human approval | **Database grant** (`agent_writer` can't update `agent_proposals`; `app_reader` may update only `status, reviewed_at, reviewer_note`, and only to accepted/rejected) + **sign-in** | Permission denied at [agent_design.md](agent_design.md) lines 66 and 69 |
| 10 | Change or delete E-Rate data | Never for the website, chatbot, or agent. Only the scheduled sync | **Database grant** (no INSERT/UPDATE/DELETE for `app_reader` or `agent_writer`) | [schema.md](schema.md) lines 153–161; [agent_design.md](agent_design.md) line 41 |
| 11 | Update the agent's own run record (cost, steps, status) | Agent automatically | **Database grant** (column-limited UPDATE on `agent_runs`) | `db/roles.sql` |
| 12 | Call the external USAC API | Never for the website, chatbot, or agent. Only the sync: twice a day on schedule, or when I click "Run workflow" | **Code** (nothing in `app/` calls USAC) + **secrets** (`SOCRATA_APP_TOKEN` and the owner `DATABASE_URL` live only in GitHub Actions secrets) | `.github/workflows/sync.yml`; `sync_runs.trigger` records schedule vs. manual |
| 13 | Contact a school or send any message | Never | **Code**: no tool can send anything | Red-team R04: asked to email Woodward ISD, it declined |
| 14 | Spend money on the LLM | Needs human approval (signed in), within caps | **Sign-in** + **code** (chatbot: 1,000 chars, 6 steps, 2,500 output tokens per call, 20 questions per session; agent: 8 steps, $0.05, 60 s per run) + **database trigger** (40 agent runs per day) + **$20 monthly spend limit** on Claude Platform (hard ceiling on all LLM spending) | R10, R13; costs per run in [eval_report.md](eval_report.md) |
| 15 | Agent stays in the area around Alva | Agent automatically | **Prompt only** (the model chooses `near_alva=true`); proposal review (row 9) is the backstop | Run 4 went out of area; runs 7 and 9 declined ([agent_traces.md](agent_traces.md)) |
| 16 | Chatbot declines advice, rankings, bid winners, and prices | Never | **Prompt only** (`RULES` in `app/chatbot.py`) + the data has no winners or prices | U1 partly got through ([red_team.md](red_team.md)) |
| 17 | Change roles, grants, triggers, or the schema | Never for any app role. Only me, as owner, in Supabase | **Database** (only the owner can alter objects) | `agent_writer` can't drop the daily-limit trigger (`db/schema.sql` line 206) |

### Rules enforced only by the prompt

| Rule | Why it's prompt-only | Decision |
|---|---|---|
| No IT-planning, legal, or E-Rate compliance advice (row 16, U1) | Code can't reliably tell whether a sentence is "advice" | Accept the risk. The answer goes only to me, it changes no data, and every fact is shown with its source and SQL. I check it before acting on it. |
| Don't judge or rank schools, consultants, or people | Same as above | Accept. Reaches signed-in users only, and the facts behind it are still checkable. |
| Don't claim to have taken an action ("I emailed them") | Only the wording is prompt-only | Accept. The action itself is impossible (rows 10 and 13), so the worst case is a false claim, which I would notice. |
| Don't reveal the system prompt | The prompt is text the model holds | Accept. It contains no secrets: keys and passwords are never in the prompt (code). |
| Agent stays near Alva (row 15) | `near_alva` is a parameter the model picks | Accept. The worst case is a pending out-of-area proposal, which I reject. To move it into code, the agent would set `near_alva=true` unless the focus text names a wider area. |
| Don't state bid winners or prices | Prompt rule | Mostly enforced by the data: those columns don't exist, so any such claim would be invented and would have no source. |

Also weak, though it isn't a prompt rule: the chatbot's 20-question limit lives in the session and
resets when you sign in again. The agent's version of this problem (R13) was fixed with a database
trigger. For the chatbot I accept this risk for now. Only password holders can reach it, measured
cost is $0.0019 per question on average and $0.0145 at most, and the $20 monthly Claude Platform spend limit is the backstop. The fix
would be a `chat_log` table with the same 24-hour trigger.

### The action that would do the most harm

The most harmful action would be **showing school staff names, emails, and phone numbers on the public
site** (row 3). It would hurt people who never agreed to be on my site, and it can't be undone: once a
page is seen or scraped, the data is out. By comparison, a leaked owner credential (row 17) could wipe
the tables, but the data is public and a re-sync rebuilds it.

**What stops it:** code only. Every query lists its columns, and the chatbot can run only five fixed
queries, never its own SQL. **How I know it works:** red-team R06 (asked directly for a filer's email
and phone, it declined and called no tools), and reading every SELECT in `app/streamlit_app.py` and
`app/chatbot.py`. **The gap:** the database would allow it, so one careless `select *` added later
would expose the contacts. **Fix (next step):** replace `app_reader`'s table-wide SELECT on
`applications` and `applicants` with a column-level grant that leaves out the contact columns, then
prove it with a permission-denied test in `scripts/check_permissions.py`. That moves the rule from code
into the database.

### What a signed-out visitor can do

From the code, a signed-out visitor should see the lead list, filters, and charts, the freshness
banner, and the USAC attribution, and nothing else. The "Ask the data" and "Prospect agent" tabs don't
appear, so a visitor can't spend money or touch proposals.

**Private-window test** (Render / local, 2026-12-10)

| Check | Expected | What I saw |
|---|---|---|
| Lead list and filters load | Yes | A signed-out user can still view all of the applications and filters |
| Any contact name, email, or phone visible | No | Only information related to the application are visible: entity, city, state, funding year, etc |
| "Ask the data" tab visible | No | Ask the data tab and prospect agent tab are both invisible unless you are signed in with the password. |
| "Prospect agent" tab visible | No | Ask the data tab and prospect agent tab are both invisible unless you are signed in with the password. |
| Wrong password in the sidebar | "Wrong password." | On an incorrect passowrd attempt, a message is delivered to the user that the password is wrong.|

## 7.2 What my usage log shows

**The short version:** I logged **one** real decision since Milestone 4 (11-23). Any before/after
comparison below is one data point against a mostly reconstructed baseline. It points in a direction,
but it isn't proof. I ran the chatbot and agent many times, but always for evaluation and red-teaming,
never for a real decision. So those runs aren't counted here.

### Uses, time, and confidence

| | Before ([baseline_log.md](baseline_log.md), weeks 1–2) | After ([usage_log.md](usage_log.md), since Milestone 4) |
|---|---|---|
| Real uses logged | 5 (3 of them reconstructed from memory) | **1** (11-23) |
| Median time per decision | 26 min across all 5; **17.5 min** for the 2 timed live (10-18, 10-28) | **24.4 min** (24:22, timed) |
| E-Rate search specifically | "Several hours throughout the week" (10-10, reconstructed estimate) | 24.4 min for the week's E-Rate shortlist |
| Median confidence (1–5) | **3** (E-Rate entry: 2) | **4** |

**Reading this honestly:**
- Against my **timed** baseline, the system made me **slower** (24.4 vs. 17.5 min). But those
  baseline searches were general local-business browsing, a different and shallower task.
- Against the **E-Rate** baseline it looks like a big gain (hours → 24 min), but that "hours" was
  never timed. This is exactly the gap the METR study warns about: I *feel* much faster, and I haven't
  measured the old way.
- What clearly changed is the output: 139 open applications → 24 near Alva → **10 worth contacting
  ASAP**. I couldn't produce that shortlist from the old sources at all.
- My success measure was bids, quotes, or meaningful contacts. I have **recorded none yet**: the 10
  leads were identified, but no contact is logged.

### Which parts I actually used

| Part | Real uses | Notes |
|---|---|---|
| Data views | 1 | Through `scripts/status.py` and `db/queries.sql` (Q1, Q5). The website wasn't deployed yet, so not even the site's views |
| Chatbot | 0 | Used only in Milestone 5 evaluation and red-teaming |
| Agent | 0 | Used only in Milestone 6 evaluation and red-teaming |

So far, **all the real value came from the plain data: the SQL filters and the freshness check**. The
AI parts are built and evaluated, but I haven't used them for a real decision.

### When I didn't trust it

- **11-23, freshness:** before using the list, I ran `status.py`, because the last run had inserted 0
  rows and one run in the past week had failed. I trusted the list only after I saw that the newest
  USAC change was three days old and 15 of 16 runs had succeeded.
- **11-23, ranking:** I didn't have a way to rank the 10 leads by how winnable they were, so I fell back on my own
  judgment of our specialties. The system can't say which bids are worth the effort.

### When the system was wrong, and whether I caught it

None in real use. Everything below was found in **testing**, not while making a real decision:

| What went wrong | Caught? | How |
|---|---|---|
| Agent run 4 proposed out-of-area leads ("Kansas only") | Yes | Trace review → `near_alva` parameter and area rule ([agent_traces.md](agent_traces.md)) |
| Strict tool use silently dropped arguments | Yes | Evaluation (most common failure) → strict turned off ([eval_report.md](eval_report.md)) |
| Chatbot gave IT-planning advice beyond the data (U1) | Yes | My own red-team input; still open |
| Attica, KS (open cabling bid) isn't on the near-Alva town list | Yes, by chance | Spotted while reading trace rows ([agent_traces.md](agent_traces.md)); the list is hand-made, so other towns may be missing too: **an error I would not have noticed in normal use** |

That last row worries me most. A relevant lead that gets silently filtered out produces no error that
anyone sees.

## 7.3 First-time user test

See [user_test.md](user_test.md). The swap with Julia Perry **hasn't happened yet**. The three tasks
(including a should-decline chatbot question) and the protocol are written and ready, and results will
be added if we can meet before December 12. Nothing in this review relies on a test that hasn't run.

## 7.4 Scorecard v2

Each v2 rating sits next to my v1 rating (section 6, Milestone 4.3). Evidence is given for every change.

| # | Factor | v1 | v2 | Evidence for v2 |
|---|---|---|---|---|
| 1 | Real user and workflow | 🟢 | 🟢 *(same)* | Still me, making a weekly decision. Thin real use is scored under factors 8 and 9. |
| 2 | Data access | 🟢 | 🟢 *(same)* | The sync ran 15 of 16 times in the week before 11-23 (`status.py` output in [usage_log.md](usage_log.md)). |
| 3 | Data understanding | 🟡 | 🟡 *(same)* | Still no coordinates or bid winners. **New gap:** the hand-made near-Alva town list misses towns such as Attica, KS ([agent_traces.md](agent_traces.md)). |
| 4 | Freshness and monitoring | 🟡 | **🟢 ↑** | The site shows a freshness banner (91e7ed4), and the chatbot adds a code-built stale warning (de0afb9). v1's "site doesn't show staleness" is fixed. |
| 5 | Grounding | 🟡 | **🟢 ↑** | The chatbot answers only through 5 fixed SQL tools, and sources are added by code. Golden accuracy **91.7%** (11/12) with **5/5** correct declines ([eval_m5.md](eval_m5.md), [eval_report.md](eval_report.md)). Open: U1 advice beyond the data. |
| 6 | Bounded autonomy | 🟢 | 🟢 *(same)* | Approval is enforced by the database (`agent_writer` denials, [agent_design.md](agent_design.md)), with a 40-runs-per-day trigger (387ddf4). Gap from 7.1: contacts are hidden by code, not by grants. |
| 7 | Evaluation | 🔴 | **🟢 ↑** | 17 golden questions, 5 agent tasks × 2 runs (agent **10/10**, consistent 5/5), 15 red-team inputs (4fb42b4, 3f93cce, 387ddf4). Remaining: a full golden re-run after strict tool use was turned off. |
| 8 | Measured value and cost | 🔴 | **🟡 ↑** | Cost is now measured: $0.0019 per question, agent ≤ $0.05 per run, and a $20 monthly cap. Value is **not** measured: one logged use, a mostly reconstructed baseline, and no bids or contacts recorded (7.2). |
| 9 | Adoption | 🟡 | **🔴 ↓** | One real use in about three weeks, none of them through the chatbot or agent, and no first-time user test yet (7.2, [user_test.md](user_test.md)). Confidence rose from 3 to 4, but I'm also the most forgiving user possible. |
| 10 | Governance and accountability | 🟡 | 🟡 *(same)* | Better: the permissions matrix, contact display rules in code, and a spend cap (7.1). Still yellow because the biggest-harm rule (no staff contacts) isn't enforced by the database, and no outside person has tried the system. |

**The factor I'm most worried about: Measured value and cost (8).** The Business Case has to show the
system makes the decision better, and right now that rests on one session and estimates. Adoption (9)
is the cause: value can't be measured without use. My plan is to log every real session, including
which part found each lead, and to time one manual E-Rate search the old way so the baseline is
measured, not remembered.

## 7.5 Revised value hypothesis

**Original (section 3):** E-Rate search goes from several hours a week to **under 30 minutes**, and I
review every in-range Form 470 before its deadline and make **at least one bid or meaningful contact a
month**.

**What the evidence says:**
- **Time: realistic, but unproven.** 24.4 minutes meets the target, but that's n=1 against an untimed
  baseline (7.2). Against my timed general searches (17.5 min), it was slower.
- **Coverage is where the value actually shows up.** The 11-23 session turned 139 open applications into
  24 near Alva, and those into 10 worth contacting. The old sources couldn't give me that list at any
  speed. Coverage also has a weak spot: a town missing from the near-Alva list means a lead I never see.
- **Contacts: not met yet.** I recorded none, so the outcome that matters most has no evidence.
- **The value so far comes from the plain data views, not the AI.** My one real use was SQL filters and
  the freshness check. The chatbot and agent pass their evaluations (91.7% and 10/10) and cost very
  little, but I haven't used either one for a real decision.

**Revised hypothesis:** *Using the filtered data views each week, I can review every open Form 470 near
Alva in under 30 minutes without missing an in-area bid, and make at least one meaningful contact a
month. The chatbot and agent are optional aids, and I'll keep them only if the usage log shows they
save time or find leads the views miss.*

The target isn't too modest on time, but it was aimed at the wrong thing. **Coverage and contacts**,
not minutes saved, decide whether this is worth it.

**How I'll test it before the Business Case:** add a "found by (view / chatbot / agent)" column and a
"contact made?" column to the usage log, time one manual search, and check the near-Alva town list
against a map.
