# App verification (Milestone 4, Part B2 and B3)

## Part B2: three numbers, checked against Supabase

For each check: write down what the site shows, run the SQL in the Supabase SQL editor, paste the result,
and say whether they match. If they don't, explain why and what I changed.

Run all three within the same hour as the site screenshot, or the site's 1-hour cache can explain a difference.

### Check 1: "Open for bidding now" (summary card, all towns selected)

- **Site shows:** ___ (screenshot/time: ___)
- **SQL:**

```sql
select count(*) as open_now
from applications a
join applicants ap on ap.applicant_id = a.applicant_id
where upper(ap.city) || ', ' || ap.state in (
        'ALVA, OK','WAYNOKA, OK','CHEROKEE, OK','BURLINGTON, OK','ALINE, OK','FAIRVIEW, OK','ENID, OK',
        'KREMLIN, OK','LAHOMA, OK','DRUMMOND, OK','RINGWOOD, OK','WOODWARD, OK','BUFFALO, OK','SEILING, OK',
        'MEDICINE LODGE, KS','KIOWA, KS','COLDWATER, KS')
  and a.status = 'Certified'
  and a.certified_at >= now() - interval '12 months'
  and a.allowable_contract_date >= (now() at time zone 'America/Chicago')::date;
```

- **Supabase result:** ___
- **Match?** ___

### Check 2: "Filed in the last 12 months" vs. my Milestone 2 query Q5

- **Site shows:** ___
- **SQL:** run Q5 from `db/queries.sql` unchanged and count its rows. Then run:

```sql
select a.status, count(*)
from applications a
join applicants ap on ap.applicant_id = a.applicant_id
where upper(ap.city) || ', ' || ap.state in (
        'ALVA, OK','WAYNOKA, OK','CHEROKEE, OK','BURLINGTON, OK','ALINE, OK','FAIRVIEW, OK','ENID, OK',
        'KREMLIN, OK','LAHOMA, OK','DRUMMOND, OK','RINGWOOD, OK','WOODWARD, OK','BUFFALO, OK','SEILING, OK',
        'MEDICINE LODGE, KS','KIOWA, KS','COLDWATER, KS')
  and a.certified_at >= now() - interval '12 months'
group by a.status;
```

- **Supabase result:** Q5 rows = ___ · Certified = ___ · Canceled = ___
- **Match?** ___ (Expected difference: the site hides Canceled forms; Q5 does not. Explain what you find.)

### Check 3: "Days left" and "RFP docs" for one application

- **Application chosen:** # ___ · **Site shows:** days left ___, RFP docs ___
- **SQL:** (put the application number in both places)

```sql
select a.application_number,
       a.allowable_contract_date,
       a.allowable_contract_date - (now() at time zone 'America/Chicago')::date as days_left_oklahoma,
       a.allowable_contract_date - current_date                                  as days_left_utc,
       (select count(distinct d.url)
          from rfp_documents d
          join service_requests sr on sr.service_request_id = d.service_request_id
         where sr.application_id = a.application_id)                             as rfp_documents,
       (select sum(sr.rfp_attachment_count) from service_requests sr
         where sr.application_id = a.application_id)                             as rfp_attachment_count_sum
from applications a
where a.application_number = '___';
```

- **Supabase result:** ___
- **Match?** ___ (Note: after 6 PM in Oklahoma, `days_left_utc` is one day less than the site, because UTC is
  already tomorrow. And `rfp_attachment_count_sum` can be larger than the document count when one file is
  attached to several lines. Explain whichever you see.)

## Part B3: read-only check with the deployed app's credentials

Run from the project folder, with the virtual environment active. It uses `APP_DATABASE_URL` from `.env`,
the same value entered in Render, and tries one harmless insert:

```bash
python scripts/check_readonly.py
```

- **Output:** ___
- **Result:** the write failed with `permission denied` ✔ / ✘
