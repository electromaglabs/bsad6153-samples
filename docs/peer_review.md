# Peer review (Milestone 4, Part D)

My partner: **Julia Perry**. Her pull request:
https://github.com/DrSamCarter/bsad6153-Perry/pull/6 (branch `milestone-4`, reviewed at commit `078e377`).
Her website: https://mentor-demo-61js.onrender.com
My pull request, which she reviewed: https://github.com/electromaglabs/bsad6153-samples/pull/6

## 1. The AI's first pass

On 2026-12-12 I asked Claude to review her pull request, focused on secrets, SQL parameterization,
read-only access, whether the numbers are right, and error handling. It read a local copy of her
repository; nothing on her repository was changed. Its comments, with **my verdict** on each
(valid, wrong, or unimportant) and why:

| # | AI comment | Where | My verdict and why |
|---|---|---|---|
| A1 | **Strength, secrets:** no secrets in the code or the repository's history. `APP_DATABASE_URL` and `APP_PASSWORD` are read only from the environment, `render.yaml` marks them `sync: false`, and `.env` is in `.gitignore`. | `streamlit_app.py` lines 64, 72, 248; `render.yaml` | Secrets successfully kept out of code and repo |
| A2 | **Strength, SQL:** the only visitor input, the department, goes in as the named parameter `%(department)s`. Every other part of the SQL is fixed text in `app/queries.py`. | `queries.py` line 112 | Good example of limiting access by only using explicit SQL queries, not user typed parameters that get fed into the query |
| A3 | **Issue (low), read-only has one guard.** Only the `app_reader` role stops writes. Opening the connection read-only as well would block a write even if a grant were set up wrong. | `streamlit_app.py` line 64 | A read-only access would block a write if the app_reader role is miconfigured, I would recommend this change, but as I am so late in getting your code reviewed, you might have already resolved this issue, I agree with Claude that it is low risk. |
| A4 | **Issue (medium), read-only proof not yet done with Render's credentials.** The check was run with the local `.env`; her own note at the end of the file says it still has to be repeated with the connection string saved in Render, which is what the assignment asks for. | `docs/app_verification.md`, end | This is another test I would recommend while running in Render with Render's credentials, this is noted in your file, and may have been completed by now. |
| A5 | **Issue (medium), only database errors are hidden.** There is no `.streamlit/config.toml`, so any error that isn't a database error would show visitors a stack trace. Her code tour names this gap but doesn't fix it. Suggest adding `showErrorDetails = "none"` under `[client]`. | `streamlit_app.py` line 76; missing `.streamlit/config.toml` | This issue could lead to sensitive information being released in the stack trace when an error other than a database error occurs, this is an issue I would recommend fixing, your code tour names this gap but doesn't detail a solution. |
| A6 | **Issue (medium), View 1 counts unwilling faculty as over capacity.** The query doesn't filter on `willing_to_mentor`, so "60 of 60" includes faculty who never volunteered. Her Check 1 notices this but doesn't explain it. Suggest flagging or separating them. | `queries.py` lines 22–35 | This suggestion from Claude may be important, by not filtering by willing_to_mentor we are receiving faculty who have never volunteered, flagging or seperating them per Claude's suggestions could help. |
| A7 | **Issue (low), Check 1 isn't independent.** Its SQL uses the same join and `having` as the app's query, so a mistake in that logic would appear in both and still "match", against the doc's own claim that the checks are written separately. | `docs/app_verification.md`, Check 1 | Another low-risk issue in my opinion, but your code uses the same app's query for the Check #1 and an issue in one would occur in both. Currently, the number is correct so it is considered low-risk. |
| A8 | **Issue (low), code tour line numbers are out of date.** The athlete commit (`2cedbc6`) moved lines after the tour was written: claim 3 is now lines 248/256, claims 16 and 19 line 112, claim 18 lines 53–113, and claim 18 says "two additions" when there are now three. All four are marked ✔. | `docs/code_tour.md` | Out of date line numbers are not a major concern so I'd say these are also low-risk |
| A9 | **Minor:** the sign-in has no limit on attempts, and the noindex tag is added by JavaScript, so only crawlers that run JavaScript see it. Neither matters much for Milestone 4. | `streamlit_app.py` lines 39–52, 252 | Limit attempt not necessary for Milestone 4, AI suggested this but I think its unneccessary. |

## 2. What I found that the AI didn't

- I was not able to find another issue that the AI was unable to solve. Upon looking at your project, I was confused at how a Faculty member who is currently not willing to mentor (Willing to Mentor box left unchecked) has any mentees at all, much less being over the maximum number of mentees. But your explanation of how this data is all ficticious settles that solution, you may think about sectioning Faculty based on their willingness to be a mentor.

## 3. The comments I posted on her pull request

Posted 12-12-26 as one review: https://github.com/DrSamCarter/bsad6153-Perry/pull/6#pullrequestreview-6314014175

- app/streamlit_app.py line 64 -Successfully using APP_DATABASE_URL are read from os.environ, but only the app_reader role configuration is keeping this connection read only. A read only connection would prohibit a misconfigured app_reader role from writing. AI suggested, verified by me.
- docs/app_verification.md line 10 - The app appears to be using the same logic as app/queries.py, if an app's query had a logic error, for example if you were supposed to filter out unwilling faculty like in A6, the check would make the same error, both would say 60 and "match", and the mistake would stay hidden. AI suggested, verified by me.
- docs/app_verification.md line 91 - Just a reminder to test this with the connection string saved in Render's settings to show the deployed app's credentials are also read only. AI suggested, verified by me.

## 4. Her review of my pull request, and my responses

Julia's review, posted 2026-12-07: https://github.com/electromaglabs/bsad6153-samples/pull/6#pullrequestreview-6231954294

| # | Her point | What I did, or why not |
|---|---|---|
| J1 | No noindex tag in my page's head (she offered hers, lines 39–52). | Added noindex tags per her request commit 75203e9|
| J2 | The three summary cards don't follow the search box (or the "Open for bidding only" switch). | Changed the summary cards to follow both the search boxes and the towns choice, I chose not to tie them to the open bidding switch because the cards already split all filings from open ones, provided a caption for clarity. commit c2031b3|
| J3 | The table's "Filed" column uses Eastern time but the detail panel's "Application date" uses Central (lines 144 and 408). | Had both the tables and the details panel both use USAC eastern time. commit 95ea908|
| J4 | The caption under "Applications near me" doesn't change when a column is re-sorted. | Adjusted the caption to more properly explain how the applications are originally sorted, noting that re sorting will change that original sort. commit 8294642|
