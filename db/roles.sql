-- db/roles.sql: who may do what in your database (Week 2, extended in Week 6).
--
-- NEVER PUT A PASSWORD IN THIS FILE. It is committed to GitHub.
-- Create each role here without a password, then set the password separately
-- in the Supabase SQL editor (and nowhere in your repository):
--
--     alter role app_reader with password '...long random password...';
--
-- Then put the role's connection string in .env as APP_DATABASE_URL.
--
-- Safe to run more than once: the role is created only if it doesn't exist yet,
-- and repeating a GRANT changes nothing. Run the whole file again whenever you add a table.

-- ---------------------------------------------------------------------------
-- Week 3: app_reader, the read-only role for the golden-question checker,
-- website (Milestone 4), and chatbot (Milestone 5).
-- ---------------------------------------------------------------------------
do $$
begin
    if not exists (select from pg_roles where rolname = 'app_reader') then
        create role app_reader login;
    end if;
end
$$;

-- Lets the role see that the tables in the public schema exist. Without it, every query fails.
grant usage on schema public to app_reader;

-- Read-only access to the data tables. No INSERT, UPDATE, DELETE, or TRUNCATE is granted,
-- so any attempt to change data fails with "permission denied".
grant select on applicants, applications, service_requests, rfp_documents to app_reader;

-- Row Level Security (RLS) is switched on for these tables in Supabase. With RLS on, a role
-- sees only the rows a policy allows, and with no policy it silently sees zero rows (no error).
-- These policies let app_reader read every row. We keep RLS on rather than turning it off:
-- Supabase's built-in anon and authenticated roles have no policy, so they still see nothing
-- if the Data API is ever switched back on. The sync connects as postgres, which skips RLS.
-- "drop policy if exists" first keeps this file safe to run again.
drop policy if exists app_reader_select on applicants;
create policy app_reader_select on applicants for select to app_reader using (true);
drop policy if exists app_reader_select on applications;
create policy app_reader_select on applications for select to app_reader using (true);
drop policy if exists app_reader_select on service_requests;
create policy app_reader_select on service_requests for select to app_reader using (true);
drop policy if exists app_reader_select on rfp_documents;
create policy app_reader_select on rfp_documents for select to app_reader using (true);

-- sync_runs (Part C): app_reader may read the run log; only the sync (as postgres) writes to it.
grant select on sync_runs to app_reader;
drop policy if exists app_reader_select on sync_runs;
create policy app_reader_select on sync_runs for select to app_reader using (true);

-- Stops a runaway query (for example, one a chatbot wrote) from tying up the database.
alter role app_reader set statement_timeout = '15s';

-- ---------------------------------------------------------------------------
-- Week 6 (Milestone 6): agent_writer, the agent's own role. See docs/agent_design.md.
-- Set its password in the SQL editor (alter role agent_writer with password '...';) and put
-- its connection string in .env as AGENT_DATABASE_URL. Never in this file.
--
-- What it can do: read the data, record its own runs, and create proposals.
-- What it can't do: change your data, or approve a proposal. It has no UPDATE on
-- agent_proposals at all, and it may INSERT only run_id, content, and evidence, so status
-- always takes its default, 'pending'. The identity columns need no sequence grants.
-- ---------------------------------------------------------------------------
do $$
begin
    if not exists (select from pg_roles where rolname = 'agent_writer') then
        create role agent_writer login;
    end if;
end
$$;

grant usage on schema public to agent_writer;

-- Read: the data tables, the sync log (for freshness), and its own two tables.
grant select on applicants, applications, service_requests, rfp_documents, sync_runs,
                agent_runs, agent_proposals to agent_writer;

-- Write its own run log. UPDATE is limited to the columns that change during a run,
-- so it can't rewrite a run's goal or start time afterwards.
grant insert (goal) on agent_runs to agent_writer;
grant update (finished_at, status, steps, tokens_in, tokens_out, cost_usd) on agent_runs to agent_writer;

-- Create proposals: these three columns only.
grant insert (run_id, content, evidence) on agent_proposals to agent_writer;

-- RLS policies for agent_writer (without them it would silently see zero rows).
drop policy if exists agent_writer_select on applicants;
create policy agent_writer_select on applicants for select to agent_writer using (true);
drop policy if exists agent_writer_select on applications;
create policy agent_writer_select on applications for select to agent_writer using (true);
drop policy if exists agent_writer_select on service_requests;
create policy agent_writer_select on service_requests for select to agent_writer using (true);
drop policy if exists agent_writer_select on rfp_documents;
create policy agent_writer_select on rfp_documents for select to agent_writer using (true);
drop policy if exists agent_writer_select on sync_runs;
create policy agent_writer_select on sync_runs for select to agent_writer using (true);

drop policy if exists agent_writer_select on agent_runs;
create policy agent_writer_select on agent_runs for select to agent_writer using (true);
drop policy if exists agent_writer_insert on agent_runs;
create policy agent_writer_insert on agent_runs for insert to agent_writer with check (true);
drop policy if exists agent_writer_update on agent_runs;
create policy agent_writer_update on agent_runs for update to agent_writer using (true) with check (true);

drop policy if exists agent_writer_select on agent_proposals;
create policy agent_writer_select on agent_proposals for select to agent_writer using (true);
-- Belt and braces: even if a grant were widened by mistake, a new proposal must be pending.
drop policy if exists agent_writer_insert on agent_proposals;
create policy agent_writer_insert on agent_proposals for insert to agent_writer
    with check (status = 'pending' and reviewed_at is null);

alter role agent_writer set statement_timeout = '15s';

-- ---------------------------------------------------------------------------
-- Week 6: app_reader's review grants. The website's only write, and only the review columns.
-- ---------------------------------------------------------------------------
grant select on agent_runs, agent_proposals to app_reader;
grant update (status, reviewed_at, reviewer_note) on agent_proposals to app_reader;

drop policy if exists app_reader_select on agent_runs;
create policy app_reader_select on agent_runs for select to app_reader using (true);
drop policy if exists app_reader_select on agent_proposals;
create policy app_reader_select on agent_proposals for select to app_reader using (true);
-- A review must end in a decision: the website can't set a proposal back to pending.
drop policy if exists app_reader_review on agent_proposals;
create policy app_reader_review on agent_proposals for update to app_reader
    using (true) with check (status in ('accepted', 'rejected'));
