-- db/schema.sql: E-Rate Form 470 lead database (Milestone 2).
--
-- Four tables, parent to child:
--   applicants  1 ── many  applications  1 ── many  service_requests  1 ── many  rfp_documents
--
-- Source: USAC Open Data, E-Rate FCC Form 470 (dataset jt8s-3q52). See docs/data_dictionary.md.
-- Every table keeps the source's natural ID under a UNIQUE constraint and uses an identity
-- column we generate as its primary key. sync_runs (Week 3) logs every sync; Week 6 adds agent tables.
--
-- Run once against an empty database (Supabase SQL editor, or psql "$DATABASE_URL" -f db/schema.sql).

-- ---------------------------------------------------------------------------
-- applicants: one billed entity (school district, school, library, library system, consortium)
-- ---------------------------------------------------------------------------
create table applicants (
    applicant_id          bigint generated always as identity primary key,
    billed_entity_number  text not null unique                 -- USAC's BEN, the natural ID
        check (billed_entity_number ~ '^[0-9]+$'),
    name                  text not null,
    applicant_type        text not null
        check (applicant_type in ('School District', 'School', 'Library', 'Library System', 'Consortium')),
    address_1             text,
    city                  text not null,
    state                 text not null check (state ~ '^[A-Z]{2}$'),
    zip                   text not null check (zip ~ '^[0-9]{5}$'),   -- always 5 digits in the source
    phone                 text,
    first_seen_at         timestamptz not null default now(),
    last_updated_at       timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- applications: one Form 470 filing. When USAC has both an Original and a Current
-- version of a form, we keep one row: Current if it exists, otherwise Original.
-- form_version records which one we kept.
-- ---------------------------------------------------------------------------
create table applications (
    application_id               bigint generated always as identity primary key,
    application_number           text not null unique           -- natural ID of the filing
        check (application_number ~ '^[0-9]+$'),
    applicant_id                 bigint not null references applicants (applicant_id),
    form_version                 text not null check (form_version in ('Original', 'Current')),
    form_nickname                text,
    funding_year                 integer not null check (funding_year between 2016 and 2100),
    status                       text not null check (status in ('Certified', 'Canceled')),
    -- The source sends these without a time zone; USAC times are US Eastern, and load.py converts them.
    certified_at                 timestamptz not null,
    last_modified_at             timestamptz not null,
    -- The bidding deadline. Stored exactly as USAC sends it, never computed (data_quality.md, Finding 5),
    -- but it can never come earlier than the 28-day minimum after certification.
    allowable_contract_date      date not null,
    number_of_eligible_entities  integer not null check (number_of_eligible_entities >= 0),
    -- Contact for bidders. Personal data: read only through limited roles later.
    contact_name                 text not null,
    contact_email                text not null check (contact_email like '%_@_%'),
    contact_phone                text not null,
    -- Packed as {name|registration number|phone|email}; missing when filed without a consultant.
    consulting_firm_data         text,
    category_one_description     text,
    category_two_description     text,
    first_seen_at                timestamptz not null default now(),
    last_updated_at              timestamptz not null default now(),
    check (allowable_contract_date >= (certified_at at time zone 'America/New_York')::date + 28),
    check (last_modified_at >= certified_at)
);

-- ---------------------------------------------------------------------------
-- service_requests: one requested line item on one application (e.g. 3 switches).
-- The API's service_request_id is only a line number within an application, so it is
-- stored as usac_line_number and is unique together with the application.
-- Canceled forms have no service requests.
-- ---------------------------------------------------------------------------
create table service_requests (
    service_request_id    bigint generated always as identity primary key,
    application_id        bigint not null references applications (application_id) on delete cascade,
    usac_line_number      integer not null check (usac_line_number > 0),  -- USAC's "service_request_id"
    service_category      text not null check (service_category in ('Category 1', 'Category 2')),
    service_type          text not null
        check (service_type in (
            'Data Transmission and/or Internet Access',
            'Internal Connections',
            'Basic Maintenance of Internal Connections',
            'Managed Internal Broadband Services'
        )),
    function              text not null,
    quantity              integer check (quantity >= 0),        -- arrives as text; load.py converts it
    unit                  text,
    manufacturer          text,                                 -- always empty on Category 1 lines
    other_manufacturer    text,
    minimum_capacity      text,                                 -- e.g. '50.00 Mbps' (Category 1 only)
    maximum_capacity      text,
    installation_initial  boolean,
    rfp_attachment_count  integer not null default 0 check (rfp_attachment_count >= 0),
    first_seen_at         timestamptz not null default now(),
    last_updated_at       timestamptz not null default now(),
    unique (application_id, usac_line_number),
    -- A quantity always has a unit. (A unit without a quantity does occur: 4 FY2026 requests
    -- give a unit such as 'Feet' and leave the amount blank.)
    constraint quantity_has_unit check (quantity is null or unit is not null)
);

-- ---------------------------------------------------------------------------
-- rfp_documents: one RFP attachment on one service request. Splitting these out
-- removes the row multiplication in the API data (one API row per attachment).
-- ---------------------------------------------------------------------------
create table rfp_documents (
    rfp_document_id     bigint generated always as identity primary key,
    service_request_id  bigint not null references service_requests (service_request_id) on delete cascade,
    url                 text not null check (url like 'https://%'),
    uploaded_at         timestamptz,
    first_seen_at       timestamptz not null default now(),
    last_updated_at     timestamptz not null default now(),
    unique (service_request_id, url)
);

-- Indexes for the joins and time filters the business queries use.
create index applications_applicant_id_idx on applications (applicant_id);
create index applications_allowable_contract_date_idx on applications (allowable_contract_date);
create index service_requests_application_id_idx on service_requests (application_id);
create index rfp_documents_service_request_id_idx on rfp_documents (service_request_id);

-- ---------------------------------------------------------------------------
-- sync_runs (Milestone 3): one row per run of ingest/sync.py.
--
-- sync.py inserts the row as 'failed' with "did not finish" when the run STARTS, then updates it
-- when the run ends. So a run that crashes or is stopped halfway still leaves a truthful row
-- (failed, finished_at empty) instead of no row at all.
--
-- watermark: the newest last_modified_at this run saw from USAC. The next run asks only for
-- records modified since the watermark of the last successful run.
--
-- If your database already has the four tables above, run only this block (from "create table
-- sync_runs" to the end) in the Supabase SQL editor, then run db/roles.sql again.
-- ---------------------------------------------------------------------------
create table sync_runs (
    run_id            bigint generated always as identity primary key,
    started_at        timestamptz not null default now(),
    finished_at       timestamptz,
    status            text not null check (status in ('success', 'partial', 'failed')),
    trigger           text not null check (trigger in ('schedule', 'manual')),
    records_fetched   integer not null default 0 check (records_fetched >= 0),   -- API rows downloaded
    records_inserted  integer not null default 0 check (records_inserted >= 0),  -- new rows, all tables
    records_updated   integer not null default 0 check (records_updated >= 0),   -- rows that changed
    records_deleted   integer not null default 0 check (records_deleted >= 0),   -- lines removed at the source
    watermark         timestamptz,
    error_message     text,                                                       -- never contains secrets
    check (finished_at is null or finished_at >= started_at)
);

-- The status query and the watermark lookup both look for the newest successful run.
create index sync_runs_status_started_at_idx on sync_runs (status, started_at desc);

-- Same protection as the data tables: Row Level Security on, readable only through policies.
alter table sync_runs enable row level security;

-- ---------------------------------------------------------------------------
-- Agent tables (Milestone 6). See docs/agent_design.md.
--
-- agent_runs: one row per click of "Run agent". The agent inserts the row as 'running' when the
-- run starts and updates it as it goes, so a run that crashes still leaves a row and its trace.
-- agent_proposals: what the agent suggests. Every proposal starts 'pending'; only a person,
-- through the website's review page (app_reader), can accept or reject it.
--
-- If your database already has the tables above, run only this block (from "create table
-- agent_runs" to the end) in the Supabase SQL editor, then run db/roles.sql again.
-- ---------------------------------------------------------------------------
create table agent_runs (
    run_id       bigint generated always as identity primary key,
    started_at   timestamptz not null default now(),
    finished_at  timestamptz,
    status       text not null default 'running'
                 check (status in ('running', 'completed', 'declined',
                                   'stopped_steps', 'stopped_cost', 'stopped_time', 'failed')),
    goal         text not null check (length(goal) between 1 and 1000),
    steps        jsonb not null default '[]'::jsonb check (jsonb_typeof(steps) = 'array'),  -- full trace
    tokens_in    integer not null default 0 check (tokens_in >= 0),
    tokens_out   integer not null default 0 check (tokens_out >= 0),
    cost_usd     numeric(10, 6) not null default 0 check (cost_usd >= 0),
    check (finished_at is null or finished_at >= started_at),
    check ((status = 'running') = (finished_at is null))   -- finished runs have an end time
);

create table agent_proposals (
    proposal_id    bigint generated always as identity primary key,
    run_id         bigint not null references agent_runs (run_id),
    created_at     timestamptz not null default now(),
    content        text not null check (length(content) between 1 and 4000),
    evidence       jsonb not null check (jsonb_typeof(evidence) = 'object'),  -- record IDs + tool calls
    status         text not null default 'pending' check (status in ('pending', 'accepted', 'rejected')),
    reviewed_at    timestamptz,
    reviewer_note  text check (length(reviewer_note) <= 1000),
    check ((status = 'pending') = (reviewed_at is null))  -- a decision always has a time, and only a decision
);

-- The review page lists proposals newest first and by run.
create index agent_runs_started_at_idx on agent_runs (started_at desc);
create index agent_proposals_run_id_idx on agent_proposals (run_id);
create index agent_proposals_status_created_at_idx on agent_proposals (status, created_at desc);

alter table agent_runs enable row level security;
alter table agent_proposals enable row level security;

-- ---------------------------------------------------------------------------
-- Daily run limit (Milestone 6, Part F, red-team R13): at most 40 agent runs in any 24 hours.
-- The website's per-session limit resets when the page is refreshed; this one can't be reset by any
-- visitor. app/agent.py checks the same number first (MAX_RUNS_PER_DAY) so a refusal is friendly and
-- costs nothing; this trigger is the backstop if that check is ever skipped. Only the table owner
-- (postgres) can drop it; agent_writer can't. Keep 40 in step with MAX_RUNS_PER_DAY.
--
-- If your database already has the agent tables, run only this block in the Supabase SQL editor.
-- ---------------------------------------------------------------------------
create or replace function agent_runs_daily_limit() returns trigger
language plpgsql
set search_path = public
as $$
begin
    if (select count(*) from agent_runs where started_at > now() - interval '24 hours') >= 40 then
        raise exception 'agent daily run limit reached (40 runs in 24 hours)'
            using errcode = 'check_violation';
    end if;
    return new;
end
$$;

drop trigger if exists agent_runs_daily_limit on agent_runs;
create trigger agent_runs_daily_limit
    before insert on agent_runs
    for each row execute function agent_runs_daily_limit();
