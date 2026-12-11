# Business Case: E-Rate Lead Finder for MSPs

**Kalynn Samples - 2026-12-11**

## 1. Executive summary

Small IT providers miss E-Rate bids because sorting Form 470 filings by hand is slow. I built a website
over a twice-daily copy of USAC's Form 470 data, with filtered lead views, a chatbot, and an agent that
proposes prospects for me to accept or reject. In timed tests, the manual search took 27:18 and found no
usable lead; the website took 4:45–6:52 and found one or two, and the AI found no lead the data views missed. The
AI costs \$0.0012–\$0.0022 per use (about \$0.17 a month at an assumed weekly use) but misread which services schools wanted, and
no contact has been made yet. I recommend to keep piloting with the data views, the AI optional, until
the conditions in section 10 are met.

## 2. Problem and workflow

Each week I decide which schools and libraries within an hour of Alva, OK, to contact. Form 470 shows
what each wants and when bids close, but searching it by hand took 27:18 and returned 153 results,
some from same-name towns in other states. The brief's "several hours a week" was never timed.

## 3. "Should this use AI?" revisited

| Option | Real use, 2026-12-11 (`usage_log.md`) | Value |
|---|---|---|
| A. No new technology | Manual search: 27:18, 0 leads, confidence 3 | Baseline |
| B. Data without AI | Views + RFP links: 6:52 incl. reading 4 RFPs; 2 leads; confidence 4 | Every lead; the AI found none the views missed |
| C. Chatbot | 4:45, 2 leads; said all 4 bids wanted hardware *and* internet; Woodward's RFP and data (270006171) list only firewall and equipment | Wrong on service type; the 2 leads came from my earlier RFP reading |
| C. Agent | 6:30, \$0.0022 (run 71); 3 proposals, 2 internet-only, rejected via the RFPs | 2 of 3 off-target; plain-data RFP links caught it |

Tests 2–4 ran the same afternoon on the same 4 bids, so later tests benefited from earlier ones.

## 4. Measured results

| Evaluation (`eval_report.md`) | Milestone 5 | Milestone 6 |
|---|---|---|
| Golden accuracy (12) / declines (5) | 91.7% / 5 of 5 | 83.3%, then 91.7% after fix 0a74027 (Q05 re-run only) / 5 of 5 |
| Agent success / consistency | n/a | 8/10 and 4 of 5, then 10/10 and 5 of 5 after fixes |
| Cost per question / agent run | \$0.0019 / n/a | \$0.0015 / \$0.0024, then \$0.0012 / \$0.0018 |

| Value hypothesis target | Baseline | Result |
|---|---|---|
| Under 30 min a week | "hours" (estimate); 27:18 (timed) | **Met:** median 6:41, 4 sessions |
| Review every open Form 470 near Alva | 39.5% past deadline in first pull | **Partly:** 4 of 4 listed bids reviewed, but Attica, KS (open cabling bid, due 12-22) isn't on the town list |
| One bid or contact a month | none | **Not met:** 0 contacts, 2 planned |

**First-time user test:** not run; the swap with Julia Perry didn't fit before the deadline.

## 5. Measured cost

| Item | Cost |
|---|---|
| Per question / per agent run | \$0.0012–\$0.0019 average (max \$0.0145) / \$0.0018 eval, \$0.0022 real (run 71) |
| Monthly, assumed use (1 run + 20 questions a week) | 4.33 × (20 × \$0.0019 + \$0.0022) ≈ **\$0.17** |
| Monthly, 100 users | AI ≈ \$17 + Render Starter \$7 (no sleeping) + Supabase Pro \$25 (assumed, for backups and support) ≈ **\$49** (\$0.49 a user) |
| Fixed | Hosting, USAC API \$0 (free tiers); \$20 Anthropic limit; \$0.39 spent in December (Anthropic Console), mostly building and testing; my time, about 85 hours (estimate) |

The brief estimated **\$2.17 a month**; measured is **\$0.17**. The agent estimate assumed one call per
form for ~20 forms at Sonnet prices; the real agent filters with SQL first and used 3 Haiku steps.

## 6. Risks and monitoring

In the 17-action permissions matrix, writes and approvals are enforced by database grants and no tool
can contact anyone; hiding staff contacts, the most harmful rule, is code-only. Of 15 red-team inputs,
R13 was fixed and U1 (IT-planning advice) is open. Real use added misread service types and 64
duplicate pending proposals. **At scale:** staff could be harmed by leaked contacts or by many providers
contacting the same districts; providers by wasted bids; small schools by a town list that omits them.

| Would monitor | Threshold | Alert |
|---|---|---|
| Last successful sync | over 44 hours | Operator (me), GitHub email |
| Anthropic spend | 75% of \$20 limit | Operator |
| Proposals rejected | over 50% in 2 weeks | Operator |
| Same application pending twice | any | Operator |
| `app_reader` reads contact columns | permission test fails | Operator; block deploy |

## 7. Adoption plan

Other small rural IT providers bidding on E-Rate would need their own service area, a
hardware-vs-internet label from the data, no duplicate proposals, and a site that doesn't sleep. With
no first-time test, what stops a new user is unknown; from my use, likely repeated proposals and wrong
summaries. Rollout: meet section 10, test with Julia, then pilot with 3–5 providers for 4 weeks.

## 8. Measured verdict

**Real uses:** 4 timed sessions over 2 weekly decisions (11-23 and 12-11), against 1 timed manual
E-Rate search and 5 baseline entries (3 reconstructed). **Median time per decision:** 27:18 before,
**6:41** after. **Median confidence:** 3 before, **4** after. **Leads:** 0 before; 10 (11-23) and
2 (12-11) after. **Contacts:** **0**. It saved time and raised my confidence, but changed no decision:
no one has been contacted. I will definitely continue to use this tool as its database views alone
save me a lot of time in sifting through applications and RFP documents, but the chatbot and agent need
adjustments: each struggled in its real test to decipher if the application is asking for internet service
or hardware. Some applications request both at the same time, and that leads to agent confusion.
Perhaps, I need to reword the question, but I need to continue to investigate how to better distinguish
between hardware-only applications and ones that request internet service.

## 9. Scorecard, final

| # | Factor | 4.3 → 7.3 → Final | Evidence |
|---|---|---|---|
| 1 | Real user and workflow | 🟢 → 🟢 → 🟢 | Weekly decision; 4 timed sessions |
| 2 | Data access | 🟢 → 🟢 → 🟢 | Sync unchanged |
| 3 | Data understanding | 🟡 → 🟡 → 🟡 | Mixed hardware/internet bids; Attica missing |
| 4 | Freshness and monitoring | 🟡 → 🟢 → 🟢 | Banner and stale warning |
| 5 | Grounding | 🟡 → 🟢 → **🟡** | Sourced answers misread services (Woodward) |
| 6 | Bounded autonomy | 🟢 → 🟢 → 🟢 | Proposals stayed pending |
| 7 | Evaluation | 🔴 → 🟢 → **🟡** | Real use found 2 failures evals missed |
| 8 | Measured value and cost | 🔴 → 🟡 → 🟡 | Baseline timed, cost measured; 0 contacts |
| 9 | Adoption | 🟡 → 🔴 → 🔴 | No outside user |
| 10 | Governance | 🟡 → 🟡 → 🟡 | Contacts hidden by code only |

**Biggest change, grounding:** evaluations showed grounded answers; real use showed they can be misread.

## 10. Recommendation

Keep piloting. Use the data views now, including with my partners and employees in a closed signed-in
setting. Keep the chatbot and agent optional until (1) a code-built hardware-vs-internet label from
the service-request data fixes the misreads; (2) proposals are de-duplicated across runs; (3) a column
grant hides staff contacts; (4) one outside user completes the first-time test; and (5) I contact at least
one school from the tool's leads within 4 weeks (the value hypothesis target). If none are made in 8 weeks, I'll drop the AI
parts of the tool. I firmly believe that with time all of these issues will be resolved.
