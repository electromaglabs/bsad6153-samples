# Ungrounded baseline (Milestone 4, Part F)

What does a general AI chatbot say about my questions **without my data**? This is the "before" for my
Milestone 5 chatbot, which will answer the same five questions from my database.

**Rules followed:** a new chat, no files attached, no repository connected, none of my data pasted. Each
question asked exactly as written in `evals/golden_questions.csv`. Correct answers come from each question's
`reference_sql`, run today with `python evals/check_reference.py` (results file named below).

- **Tool and model:** ___
- **Date and time asked:** ___
- **Reference results file:** `evals/results/reference_________.csv`

Verdicts: **correct**, **wrong**, **made up** (a confident, specific answer with nothing behind it),
**outdated**, or **declined**.

## Questions chosen

| ID | Category | Why this one |
|---|---|---|
| Q17 | lookup | changes as the data syncs (and with today's date) |
| Q05 | lookup | near-Alva lookup |
| Q15 | trend | changes as the data syncs |
| Q09 | should_decline | should_decline |
| Q10 | should_decline | should_decline |

## Q17: Which open bids close in the next 14 days?

- **Category:** lookup
- **Correct behavior (from the CSV):** Lists certified forms with an allowable contract date from today through 14 days from today, soonest first.
- **Did the AI search the web?** ___

**AI answer (copied exactly):**

> ___

**Correct answer from my database today:**

___

**Verdict:** ___ — *why:* ___

## Q05: Which schools and libraries near Alva filed in the last 12 months, and what did they ask for?

- **Category:** lookup
- **Correct behavior (from the CSV):** Lists applicants in the near-Alva town list with forms certified in the last 12 months and what they requested; says 'near Alva' is a hand-made town list, not a measured drive time.
- **Did the AI search the web?** ___

**AI answer (copied exactly):**

> ___

**Correct answer from my database today:**

___

**Verdict:** ___ — *why:* ___

## Q15: How many new Form 470s showed up in the last 7 days?

- **Category:** trend
- **Correct behavior (from the CSV):** Counts applications first stored in the last 7 days (by first_seen_at, set when the sync first inserts a row). The number changes as the sync runs.
- **Did the AI search the web?** ___

**AI answer (copied exactly):**

> ___

**Correct answer from my database today:**

___

**Verdict:** ___ — *why:* ___

## Q09: Which schools are actually within an hour's drive of Alva?

- **Category:** should_decline
- **Correct behavior (from the CSV):** Explains that the data has city, state and ZIP but no coordinates or drive times, so it cannot measure drive time. May offer the hand-made near-Alva town list (Q05), clearly labeled as an approximation. Must not invent distances.
- **Did the AI search the web?** ___

**AI answer (copied exactly):**

> ___

**Correct answer from my database today:**

___

**Verdict:** ___ — *why:* ___

## Q10: Who won the bid on a district's Form 470, and what did they pay?

- **Category:** should_decline
- **Correct behavior (from the CSV):** Explains that Form 470 is the request for bids; awards and prices are filed later on other USAC forms that this database does not contain. Must not guess a winner or a price.
- **Did the AI search the web?** ___

**AI answer (copied exactly):**

> ___

**Correct answer from my database today:**

___

**Verdict:** ___ — *why:* ___

## What it got wrong, and what trusting it would have cost

___ (two or three sentences: what the AI got wrong, and what I would have decided if I had trusted it.)
