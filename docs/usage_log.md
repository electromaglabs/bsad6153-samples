# Usage Log (Weeks 4&ndash;8)

Every time you use your own website for your real decision, add a row, using the same columns as
your baseline log plus two more. Time yourself again so you can compare with your baseline.

Columns added in Milestone 8: **Leads found** is the number of prospects worth contacting; **Found by** is
which part found them (manual / views (SQL) / chatbot / agent); **Contact made?** is yes, no, or planned.

| Date | What I was deciding | What I used on the site (views / chatbot / agent) | Time (min) | Did it help? Why or why not? | What I wished I knew | Confidence (1&ndash;5) | Leads found | Found by | Contact made? |
|---|---|---|---|---|---|---|---|---|---|
| 11-23 | Which schools or libraries near Alva OK should I contact this week? | status.py, queries.py, Q1 & Q5 (site not up yet) | 24:22 | It helps that I have sources and potential applications to sort through, there are 139 open applications, down to a manageable 24 when I query and filter to towns near me, of these 10 were relative to our business specialties and are worthy of reaching out ASAP  | I wished I had a way to rank potential bid success as a function of application data | 4 | 10 | views (SQL) | Planned to compose bids and contact but have not had time |
| 12-11 12:10PM CST | What schools or libraries should I contact for IT support or services | E-Rate opendata.usac.org (traditional method) | 27:18 | Yes, just slowly. Manually filtering by 19 specific entities takes time, and delivers to me 153 results that I can sort through. Many of the towns aren't actually the towns I am searching for, for instance, I thought I was adding Anthony KS, but I added an Anthony from another state without knowing. It is difficult to know the difference in their online portal. | To use this tool, I would need to convert school district names to billed entity numbers to search this database effectively | 3 | 3 RFP's manually searched, none worth reaching out in my opinion (too far, wrong services or equipment) it would take many hours to bring this into a manageble number, manually searching 100+ rfp documents | Manually searching opendata.usac.org | No, would not have time before this assignment is over. |
| 12-11 12:48PM CST | What schools or libraries should I contact for IT support or services | Views only | 6:52 | Yes, upon opening the program (logged out), I am automatically granted with 4 applications that are near me and are currently open for bidding, this already saves much time and headache before any applications are even opened, links to RFP documents are incredibly easy to find. | The views help a large amount, most of my questions at this time relate to how I could better incorporate the agent anc chatbot to provide ways to know which bids I have the best chances of winning | 4 | 2 | Views | No, all RFP's were investigated and 2 were for internet installation services that we do not offer, the other two are likely candidates that we plan to contact |
| 12-11 1:05PM CST | What schools or libraries should I contact for IT support or services (specifically hardware, not internet service) | chatbot only | 4:45 | Yes, upon logging in, I was greeted with the 4 currently open applications as in the views only test, but now, I am able to ask the chatbot whether these applications are requesting for internet service or other hardware which my company might be able to offer them, we were quickly able to find the same 2 applications that were near me and were for services that company offers | The chatbot insists that each of the applications are asking for both, hardware and internet transmission services, but upon investigation I don't think that is the case, I wish I knew why the chatbot insisted something the data didn't show | 4 | 2 | chatbot + my test 2 RFP reading | contact planned |
| 12-11 2:16PM CST | What schools or libraries should I contact for IT support or services (specifically hardware, not internet service) | prospect agent | 6:30 | Run 71, 3 steps, and $0.0022. Yes, prospect agent quickly and easily proposed 3 potential applications to reach out to, after our updates I was able to easily find the corresponding RFP documents and determine that 2/3 were asking for internet distribution so those were declined | Many requests are for both service and hardware, this is not ideal as it typically appears to confuse the agent when we ask if the vendor is asking for hardware or internet service, I wish I knew if it were possible to submit two seperate applications for these types of jobs, or if that is impractical from their perspective. It is also possible that most applications include both hardware and internet services and we will need to be receptive of that | 5 | 1 | prospect agent + RFP documents | We will put a proposal together and reach out to the applicant |

**Notes on anything that went wrong, or that I didn't trust:**

Notes on confidence: I am confident that the leads are accurate and delivered to me in a way that greatly reduces time spent and is just a much simpler task and a better experience. Without the chatbot enabled, we are really only taking into consideration bids that are open and near me. Not necessarily anything that has to do with the qualities of the project: (services expected, previous purchases, other open bids, etc), the greatest example of this tool would be to analyze large swaths of past data to create real profiles about schools and how their IT is managed.

Claude has revealed to me some inconsistencies in the way I am doing these experiments. It made known that I was setting timers but not always completing the exact same tasks. So some details and times have been revised after Test 3 (chatbot only) to fix these incosistencies.

I am still questioning how the chatbot analyzes what types of services and hardware are being requested. The chatbot believes all of the bids are asking for internet services, but that is not what I'm seeing on the RFP documents. For example, in the link for the services requested by Woodward OK, https://publicdata.usac.org/EPC/Prd/Form470/270006171/139991/22992860-Woodward%20Ind%20School%20District%20_%20270006171.pdf, it actually doesn't list any internet services, only hardware that is required for the use of their internet services. This is a notable flaw in how the chatbot diagnoses the technical jargon of the E-Rate establishment and I will need to investigate the solution further.

**Duplicate agent proposals (found during test 4, 2026-12-11).** Before test 4 the review queue held 64
pending proposals, mostly the same few applications repeated. The agent blocks repeats only within one
run; nothing compares across runs, and the evaluation runs (`evals/run_agent_evals.py`) save real proposals
to the same queue. Query in the Supabase SQL editor, before clearing:

| Application | Pending proposals | Runs | First | Last |
|---|---|---|---|---|
| 270006171 (Woodward) | 22 | 22 | 2026-12-08 | 2026-12-11 |
| 270005281 (Burlington) | 20 | 20 | 2026-12-09 | 2026-12-11 |
| 270006565 | 19 | 19 | 2026-12-09 | 2026-12-11 |
| 270005285 (Burlington) | 6 | 6 | 2026-12-09 | 2026-12-10 |
| 270005686 | 1 | 1 | 2026-12-08 | 2026-12-08 |
| 270004354 | 1 | 1 | 2026-12-08 | 2026-12-08 |
| 270004609 | 1 | 1 | 2026-12-08 | 2026-12-08 |

I marked all 64 as rejected with the note "Stale: left over from evals and testing before 2026-12-11;
cleared before usage test 4" (nothing deleted; afterwards 1 accepted, 65 rejected, 0 pending). Not fixed
yet: a cross-run duplicate check and keeping eval runs out of the review queue.

11-23 Data Freshness Check:
DATA FRESHNESS
  Last successful update: 2026-11-23 04:54 PM CST (3.9 hours ago)
  That run: 0 inserted, 0 updated, 0 deleted
  Newest USAC change stored: 2026-11-20 03:59 PM CST

  Most recent run: #16, success, schedule, started 2026-11-23 04:54 PM CST

RUNS IN THE LAST 7 DAYS
  failed     1 runs: 0 fetched, 0 inserted, 0 updated, 0 deleted
  success   15 runs: 24314 fetched, 1273 inserted, 104 updated, 0 deleted

DATA CHANGED IN THE LAST 7 DAYS
  applications         62 new,    11 changed
  service_requests    385 new,    64 changed