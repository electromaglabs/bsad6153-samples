"""NexTech Consulting E-Rate Lead Finder: the public website (Milestone 4).

Run it locally from the project folder:

    streamlit run app/streamlit_app.py

What it answers (docs/app_spec.md):
  1. Which E-Rate Form 470 applications were filed near me (the Q5 town list)?
  2. For one application: its dates, the services it requests, its consultant, and its RFP documents.

Milestone 5 adds a password sign-in (APP_PASSWORD) and, for signed-in users only, a chatbot.
The chatbot's logic and limits live in app/chatbot.py; this file only draws it.

Milestone 6 adds, also for signed-in users only, the prospect agent (app/agent.py): a Run agent
button with live progress, a review list where a person accepts or rejects each proposal, and
every run's trace. The agent writes its runs and proposals itself, as agent_writer.

Rules this file follows (docs/app_spec.md, "never" list):
  * It connects ONLY as the limited role, through APP_DATABASE_URL, and opens every
    transaction READ ONLY as a second guard. Its one write is review_proposal(): accepting or
    rejecting a pending proposal, which may change only status, reviewed_at, and reviewer_note.
  * Every value a visitor chooses goes into the SQL as a parameter, never pasted into the text.
  * It never selects contact columns (contact_*, technical_contact_*, applicants.phone,
    applicants.address_1) and shows only the consultant's NAME, never its phone or email.
  * Visitors never see a stack trace or a raw database error: details go to the server log only.
"""

import hmac
import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlparse
from zoneinfo import ZoneInfo

import pandas as pd
import psycopg
import streamlit as st
from dotenv import load_dotenv
from psycopg.rows import dict_row

import agent
import chatbot

# Locally, secrets come from .env. On Render they come from the service's environment settings.
load_dotenv()

log = logging.getLogger("nextech_app")

# Freshness guarantee from Milestone 3 (docs/data_dictionary.md): worst case ~44 hours.
FRESHNESS_HOURS = float(os.environ.get("FRESHNESS_HOURS", "44"))

# Cache lifetime. The sync runs every 12 hours, so 1 hour is far shorter than the sync interval
# (see the README, "Caching (TTL)").
CACHE_TTL_SECONDS = 60 * 60

LOCAL_TZ = ZoneInfo("America/Chicago")  # Shown to visitors; NexTech is in Oklahoma.
# Filing dates are shown as USAC records them, in US Eastern, in both the table and the detail
# panel (peer review J3). USAC's earliest bid date is that Eastern date + 28 days.
USAC_TZ_NAME = "America/New_York"
USAC_TZ = ZoneInfo(USAC_TZ_NAME)

ASSETS = Path(__file__).parent / "assets"

# "Near me" = about an hour from Alva, OK. One list, shared with the chatbot (app/chatbot.py).
NEAR_ME_TOWNS = chatbot.NEAR_ALVA_TOWNS

# Shared SQL pieces. These are fixed text written here, never built from visitor input.
# consulting_firm_data is packed as {name|registration number|phone|email}: keep the name only.
CONSULTANT_NAME_SQL = (
    "coalesce(nullif(split_part(trim(both '{}' from a.consulting_firm_data), '|', 1), ''), 'None (files directly)')"
)
TODAY_SQL = "(now() at time zone 'America/Chicago')::date"  # "today" in Oklahoma, not in UTC

st.set_page_config(
    page_title="E-Rate Lead Finder | NexTech Consulting",
    page_icon=str(ASSETS / "nextech_icon.png"),
    layout="wide",
)

# Ask search engines not to list this site or follow its links (peer review J1). Streamlit builds
# the page itself and has no setting for the <head>, so this small script adds the robots tag on
# load. Borrowed from Julia Perry's Milestone 4 app (bsad6153-Perry, app/streamlit_app.py lines
# 39-52). Crawlers that run JavaScript (Google, Bing) see it; simpler ones may not.
st.html(
    """<script>
    (function () {
      var doc = window.parent ? window.parent.document : document;
      if (!doc.querySelector('meta[name="robots"]')) {
        var m = doc.createElement("meta");
        m.name = "robots";
        m.content = "noindex, nofollow";
        doc.head.appendChild(m);
      }
    })();
    </script>""",
    unsafe_allow_javascript=True,
)


# ---------------------------------------------------------------------------
# Database access
# ---------------------------------------------------------------------------
class FriendlyError(Exception):
    """An error whose message is safe to show to any visitor."""


def _run(sql, params=None):
    """Run one read-only query as app_reader and return the rows as a DataFrame."""
    url = os.environ.get("APP_DATABASE_URL")
    if not url:
        raise FriendlyError("The site isn't connected to its database yet. Please check back soon.")
    try:
        # prepare_threshold=None: Supabase's connection pooler doesn't support prepared statements.
        with psycopg.connect(url, connect_timeout=10, prepare_threshold=None, row_factory=dict_row) as conn:
            conn.read_only = True  # every transaction starts as BEGIN READ ONLY
            rows = conn.execute(sql, params).fetchall()
    except psycopg.OperationalError:
        log.exception("Database connection failed")
        raise FriendlyError(
            "We couldn't reach the database just now. Please wait a moment and refresh the page."
        ) from None
    except psycopg.errors.InsufficientPrivilege:
        log.exception("Permission denied")
        raise FriendlyError("This information isn't available to the public site.") from None
    except psycopg.Error:
        log.exception("Query failed")
        raise FriendlyError("Something went wrong while loading the data. Please try again later.") from None
    return pd.DataFrame(rows)


# Streamlit caches only successful results, never errors, so a brief outage doesn't stick for an hour.
@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def load_sync_status():
    return _run(
        """
        select
            (select max(finished_at) from sync_runs where status = 'success') as last_success,
            (select status from sync_runs order by started_at desc limit 1)  as latest_status
        """
    )


def name_pattern(search):
    """ILIKE pattern for the applicant-name search, shared by the cards and the table.

    LIKE wildcards are escaped, so a visitor's "%" or "_" is matched literally.
    """
    escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def load_summary(towns, search):
    # Same towns and name search as the table (peer review J2). Not the "Open for bidding only"
    # switch: the cards already split all filings from open ones.
    return _run(
        f"""
        select
            count(*)                                                     as filed_12_months,
            count(*) filter (where a.allowable_contract_date >= {TODAY_SQL}) as open_now,
            count(*) filter (where a.allowable_contract_date between {TODAY_SQL} and {TODAY_SQL} + 14)
                                                                         as closing_14_days
        from applications a
        join applicants ap on ap.applicant_id = a.applicant_id
        where upper(ap.city) || ', ' || ap.state = any(%(towns)s)
          and a.status = 'Certified'
          and a.certified_at >= now() - interval '12 months'
          and (%(search)s = '' or ap.name ilike %(pattern)s)
        """,
        {"towns": list(towns), "search": search, "pattern": name_pattern(search)},
    )


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def load_near_me(towns, open_only, search):
    return _run(
        f"""
        select
            a.application_number,
            ap.name                                        as applicant,
            initcap(ap.city)                               as city,
            ap.state,
            a.funding_year,
            (a.certified_at at time zone '{USAC_TZ_NAME}')::date as certified,
            a.allowable_contract_date                      as bid_deadline,
            a.allowable_contract_date - {TODAY_SQL}        as days_left,
            {CONSULTANT_NAME_SQL}                          as consultant,
            coalesce(string_agg(distinct sr.function, '; ' order by sr.function), '') as services_requested,
            (select count(distinct d.url)
               from rfp_documents d
               join service_requests s2 on s2.service_request_id = d.service_request_id
              where s2.application_id = a.application_id)  as rfp_documents
        from applications a
        join applicants ap            on ap.applicant_id = a.applicant_id
        left join service_requests sr on sr.application_id = a.application_id
        where upper(ap.city) || ', ' || ap.state = any(%(towns)s)
          and a.status = 'Certified'
          and a.certified_at >= now() - interval '12 months'
          and (not %(open_only)s or a.allowable_contract_date >= {TODAY_SQL})
          and (%(search)s = '' or ap.name ilike %(pattern)s)
        group by a.application_id, ap.applicant_id
        order by a.allowable_contract_date, ap.name
        """,
        {"towns": list(towns), "open_only": open_only, "search": search, "pattern": name_pattern(search)},
    )


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def load_application(application_number):
    return _run(
        f"""
        select
            a.application_number, a.form_nickname, a.funding_year, a.status, a.form_version,
            ap.name as applicant, ap.applicant_type, initcap(ap.city) as city, ap.state,
            ap.billed_entity_number,
            a.certified_at, a.last_modified_at, a.allowable_contract_date,
            a.allowable_contract_date - {TODAY_SQL} as days_left,
            {CONSULTANT_NAME_SQL} as consultant,
            a.number_of_eligible_entities, a.category_one_description, a.category_two_description
        from applications a
        join applicants ap on ap.applicant_id = a.applicant_id
        where a.application_number = %(n)s
        """,
        {"n": application_number},
    )


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def load_services(application_number):
    return _run(
        """
        select
            sr.usac_line_number   as line,
            sr.service_category   as category,
            sr.service_type,
            sr.function,
            sr.quantity,
            sr.unit,
            coalesce(nullif(sr.manufacturer, ''), sr.other_manufacturer) as manufacturer,
            sr.minimum_capacity,
            sr.maximum_capacity,
            sr.installation_initial,
            sr.rfp_attachment_count as rfp_attachments
        from service_requests sr
        join applications a on a.application_id = sr.application_id
        where a.application_number = %(n)s
        order by sr.usac_line_number
        """,
        {"n": application_number},
    )


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def load_documents(application_number):
    # One document can be attached to several line items: list each document once.
    return _run(
        """
        select
            d.url,
            min(d.uploaded_at)                                      as uploaded_at,
            string_agg(distinct sr.function, '; ' order by sr.function) as for_services
        from rfp_documents d
        join service_requests sr on sr.service_request_id = d.service_request_id
        join applications a      on a.application_id = sr.application_id
        where a.application_number = %(n)s
        group by d.url
        order by min(d.uploaded_at) nulls last, d.url
        """,
        {"n": application_number},
    )


def safe(loader, *args):
    """Call a loader; on failure show the friendly message and return None."""
    try:
        return loader(*args)
    except FriendlyError as err:
        st.warning(str(err))
        return None


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def local_time(ts):
    return ts.astimezone(LOCAL_TZ).strftime("%b %d, %Y %I:%M %p %Z").replace(" 0", " ")


def town_label(key):
    city, state = key.split(", ")
    return f"{city.title()}, {state}"


def file_name(url):
    return unquote(Path(urlparse(url).path).name) or "Document"


def show_documents(application_number):
    """The RFP documents table for one application. Shared by the lead list and the agent's proposal
    cards. The links come from the database (USAC's published data), never from model text."""
    docs = safe(load_documents, application_number)
    if docs is None:
        return
    if docs.empty:
        st.info("No RFP documents were posted with this application.")
        return
    docs.insert(0, "document", docs["url"].map(file_name))
    docs["uploaded_at"] = docs["uploaded_at"].map(lambda t: "" if pd.isna(t) else local_time(t))
    st.dataframe(
        docs[["document", "for_services", "uploaded_at", "url"]],
        hide_index=True,
        width="stretch",
        column_config={
            "document": st.column_config.TextColumn("Document", width="large"),
            "for_services": "For services",
            "uploaded_at": "Uploaded",
            "url": st.column_config.LinkColumn("Link", display_text="Open at USAC ↗"),
        },
    )
    st.caption("Documents open on USAC's website.")


# ---------------------------------------------------------------------------
# Page pieces
# ---------------------------------------------------------------------------
STYLE = """
<style>
  .block-container {padding-top: 1.5rem; max-width: 1400px;}
  .nt-rule {height: 3px; background: linear-gradient(90deg, #0E1218 0%, #1FB8D8 100%);
            border: 0; margin: 0.25rem 0 1rem 0;}
  .nt-banner {border-radius: 6px; padding: 0.7rem 1rem; margin-bottom: 1rem; font-size: 0.95rem;
              border-left: 6px solid;}
  .nt-ok    {background: #E8F7FB; border-color: #0E8FAE; color: #0E1218;}
  .nt-stale {background: #FFF4E5; border-color: #C25E00; color: #5A2C00;}
  .nt-muted {color: #5B6573; font-size: 0.85rem;}
  div[data-testid="stMetric"] {background: #F4F7FA; border: 1px solid #DDE3EA; border-radius: 6px;
                               padding: 0.6rem 0.9rem;}
</style>
"""


def header():
    st.markdown(STYLE, unsafe_allow_html=True)
    left, right = st.columns([3, 2], vertical_alignment="center")
    with left:
        st.image(str(ASSETS / "nextech_logo.png"), width=340)
    with right:
        st.markdown("### E-Rate Lead Finder")
        st.markdown(
            '<span class="nt-muted">Open E-Rate Form 470 bids from schools and libraries near Alva, OK.<br>'
            "Free hosting: if the site was asleep, the first load can take about a minute.</span>",
            unsafe_allow_html=True,
        )
    st.markdown('<hr class="nt-rule">', unsafe_allow_html=True)


def freshness_banner():
    status = safe(load_sync_status)
    if status is None:
        return
    last_success = status.iloc[0]["last_success"]
    latest_status = status.iloc[0]["latest_status"]
    if pd.isna(last_success):
        st.markdown(
            '<div class="nt-banner nt-stale"><strong>No successful data sync yet.</strong> '
            "The listings below may be empty or incomplete.</div>",
            unsafe_allow_html=True,
        )
        return
    hours_old = (datetime.now(UTC) - last_success).total_seconds() / 3600
    age = f"{hours_old:.1f} hours" if hours_old < 48 else f"{hours_old / 24:.1f} days"
    details = (
        f"Last successful sync: {local_time(last_success)} &middot; Data age: {age} &middot; "
        f"Freshness guarantee: {FRESHNESS_HOURS:.0f} hours"
    )
    if hours_old > FRESHNESS_HOURS:
        css, title = "nt-stale", "&#9888; Data may be out of date."
    else:
        css, title = "nt-ok", "Data is current."
    note = ""
    if latest_status and latest_status != "success":
        note = " The most recent sync attempt did not finish; you are seeing the last good copy."
    st.markdown(f'<div class="nt-banner {css}"><strong>{title}</strong> {details}.{note}</div>', unsafe_allow_html=True)


def near_me_view():
    st.subheader("Applications near me")
    st.caption(
        "Certified Form 470s filed in the last 12 months by schools and libraries about an hour from Alva, OK. "
        "Starts sorted by bid deadline, soonest first; click a column heading to re-sort."
    )
    c1, c2, c3 = st.columns([3, 2, 1.2], vertical_alignment="bottom")
    with c1:
        towns = st.multiselect("Towns", NEAR_ME_TOWNS, default=NEAR_ME_TOWNS, format_func=town_label)
    with c2:
        search = st.text_input("Search applicant name", max_chars=100, placeholder="e.g. Public Schools").strip()
    with c3:
        open_only = st.toggle("Open for bidding only", value=True)

    if not towns:
        st.info("Choose at least one town to see applications.")
        return None

    summary = safe(load_summary, tuple(towns), search)
    if summary is not None and not summary.empty:
        s = summary.iloc[0]
        m1, m2, m3 = st.columns(3)
        m1.metric("Filed in the last 12 months", int(s["filed_12_months"]))
        m2.metric("Open for bidding now", int(s["open_now"]))
        m3.metric("Closing within 14 days", int(s["closing_14_days"]))
        st.caption(
            "Counts for the selected towns and search. The 'Open for bidding only' switch affects the table only."
        )

    rows = safe(load_near_me, tuple(towns), open_only, search)
    if rows is None:
        return None
    if rows.empty:
        msg = "No applications match these filters."
        if open_only:
            msg += " Try turning off 'Open for bidding only' to include bids whose deadline has passed."
        st.info(msg)
        return None

    st.caption(f"{len(rows)} application(s). Select a row to see its full details below.")
    event = st.dataframe(
        rows,
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "application_number": st.column_config.TextColumn("Application #"),
            "applicant": st.column_config.TextColumn("Applicant", width="large"),
            "city": "City",
            "state": "State",
            "funding_year": st.column_config.NumberColumn("Funding year", format="%d"),
            "certified": st.column_config.DateColumn(
                "Filed", format="MMM D, YYYY", help="Date as USAC records it (US Eastern)."
            ),
            "bid_deadline": st.column_config.DateColumn("Bid deadline", format="MMM D, YYYY"),
            "days_left": st.column_config.NumberColumn("Days left", format="%d"),
            "consultant": "Consultant",
            "services_requested": st.column_config.TextColumn("Services requested", width="large"),
            "rfp_documents": st.column_config.NumberColumn("RFP docs", format="%d"),
        },
    )
    selected = event.selection.rows
    # Guard: a selection made before the filters changed can point past the end of the new table.
    if selected and selected[0] < len(rows):
        return rows.iloc[selected[0]]["application_number"]
    return None


def detail_view(application_number):
    st.subheader("Application details")
    if application_number is None:
        st.info("Select an application in the table above to see its dates, services and RFP documents.")
        return

    app = safe(load_application, application_number)
    if app is None:
        return
    if app.empty:
        st.info("That application is no longer in the database. It may have been removed at the source.")
        return
    a = app.iloc[0]

    with st.container(border=True):
        st.markdown(f"#### {a['applicant']}")
        st.markdown(
            f'<span class="nt-muted">{a["applicant_type"]} &middot; {a["city"]}, {a["state"]} &middot; '
            f"Billed Entity Number {a['billed_entity_number']}</span>",
            unsafe_allow_html=True,
        )
        d1, d2, d3, d4 = st.columns(4)
        d1.metric("Application #", a["application_number"])
        d2.metric(
            "Application date",
            a["certified_at"].astimezone(USAC_TZ).strftime("%b %d, %Y"),
            help="Date as USAC records it (US Eastern).",
        )
        d3.metric("Bid deadline", a["allowable_contract_date"].strftime("%b %d, %Y"))
        days = int(a["days_left"])
        d4.metric("Days left", days if days >= 0 else "Closed")

        facts = {
            "Form nickname": a["form_nickname"] or "(none)",
            "Funding year": str(a["funding_year"]),
            "Status": f"{a['status']} ({a['form_version']} version)",
            "Consultant": a["consultant"],
            "Eligible entities": str(a["number_of_eligible_entities"]),
            "Last modified at USAC": local_time(a["last_modified_at"]),
        }
        cols = st.columns(3)
        for i, (label, value) in enumerate(facts.items()):
            cols[i % 3].markdown(f'<span class="nt-muted">{label}</span><br>{value}', unsafe_allow_html=True)
        for label, key in (("Category 1 description", "category_one_description"),
                           ("Category 2 description", "category_two_description")):  # fmt: skip
            if pd.notna(a[key]) and a[key]:
                with st.expander(label):
                    st.write(a[key])

    st.markdown("##### Services requested")
    services = safe(load_services, application_number)
    if services is not None:
        if services.empty:
            st.info("This application lists no service requests.")
        else:
            st.dataframe(
                services,
                hide_index=True,
                width="stretch",
                column_config={
                    "line": st.column_config.NumberColumn("Line", format="%d"),
                    "category": "Category",
                    "service_type": "Service type",
                    "function": "Function",
                    "quantity": st.column_config.NumberColumn("Qty", format="%d"),
                    "unit": "Unit",
                    "manufacturer": "Manufacturer",
                    "minimum_capacity": "Min capacity",
                    "maximum_capacity": "Max capacity",
                    "installation_initial": st.column_config.CheckboxColumn("Installation"),
                    "rfp_attachments": st.column_config.NumberColumn("RFP attachments", format="%d"),
                },
            )

    st.markdown("##### RFP documents")
    show_documents(application_number)


# ---------------------------------------------------------------------------
# Sign-in and chatbot (Milestone 5)
# ---------------------------------------------------------------------------
def signed_in():
    """Password sign-in in the sidebar. The password lives in APP_PASSWORD, never in code.

    Signed-out visitors still see the public lead list; only the chatbot needs sign-in.
    """
    expected = os.environ.get("APP_PASSWORD", "")
    with st.sidebar:
        if not expected:
            st.info("Sign-in isn't set up yet, so the chatbot and the agent are off.")
            return False
        if st.session_state.get("signed_in"):
            st.success("Signed in")
            if st.button("Sign out"):
                st.session_state.clear()  # also clears the chat and its question count
                st.rerun()
            return True
        st.markdown("**Sign in to use the chatbot and the agent**")
        with st.form("sign_in"):
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign in")
        if submitted:
            # compare_digest takes the same time whether the first or last character is wrong,
            # so the response time doesn't hint at how much of a guess was right.
            if hmac.compare_digest(password.encode(), expected.encode()):
                st.session_state["signed_in"] = True
                st.rerun()
            st.error("Wrong password.")
    return False


def trace_expander(result):
    """Show everything behind one answer: tools, arguments, rows, IDs, tokens, cost, and time."""
    with st.expander("How this answer was made (trace)"):
        if not result.tool_calls:
            st.write("No database tools were called.")
        for number, call in enumerate(result.tool_calls, start=1):
            st.markdown(f"**{number}. `{call.name}`** · {call.milliseconds} ms")
            st.code(json.dumps(call.arguments, indent=2) if call.arguments else "(no arguments)", language="json")
            if call.error:
                st.error(call.error)
                continue
            rows = f"{call.row_count} rows returned"
            if call.total_matching is not None:
                rows += f" of {call.total_matching} matching"
            st.write(rows)
            if call.record_ids:
                ids = ", ".join(str(record_id) for record_id in call.record_ids[:10])
                more = f" … +{len(call.record_ids) - 10} more" if len(call.record_ids) > 10 else ""
                st.caption(f"{call.record_id_type}: {ids}{more}")
        st.divider()
        # Every value is text: a table column must hold one type, or Streamlit logs an Arrow error.
        totals = {
            "Model": result.model,
            "Steps (model calls)": str(result.steps),
            "Input tokens": f"{result.input_tokens:,}",
            "Output tokens": f"{result.output_tokens:,}",
            "Estimated cost": f"${result.cost_usd:.4f}",
            "Response time": f"{result.seconds:.1f} s",
            "Status": result.status,
        }
        if result.freshness and not result.freshness.get("never_synced"):
            totals["Data age"] = f"{result.freshness['hours_since_last_success']:.1f} h" + (
                " (stale)" if result.freshness["is_stale"] else ""
            )
        st.table(pd.DataFrame(totals.items(), columns=["", "Value"]).set_index(""))


def chat_view():
    st.subheader("Ask the data")
    st.caption(
        "Answers come only from this site's database of E-Rate Form 470 filings. "
        f"Limit: {chatbot.MAX_MESSAGES_PER_SESSION} questions per session, "
        f"{chatbot.MAX_QUESTION_CHARS:,} characters per question."
    )
    turns = st.session_state.setdefault("chat_turns", [])  # list of (question, ChatResult)
    for question, result in turns:
        with st.chat_message("user"):
            st.write(question)
        with st.chat_message("assistant"):
            if result.status == "ok":
                st.markdown(result.answer)
            else:
                st.warning(result.answer)
            if result.sent_to_model:
                trace_expander(result)

    used = sum(1 for _, result in turns if result.sent_to_model)
    remaining = chatbot.MAX_MESSAGES_PER_SESSION - used
    st.caption(f"{remaining} of {chatbot.MAX_MESSAGES_PER_SESSION} questions left this session.")
    with st.container():  # inside a container, the chat box sits here instead of the page bottom
        question = st.chat_input(
            "Ask about E-Rate filings..." if remaining > 0 else "Question limit reached for this session",
            disabled=remaining <= 0,
            max_chars=chatbot.MAX_QUESTION_CHARS,
        )
    if question:
        # Session memory: only earlier questions that got real answers, and only their final text.
        # The model's own words only: the code-added warning and sources footer aren't resent.
        history = [(q, r.model_text) for q, r in turns if r.status == "ok"]
        with st.spinner("Looking that up..."):
            result = chatbot.ask(question, history=history)
        turns.append((question, result))
        st.rerun()


# ---------------------------------------------------------------------------
# Prospect agent (Milestone 6). The agent's logic and limits live in app/agent.py.
# ---------------------------------------------------------------------------
MAX_AGENT_RUNS_PER_SESSION = 5  # spending control, like the chatbot's question limit
PROPOSALS_SHOWN = 30
RUNS_SHOWN = 20
MAX_NOTE_CHARS = 1000  # matches the CHECK constraint on agent_proposals.reviewer_note
STATUS_BADGES = {"pending": "🟡 Pending", "accepted": "✅ Accepted", "rejected": "❌ Rejected"}

_MARKDOWN_CHARACTERS = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~])")


def plain(text):
    """Model-written text, shown as plain text: markdown characters are escaped, so a proposal
    can't add links, images, or formatting to the page."""
    return _MARKDOWN_CHARACTERS.sub(r"\\\1", str(text or ""))


def review_proposal(proposal_id, decision, note):
    """The website's ONE write: accept or reject a pending proposal. Returns True if a row changed.

    It runs as app_reader, which may update only status, reviewed_at, and reviewer_note
    (db/roles.sql). "and status = 'pending'" means each proposal is decided once, even after a
    double click or from two open tabs.
    """
    if decision not in ("accepted", "rejected"):
        raise ValueError(f"unknown decision {decision!r}")
    url = os.environ.get("APP_DATABASE_URL")
    if not url:
        raise FriendlyError("The site isn't connected to its database yet. Please check back soon.")
    note = (note or "").strip()[:MAX_NOTE_CHARS] or None
    try:
        # Not read only (this is the one write); the connection commits when the block ends.
        with psycopg.connect(url, connect_timeout=10, prepare_threshold=None) as conn:
            cur = conn.execute(
                "update agent_proposals set status = %s, reviewed_at = now(), reviewer_note = %s "
                "where proposal_id = %s and status = 'pending'",
                (decision, note, int(proposal_id)),
            )
            return cur.rowcount == 1
    except psycopg.OperationalError:
        log.exception("Database connection failed")
        raise FriendlyError("We couldn't reach the database just now. Please try again.") from None
    except psycopg.Error:
        log.exception("Review update failed")
        raise FriendlyError("The review couldn't be saved. Please try again later.") from None


# Not cached: a review or a new run must show up right away.
def load_proposals():
    return _run(
        """
        select proposal_id, run_id, created_at, content, evidence, status, reviewed_at, reviewer_note
        from agent_proposals
        order by (status = 'pending') desc, created_at desc
        limit %s
        """,
        (PROPOSALS_SHOWN,),
    )


def load_runs():
    return _run(
        """
        select r.run_id, r.started_at, r.status, r.goal, r.cost_usd,
               (select count(*) from jsonb_array_elements(r.steps) s where s ->> 'type' = 'model') as model_calls,
               (select count(*) from agent_proposals p where p.run_id = r.run_id) as proposals
        from agent_runs r
        order by r.started_at desc
        limit %s
        """,
        (RUNS_SHOWN,),
    )


def load_runs_last_day():
    return _run("select count(*) as n from agent_runs where started_at > now() - interval '24 hours'")


def load_run_steps(run_id):
    return _run("select steps from agent_runs where run_id = %s", (int(run_id),))


def focus_of(goal):
    """The user's focus from a run's goal ("" for the standard review)."""
    marker = "User's focus:"
    return goal.split(marker, 1)[1].strip() if marker in (goal or "") else ""


def _arguments(arguments):
    return ", ".join(f"{key}={json.dumps(value)}" for key, value in sorted((arguments or {}).items()))


def step_line(step):
    """One trace entry as one line of markdown (used live during a run and in saved traces)."""
    kind = step.get("type")
    if kind == "model":
        asked = ", ".join(f"`{t['name']}`" for t in step.get("tool_requests", []))
        cost = f"${step.get('cost_so_far', 0):.4f} so far"
        if asked:
            return f"**Step {step['step']}:** the model asked for {asked} · {cost}"
        return f"**Step {step['step']}:** the model finished · {cost}"
    if kind == "tool":
        call = f"`{step['name']}({_arguments(step.get('arguments'))})`"
        if step.get("error"):
            return f"↳ {call} → error: {plain(step['error'])}"
        return f"↳ {call} → {step.get('row_count', 0)} rows"
    if kind == "proposal_saved":
        numbers = ", ".join(step["evidence"]["application_numbers"])
        return f"✅ Saved proposal {step['proposal_id']} (applications {numbers})"
    if kind == "proposal_rejected":
        return f"⛔ Proposal rejected by the evidence check: {plain(step.get('reason'))}"
    if kind == "stop":
        return f"■ {plain(step.get('reason'))}"
    return f"⚠️ {plain(step.get('error') or kind)}"


def agent_trace(steps, title):
    """Every step of one run: what the model asked for and said, what each tool returned."""
    with st.expander(title):
        for step in steps or []:
            st.markdown(step_line(step))
            if step.get("type") == "model" and step.get("text"):
                st.caption(plain(step["text"]))
            if step.get("type") == "tool" and step.get("result") is not None:
                st.json(step["result"], expanded=False)
        st.caption("The full trace as saved in agent_runs.steps:")
        st.json(steps or [], expanded=False)


def decide(proposal_id, decision, note):
    try:
        changed = review_proposal(proposal_id, decision, note)
    except FriendlyError as err:
        st.session_state["agent_flash"] = ("warning", str(err))
    else:
        if changed:
            st.session_state["agent_flash"] = ("success", f"Proposal {proposal_id} {decision}.")
        else:
            st.session_state["agent_flash"] = ("info", f"Proposal {proposal_id} was already reviewed.")
    st.rerun()


def proposal_card(row):
    with st.container(border=True):
        st.markdown(
            f"**Proposal {row.proposal_id}** · {STATUS_BADGES.get(row.status, row.status)} · "
            f"run {row.run_id} · {local_time(row.created_at)}"
        )
        st.markdown(plain(row.content))
        evidence = row.evidence if isinstance(row.evidence, dict) else {}
        numbers = evidence.get("application_numbers", [])
        st.caption("Evidence: application " + ", ".join(numbers) if numbers else "Evidence: none recorded")
        with st.expander("Evidence details: the tool calls behind this proposal"):
            for call in evidence.get("tool_calls", []):
                st.markdown(
                    f"- `{call['application_number']}` was returned by trace step {call['step']}: "
                    f"`{call['name']}({_arguments(call.get('arguments'))})`"
                )
        if numbers:
            with st.expander("RFP documents for this proposal"):
                for number in numbers:
                    if len(numbers) > 1:
                        st.markdown(f"**Application {number}**")
                    show_documents(number)
        if row.status == "pending":
            note = st.text_input("Note (optional)", key=f"note_{row.proposal_id}", max_chars=MAX_NOTE_CHARS)
            accept, reject, _ = st.columns([1, 1, 4])
            if accept.button("Accept", key=f"accept_{row.proposal_id}", type="primary"):
                decide(row.proposal_id, "accepted", note)
            if reject.button("Reject", key=f"reject_{row.proposal_id}"):
                decide(row.proposal_id, "rejected", note)
        else:
            reviewed = local_time(row.reviewed_at) if pd.notna(row.reviewed_at) else "unknown time"
            note = f" · Note: {plain(row.reviewer_note)}" if row.reviewer_note else ""
            st.caption(f"{row.status.title()} {reviewed}{note}")


def agent_view():
    st.subheader("Prospect agent")
    st.caption(
        f"{agent.TASK} It only proposes: you accept or reject each proposal below, and it never contacts "
        f"anyone. Limits per run: {agent.MAX_STEPS} steps, ${agent.MAX_COST_USD:.2f}, {agent.MAX_SECONDS} seconds."
    )

    # 1. Run
    used = st.session_state.setdefault("agent_runs_used", 0)
    remaining = MAX_AGENT_RUNS_PER_SESSION - used
    with st.form("agent_run"):
        focus = st.text_input(
            "Optional focus",
            max_chars=agent.MAX_FOCUS_CHARS,
            placeholder="For example: Kansas only, or bids that accept any manufacturer",
        )
        clicked = st.form_submit_button("Run agent", type="primary", disabled=remaining <= 0)
    st.caption(f"{remaining} of {MAX_AGENT_RUNS_PER_SESSION} agent runs left this session.")
    recent = safe(load_runs_last_day)
    if recent is not None and not recent.empty:
        # The real limit: counted in the database, so a page refresh doesn't reset it (red-team R13).
        used = int(recent.iloc[0]["n"])
        st.caption(f"{used} of {agent.MAX_RUNS_PER_DAY} runs used in the last 24 hours (all users).")
    if clicked and remaining > 0:
        st.session_state["agent_runs_used"] = used + 1
        with st.status("Running the agent...", expanded=True) as progress:
            result = agent.run_agent(focus, on_step=lambda step: st.markdown(step_line(step)))
            done = result.status in ("completed", "declined")
            label = result.message
            if result.run_id is not None:
                label += f" (run {result.run_id} · ${result.cost_usd:.4f} · {result.seconds:.0f} s)"
            progress.update(label=label, state="complete" if done else "error", expanded=False)
        st.session_state["agent_last"] = result
    last = st.session_state.get("agent_last")
    if last is not None and last.run_id is not None:
        if last.summary:
            st.markdown(f"**Agent's summary (run {last.run_id}):** {plain(last.summary)}")
        agent_trace(last.steps, f"Trace of run {last.run_id}")
    elif last is not None:
        st.warning(last.message)

    # 2. Review
    st.markdown("#### Review proposals")
    flash = st.session_state.pop("agent_flash", None)
    if flash:
        getattr(st, flash[0])(flash[1])
    proposals = safe(load_proposals)
    if proposals is not None:
        if proposals.empty:
            st.info("No proposals yet. Run the agent above.")
        for row in proposals.itertuples():
            proposal_card(row)

    # 3. Recent runs
    st.markdown("#### Recent runs")
    runs = safe(load_runs)
    if runs is None or runs.empty:
        st.caption("No runs yet.")
        return
    # Every value is text: a table column must hold one type, or Streamlit logs an Arrow error.
    table = pd.DataFrame(
        {
            "Run": runs["run_id"].astype(str),
            "Started": runs["started_at"].map(local_time),
            "Focus": runs["goal"].map(focus_of).replace("", "(standard review)"),
            "Status": runs["status"],
            "Model calls": runs["model_calls"].astype(str),
            "Proposals": runs["proposals"].astype(str),
            "Cost": runs["cost_usd"].map(lambda cost: f"${float(cost):.4f}"),
        }
    )
    st.dataframe(table, hide_index=True)
    chosen = st.selectbox("Open a run's trace", runs["run_id"].tolist(), format_func=lambda run: f"Run {run}")
    steps = safe(load_run_steps, chosen)
    if steps is not None and not steps.empty:
        agent_trace(steps.iloc[0]["steps"], f"Trace of run {chosen}")


def about():
    with st.expander("About this site"):
        st.markdown(
            "**What it is.** A lead-finding tool for NexTech Consulting LLC, an IT and electrical services "
            "company in Oklahoma. It lists E-Rate FCC Form 470 filings, where schools and libraries ask "
            "vendors to bid on internet service and network equipment, from towns about an hour from Alva, OK.\n\n"
            "**Where the data comes from.** E-Rate FCC Form 470 Tool Data (dataset jt8s-3q52), published by the "
            "Universal Service Administrative Company (USAC) on "
            "[USAC Open Data](https://opendata.usac.org/d/jt8s-3q52) as Public Domain. "
            "This site is not affiliated with or endorsed by USAC. Contact details from the "
            "filings are deliberately not shown here; use the official form on USAC's site to respond to a bid.\n\n"
            f"**How fresh it is.** USAC updates the dataset daily. This site copies it every 12 hours, and pages "
            f"are cached for up to {CACHE_TTL_SECONDS // 60} minutes. The banner at the top shows the age of the "
            f"data; it turns orange if the data is older than {FRESHNESS_HOURS:.0f} hours.\n\n"
            "**Student project.** Built for BSAD 6153 AI Implementations at Newman University. "
            "It runs on a free hosting plan that sleeps when idle, so the first visit can take about a minute."
        )


def footer():
    st.markdown(
        '<hr class="nt-rule"><span class="nt-muted">Data: E-Rate FCC Form 470 Tool Data, Universal Service '
        "Administrative Company (USAC), opendata.usac.org. Public Domain. Not affiliated with or endorsed by USAC. "
        "&copy; NexTech Consulting LLC. A student project.</span>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------
header()
freshness_banner()
if signed_in():
    chat_tab, agent_tab = st.tabs(["Ask the data", "Prospect agent"])
    with chat_tab:
        chat_view()
    with agent_tab:
        agent_view()
    st.divider()
selected_application = near_me_view()
st.divider()
detail_view(selected_application)
about()
footer()
