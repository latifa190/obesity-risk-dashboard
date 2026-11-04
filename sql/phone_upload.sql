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

create table if not exists phone_upload_tokens (
    user_id       varchar(255) primary key references users(user_id),
    token_hash    varchar(64)  not null unique,
    created_at    timestamptz  not null,
    last_used_at  timestamptz
);
alter table phone_upload_tokens enable row level security;

-- Upload history: one row per call from the Shortcut (kept 90 days), so the
-- app's Apple Watch page can show "Last synced" and flag missed nights.
create table if not exists phone_uploads (
    id            serial primary key,
    user_id       varchar(255) not null references users(user_id),
    received_at   timestamptz  not null,
    status        varchar(16)  not null,      -- 'ok' | 'partial' | 'empty' | 'error'
    rows_received integer      not null default 0,
    rows_saved    integer      not null default 0,
    rows_skipped  integer      not null default 0,
    days_worn     integer      not null default 0,
    first_day     date,
    last_day      date,
    message       varchar(200)
);
create index if not exists ix_phone_uploads_user_id on phone_uploads(user_id);
alter table phone_uploads enable row level security;

create or replace function public.submit_activity(p_token text, p_csv text)
returns json
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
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
  if p_token is null or length(p_token) < 20 or p_csv is null then
    raise exception 'Invalid request' using errcode = '28000';
  end if;
  select user_id into v_user
    from phone_upload_tokens
   where token_hash = encode(sha256(convert_to(p_token, 'UTF8')), 'hex');
  if v_user is null then
    raise exception 'Unknown phone link code' using errcode = '28000';
  end if;

  -- From here on the user is known, so problems are logged (and returned)
  -- instead of raised: a raised error would roll the log row back too.
  if length(p_csv) > 20000 then
    insert into phone_uploads (user_id, received_at, status, message)
    values (v_user, now(), 'error', 'File too large');
    return json_build_object('saved', 0, 'skipped', 0, 'error', 'File too large');
  end if;

  foreach v_line in array regexp_split_to_array(replace(p_csv, E'\r', ''), E'\n') loop
    v_line := btrim(v_line);
    continue when v_line = '' or lower(v_line) like 'date,%';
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
      v_date_txt := btrim(v_cols[1]);
      v_steps_txt := regexp_replace(array_to_string(v_cols[2:v_n - 1], ''), '[^0-9.\-]', '', 'g');
      v_min_txt := regexp_replace(v_cols[v_n], '[^0-9.\-]', '', 'g');
      if v_date_txt !~ '^\d{4}-\d{2}-\d{2}$' or v_steps_txt = '' then
        raise exception 'bad date or steps';
      end if;
      v_date    := to_date(v_date_txt, 'YYYY-MM-DD');
      v_steps   := round(v_steps_txt::numeric)::integer;
      v_minutes := coalesce(nullif(v_min_txt, ''), '0')::double precision;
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
    delete from activity_days where user_id = v_user and date = v_date;
    insert into activity_days (user_id, date, steps, exercise_minutes, valid_day)
    values (v_user, v_date, v_steps, v_minutes, v_steps >= 1000);
    v_saved := v_saved + 1;
    if v_steps >= 1000 then v_worn := v_worn + 1; end if;
    v_first := least(v_first, v_date);
    v_last  := greatest(v_last, v_date);
  end loop;

  v_status := case when v_saved = 0 and v_skipped = 0 then 'empty'
                   when v_saved = 0 then 'error'
                   when v_skipped > 0 then 'partial'
                   else 'ok' end;
  v_msg := case v_status
             when 'empty' then 'No days in the upload (was the iPhone locked?)'
             when 'error' then 'No rows could be read'
             when 'partial' then v_skipped || case when v_skipped = 1 then ' row' else ' rows' end
                                || ' could not be read'
           end;
  insert into phone_uploads (user_id, received_at, status, rows_received, rows_saved,
                             rows_skipped, days_worn, first_day, last_day, message)
  values (v_user, now(), v_status, least(v_rows, 60), v_saved, v_skipped, v_worn,
          v_first, v_last, v_msg);
  delete from phone_uploads where user_id = v_user and received_at < now() - interval '90 days';

  update phone_upload_tokens set last_used_at = now() where user_id = v_user;
  return json_build_object('saved', v_saved, 'skipped', v_skipped,
                           'newest_day', v_last, 'status', v_status);
end;
$$;

-- Only this one function is callable with the public key.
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
create table if not exists body_profiles (
    user_id       varchar(255) primary key references users(user_id),
    height_cm     double precision not null,
    consented_at  timestamptz not null,
    updated_at    timestamptz not null
);
alter table body_profiles enable row level security;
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
  if p_token is null or length(p_token) < 20 or p_csv is null then
    raise exception 'Invalid request' using errcode = '28000';
  end if;
  select user_id into v_user from phone_upload_tokens
   where token_hash = encode(sha256(convert_to(p_token, 'UTF8')), 'hex');
  if v_user is null then
    raise exception 'Unknown phone link code' using errcode = '28000';
  end if;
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
    exit when v_rows > 400;
    begin
      v_cols := string_to_array(v_line, ',');
      if array_length(v_cols, 1) <> 2 or btrim(v_cols[1]) !~ '^\d{4}-\d{2}-\d{2}' then
        raise exception 'bad row';
      end if;
      v_date := to_date(left(btrim(v_cols[1]), 10), 'YYYY-MM-DD');
      v_w := btrim(v_cols[2])::double precision;
      if v_w < 25 or v_w > 350 or v_date > current_date + 1 or v_date < current_date - 400 then
        raise exception 'value out of range';
      end if;
    exception when others then
      v_skipped := v_skipped + 1;
      continue;
    end;
    delete from body_weights where user_id = v_user and date = v_date;
    insert into body_weights (user_id, date, weight_kg, source, created_at)
    values (v_user, v_date, round(v_w::numeric, 2)::double precision, 'iphone', now());
    v_saved := v_saved + 1;
  end loop;
  return json_build_object('saved', v_saved, 'skipped', v_skipped);
end;
$$;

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
