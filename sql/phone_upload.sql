-- Automatic Apple Watch upload from the iPhone Shortcut.
-- Run once in Supabase -> SQL Editor (safe to run again).
--
-- The Shortcut calls:
--   POST https://<project-ref>.supabase.co/rest/v1/rpc/submit_activity
--   header  apikey: <publishable key>
--   JSON    {"p_token": "<phone link code>", "p_csv": "date,steps,exercise_minutes\n2026-10-20,8432,35\n..."}
--
-- The phone link code is created on the app's Account page; only its SHA-256
-- hash is stored. A wrong/missing code saves nothing (and isn't logged: there is
-- no user to log it for). Every call with a valid code is logged in phone_uploads.
-- The function can only write activity days for the user who owns the code, and nothing else in the
-- database is reachable through the public API (row-level security, below).
--
-- ---------------------------------------------------------------------------
-- WHAT THIS FILE IS, IN PLAIN WORDS
--
-- This is not Python: it is SQL that runs INSIDE the Supabase database.
-- You paste it once into Supabase -> SQL Editor and press Run. It creates:
--   * 2 tables for the phone link:  phone_upload_tokens (the hashed codes)
--                                    and phone_uploads (the upload log)
--   * the function submit_activity()  <- the iPhone Shortcut calls this every night
--   * 2 tables for weight tracking:  body_profiles and body_weights
--   * the function submit_weight()    <- optional weight upload from the iPhone
--
-- WHY THE PHONE TALKS TO THE DATABASE DIRECTLY (not to the Streamlit app):
--   Streamlit can show pages, but it cannot receive messages sent to it by
--   a phone. So the database itself offers a "mailbox": a function that
--   anyone may call over the internet, but which only accepts a correct
--   link code, checks every value, and can only write that code-owner's days.
--
-- HOW IT CONNECTS TO THE REST OF THE PROJECT:
--   * The link code is CREATED in Python: storage.py create_phone_token()
--     (Sara's file), called from the Account & sharing page. Python stores the
--     hash in phone_upload_tokens; this file checks the code against it.
--   * Saved days go into the activity_days table (created in sql/schema.sql,
--     Sara's file). The app then reads them through storage.py and judges
--     them with activity.py (Latifa).
--   * The upload log (phone_uploads) is read by the Apple Watch page, which
--     calls activity.sync_health() to show "Automatic sync is working" etc.
--   * tests/test_phone_upload.py runs this file on a real PostgreSQL database
--     and checks every rule below.
--
-- SQL WORDS USED BELOW:
--   create table if not exists ... -> make a table only if it isn't there yet,
--                                     so running the file twice is safe.
--   primary key   -> the column that identifies each row (no duplicates).
--   references    -> this column must match a row in another table (users).
--   row level security -> a database lock; with no rules added, the public
--                     internet key can't read or change these tables at all.
-- ---------------------------------------------------------------------------

-- Table 1: one link code per user. We store only the HASH of the code
-- (a one-way scramble), so even someone who reads this table can't recover
-- the code and pretend to be the user's phone.
create table if not exists phone_upload_tokens (
    user_id       varchar(255) primary key references users(user_id),
    token_hash    varchar(64)  not null unique,
    created_at    timestamptz  not null,
    last_used_at  timestamptz
);
alter table phone_upload_tokens enable row level security;

-- Upload history: one row per call from the Shortcut (kept 90 days), so the
-- app's Apple Watch page can show "Last synced" and flag missed nights.
-- (One row = one run of the Shortcut, not one day. Each run carries 14 days.)
create table if not exists phone_uploads (
    id            serial primary key,               -- automatic row number
    user_id       varchar(255) not null references users(user_id),
    received_at   timestamptz  not null,            -- when the upload arrived
    status        varchar(16)  not null,      -- 'ok' | 'partial' | 'empty' | 'error'
    rows_received integer      not null default 0,  -- rows the phone sent
    rows_saved    integer      not null default 0,  -- rows that passed the checks
    rows_skipped  integer      not null default 0,  -- rows rejected as bad
    days_worn     integer      not null default 0,  -- saved days with 1,000+ steps
    first_day     date,                             -- oldest date in this upload
    last_day      date,                             -- newest date in this upload
    message       varchar(200)                      -- short note shown to the user
);
create index if not exists ix_phone_uploads_user_id on phone_uploads(user_id);  -- speeds up "this user's uploads"
alter table phone_uploads enable row level security;

-- ===========================================================================
-- submit_activity(): what the iPhone Shortcut calls every night.
--   p_token = the user's link code, p_csv = the CSV text of the last 14 days.
--   "security definer" = the function runs with the database owner's rights,
--   so it can write to locked tables even though the caller (the public key)
--   can't touch them directly. The checks inside are therefore the only way in.
-- ===========================================================================
create or replace function public.submit_activity(p_token text, p_csv text)
returns json
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  -- Working variables (v_ = "variable"). Counters start at 0.
  v_user    text;
  v_line    text;
  v_cols    text[];
  v_n       integer;
  v_date_txt  text;
  v_steps_txt text;
  v_min_txt   text;
  v_date    date;
  v_steps   integer;
  v_minutes double precision;
  v_rows    integer := 0;
  v_saved   integer := 0;
  v_skipped integer := 0;
  v_worn    integer := 0;
  v_first   date;
  v_last    date;
  v_status  text;
  v_msg     text;
begin
  -- Check 1: refuse an obviously wrong request (no code, too-short code, no data).
  if p_token is null or length(p_token) < 20 or p_csv is null then
    raise exception 'Invalid request' using errcode = '28000';
  end if;
  -- Check 2: hash the code the phone sent and look for the same hash.
  -- If found, we now know WHICH user this upload belongs to.
  select user_id into v_user
    from phone_upload_tokens
   where token_hash = encode(sha256(convert_to(p_token, 'UTF8')), 'hex');
  if v_user is null then
    -- Wrong or revoked code: stop. Nothing is saved.
    raise exception 'Unknown phone link code' using errcode = '28000';
  end if;

  -- From here on the user is known, so problems are logged (and returned)
  -- instead of raised: a raised error would roll the log row back too.
  if length(p_csv) > 20000 then
    -- Far bigger than 14 days of data: refuse, but record why in the log.
    insert into phone_uploads (user_id, received_at, status, message)
    values (v_user, now(), 'error', 'File too large');
    return json_build_object('saved', 0, 'skipped', 0, 'error', 'File too large');
  end if;

  -- Go through the CSV one line at a time (\r removed, split on new lines).
  foreach v_line in array regexp_split_to_array(replace(p_csv, E'\r', ''), E'\n') loop
    v_line := btrim(v_line);                     -- trim spaces
    continue when v_line = '' or lower(v_line) like 'date,%';   -- skip blank lines and the header
    v_rows := v_rows + 1;
    exit when v_rows > 60;                       -- a 14/28-day export is far below this
    begin
      -- Tolerant of what iPhone Shortcuts produces: thousands separators in
      -- the step count ("8,432" -> extra column), decimals ("35.0"), spaces,
      -- and an empty exercise value on days without exercise data (-> 0).
      v_cols := string_to_array(v_line, ',');
      v_n := array_length(v_cols, 1);
      if v_n < 3 or v_n > 5 then
        raise exception 'unexpected number of columns';
      end if;
      -- Column 1 = date; the LAST column = exercise minutes; everything in
      -- between is the step count (glued back together if "8,432" was split).
      v_date_txt := btrim(v_cols[1]);
      v_steps_txt := regexp_replace(array_to_string(v_cols[2:v_n - 1], ''), '[^0-9.\-]', '', 'g');
      v_min_txt := regexp_replace(v_cols[v_n], '[^0-9.\-]', '', 'g');
      if v_date_txt !~ '^\d{4}-\d{2}-\d{2}$' or v_steps_txt = '' then
        raise exception 'bad date or steps';
      end if;
      v_date    := to_date(v_date_txt, 'YYYY-MM-DD');
      v_steps   := round(v_steps_txt::numeric)::integer;
      v_minutes := coalesce(nullif(v_min_txt, ''), '0')::double precision;   -- empty minutes -> 0
      -- Plausibility checks: steps 0-200,000; minutes 0-1,440 (a whole day);
      -- date not more than 1 day ahead (time zones) and not older than 60 days.
      if v_steps < 0 or v_steps > 200000
         or v_minutes < 0 or v_minutes > 1440
         or v_date > current_date + 1 or v_date < current_date - 60 then
        raise exception 'value out of range';
      end if;
    exception when others then
      v_skipped := v_skipped + 1;                -- bad row: skip it, keep the rest
      continue;
    end;
    -- Same rule as the app: re-uploading a date replaces it.
    -- (delete the old row for that date, then insert the new one = no duplicates)
    delete from activity_days where user_id = v_user and date = v_date;
    insert into activity_days (user_id, date, steps, exercise_minutes, valid_day)
    values (v_user, v_date, v_steps, v_minutes, v_steps >= 1000);   -- 1,000 steps = worn (same as activity.py)
    v_saved := v_saved + 1;
    if v_steps >= 1000 then v_worn := v_worn + 1; end if;
    v_first := least(v_first, v_date);           -- track the oldest and newest dates
    v_last  := greatest(v_last, v_date);
  end loop;

  -- Decide the overall result of this upload.
  v_status := case when v_saved = 0 and v_skipped = 0 then 'empty'    -- nothing was sent
                   when v_saved = 0 then 'error'                      -- everything was bad
                   when v_skipped > 0 then 'partial'                  -- some good, some bad
                   else 'ok' end;                                     -- all good
  v_msg := case v_status
             when 'empty' then 'No days in the upload (was the iPhone locked?)'
             when 'error' then 'No rows could be read'
             when 'partial' then v_skipped || case when v_skipped = 1 then ' row' else ' rows' end
                                || ' could not be read'
           end;
  -- Write one row to the upload log. activity.sync_health() reads these rows.
  insert into phone_uploads (user_id, received_at, status, rows_received, rows_saved,
                             rows_skipped, days_worn, first_day, last_day, message)
  values (v_user, now(), v_status, least(v_rows, 60), v_saved, v_skipped, v_worn,
          v_first, v_last, v_msg);
  -- Keep the log small: delete this user's log rows older than 90 days.
  delete from phone_uploads where user_id = v_user and received_at < now() - interval '90 days';

  -- Remember when the code was last used (shown on the Account page).
  update phone_upload_tokens set last_used_at = now() where user_id = v_user;
  -- Reply to the phone with a short summary.
  return json_build_object('saved', v_saved, 'skipped', v_skipped,
                           'newest_day', v_last, 'status', v_status);
end;
$$;

-- Only this one function is callable with the public key.
-- "anon" is Supabase's role for the public internet key: it may run this
-- function and nothing else. Signed-in API users ("authenticated") may not.
revoke all on function public.submit_activity(text, text) from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on function public.submit_activity(text, text) from authenticated';
  end if;
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'grant execute on function public.submit_activity(text, text) to anon';
  end if;
end $$;

-- ---------------------------------------------------------------------------
-- Optional weight upload for the BMI tracker (same phone link code).
--   POST /rest/v1/rpc/submit_weight   JSON {"p_token": "...", "p_csv": "date,weight_kg\n2026-11-03,82.4\n..."}
-- Accepted only after the user has switched on weight tracking in the app
-- (a row in body_profiles = their consent). Weight never reaches the model.
--
-- Note: the Account page only shows the submit_activity address. To send
-- weights, a Shortcut would use the same address with "submit_weight" at the end.

-- Table: the user's height and when they agreed to weight tracking.
-- (Saved from the Weight & BMI page through storage.py.)
create table if not exists body_profiles (
    user_id       varchar(255) primary key references users(user_id),
    height_cm     double precision not null,
    consented_at  timestamptz not null,
    updated_at    timestamptz not null
);
alter table body_profiles enable row level security;
-- Table: one row per weigh-in. source = 'manual', 'file' or 'iphone'.
create table if not exists body_weights (
    id          serial primary key,
    user_id     varchar(255) not null references users(user_id),
    date        date not null,
    weight_kg   double precision not null,
    source      varchar(16) not null,
    created_at  timestamptz not null
);
create index if not exists ix_body_weights_user_id on body_weights(user_id);
alter table body_weights enable row level security;

-- submit_weight(): same idea as submit_activity(), for weigh-ins.
create or replace function public.submit_weight(p_token text, p_csv text)
returns json
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_user text; v_line text; v_cols text[]; v_date date; v_w double precision;
  v_rows integer := 0; v_saved integer := 0; v_skipped integer := 0;
begin
  -- Same code checks as submit_activity().
  if p_token is null or length(p_token) < 20 or p_csv is null then
    raise exception 'Invalid request' using errcode = '28000';
  end if;
  select user_id into v_user from phone_upload_tokens
   where token_hash = encode(sha256(convert_to(p_token, 'UTF8')), 'hex');
  if v_user is null then
    raise exception 'Unknown phone link code' using errcode = '28000';
  end if;
  -- Consent check: no height saved = weight tracking not switched on = refuse.
  if not exists (select 1 from body_profiles where user_id = v_user) then
    return json_build_object('saved', 0, 'skipped', 0, 'error', 'Weight tracking is not switched on in the app');
  end if;
  if length(p_csv) > 20000 then
    return json_build_object('saved', 0, 'skipped', 0, 'error', 'File too large');
  end if;
  foreach v_line in array regexp_split_to_array(replace(p_csv, E'\r', ''), E'\n') loop
    v_line := btrim(v_line);
    continue when v_line = '' or lower(v_line) like 'date,%';
    v_rows := v_rows + 1;
    exit when v_rows > 400;                      -- more than a year of weigh-ins is ignored
    begin
      -- Each line must be exactly "date,weight".
      v_cols := string_to_array(v_line, ',');
      if array_length(v_cols, 1) <> 2 or btrim(v_cols[1]) !~ '^\d{4}-\d{2}-\d{2}' then
        raise exception 'bad row';
      end if;
      v_date := to_date(left(btrim(v_cols[1]), 10), 'YYYY-MM-DD');
      v_w := btrim(v_cols[2])::double precision;
      -- Same limits as the app: 25-350 kg; date not in the future, at most 400 days old.
      if v_w < 25 or v_w > 350 or v_date > current_date + 1 or v_date < current_date - 400 then
        raise exception 'value out of range';
      end if;
    exception when others then
      v_skipped := v_skipped + 1;                -- bad row: skip it, keep the rest
      continue;
    end;
    -- A weigh-in for a date already stored replaces the old one.
    delete from body_weights where user_id = v_user and date = v_date;
    insert into body_weights (user_id, date, weight_kg, source, created_at)
    values (v_user, v_date, round(v_w::numeric, 2)::double precision, 'iphone', now());
    v_saved := v_saved + 1;
  end loop;
  return json_build_object('saved', v_saved, 'skipped', v_skipped);
end;
$$;

-- Same permissions as submit_activity(): callable with the public key only.
revoke all on function public.submit_weight(text, text) from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on function public.submit_weight(text, text) from authenticated';
  end if;
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'grant execute on function public.submit_weight(text, text) to anon';
  end if;
end $$;

-- Ask the Data API to pick up the new function straight away.
notify pgrst, 'reload schema';
