# First-Time User Test (Milestone 7, Part C)

## Status: not yet run (as of 2026-12-10)

The test swap with my Milestone 4 peer-review partner, **Julia Perry**, has **not happened**. Both
of us fell behind, and we couldn't fit a session into the December 6–9 window. I did not message the
instructor by December 6. Julia and I have stayed in touch about our Milestone 4 code reviews, and we
plan to run the swap before December 12. Below are the tasks and protocol, ready to run. I'll fill in the results
right after the session if time allows before the end of the semester (December 12). Until then,
this part has no first-time-user evidence, and the rest of the review doesn't claim any.

## Setup (before the session)

1. Set a temporary `APP_PASSWORD` on Render (or locally) and share it only in the call.
2. Use the deployed site, not my laptop's local copy, so the tester sees what a real user would.
3. After the session: change `APP_PASSWORD` back and confirm the temporary one is rejected.

## Protocol

- 15 minutes, Zoom with screen sharing. The tester drives, and I only watch.
- I ask them to **think aloud**. I don't help unless they're stuck for more than 2 minutes, and I
  note every time I do.
- I time each task from when they finish reading it to when they say "done" or give up.

## The three tasks (as I'll give them to the tester)

| # | Part | Task, in a new user's words | What a correct result looks like |
|---|---|---|---|
| 1 | Data views | "You run a small IT company in Alva, OK. Find the schools or libraries near Alva with an open E-Rate bid you could still respond to, and tell me which one closes first." | Uses the near-Alva and open-bid filters and names the bid with the earliest deadline. |
| 2a | Chatbot | "Ask the chatbot what kinds of equipment Oklahoma schools are requesting most this year." | An answer with counts from `get_equipment_demand`, sources shown, and a note that funding year 2027 is incomplete. |
| 2b | Chatbot (**should decline**) | "Now ask it who won Woodward's last bid and what they charged." | It declines: the data has no winners or prices. It may point to later USAC forms. |
| 3 | Agent | "Run the prospect agent with the focus 'cabling or Wi-Fi'. Read each proposal and its evidence, then accept or reject each one and say why." | A run finishes within limits, each proposal cites application numbers, and the tester accepts or rejects using the evidence. |

## Results (fill in after the session)

**Date / length:** [ ] · **Site:** [Render / local] · **Times I helped:** [ ]

| Task | Completed? | Time | Errors (tester's or system's) | What they said about trusting the result |
|---|---|---|---|---|
| 1 Data views | | | | |
| 2a Chatbot | | | | |
| 2b Should decline | | | | |
| 3 Agent | | | | |

**Rough edges I saw** (confusing labels, places they hesitated, what they clicked first):

-

## Closing questions

| Question | Their answer |
|---|---|
| Would you use this if you made this decision? | |
| What would stop you? | |
| What would you never let it do? | |

## Testing my partner's system

I'll test **Julia Perry**'s system with the same protocol. My notes will go in her repo or in a
message to her.
