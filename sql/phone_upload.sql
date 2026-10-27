-- Automatic Apple Watch upload from the iPhone Shortcut.
-- Run once in Supabase -> SQL Editor (safe to run again).
--
-- The Shortcut calls:
--   POST https://<project-ref>.supabase.co/rest/v1/rpc/submit_activity
--   header  apikey: <publishable key>
--   JSON    {"p_token": "<phone link code>", "p_csv": "date,steps,exercise_minutes\n2026-10-20,8432,35\n..."}
--
-- The phone link code is created on the app's Account page; only its SHA-256
-- hash is stored. A wrong/missing code saves nothing. The function can only
-- write activity days for the user who owns the code, and nothing else in the
-- database is reachable through the public API (row-level security, below).

create table if not exists phone_upload_tokens (
    user_id       varchar(255) primary key references users(user_id),
    token_hash    varchar(64)  not null unique,
    created_at    timestamptz  not null,
    last_used_at  timestamptz
);
alter table phone_upload_tokens enable row level security;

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
  v_date    date;
  v_steps   integer;
  v_minutes double precision;
  v_rows    integer := 0;
  v_saved   integer := 0;
  v_skipped integer := 0;
begin
  if p_token is null or length(p_token) < 20 or p_csv is null then
    raise exception 'Invalid request' using errcode = '28000';
  end if;
  if length(p_csv) > 20000 then
    raise exception 'File too large' using errcode = '22023';
  end if;

  select user_id into v_user
    from phone_upload_tokens
   where token_hash = encode(sha256(convert_to(p_token, 'UTF8')), 'hex');
  if v_user is null then
    raise exception 'Unknown phone link code' using errcode = '28000';
  end if;

  foreach v_line in array regexp_split_to_array(replace(p_csv, E'\r', ''), E'\n') loop
    v_line := btrim(v_line);
    continue when v_line = '' or lower(v_line) like 'date,%';
    v_rows := v_rows + 1;
    exit when v_rows > 60;                       -- a 14/28-day export is far below this
    begin
      v_cols := string_to_array(v_line, ',');
      if array_length(v_cols, 1) <> 3 then
        raise exception 'expected 3 columns';
      end if;
      v_date    := to_date(btrim(v_cols[1]), 'YYYY-MM-DD');
      v_steps   := round(btrim(v_cols[2])::numeric)::integer;
      v_minutes := btrim(v_cols[3])::double precision;
      if btrim(v_cols[1]) !~ '^\d{4}-\d{2}-\d{2}$'
         or v_steps < 0 or v_steps > 200000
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
  end loop;

  update phone_upload_tokens set last_used_at = now() where user_id = v_user;
  return json_build_object('saved', v_saved, 'skipped', v_skipped);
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

-- Ask the Data API to pick up the new function straight away.
notify pgrst, 'reload schema';
