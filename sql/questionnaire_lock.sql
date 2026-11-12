-- Questionnaire lock (run once in the Supabase SQL editor; safe to run again).
-- A saved questionnaire is final: any UPDATE of a profiles row is refused by the database,
-- so the rule holds even if application code is bypassed. DELETE (account deletion) is still
-- allowed and is the only way for a user to start again.
-- The app also creates this trigger on start-up (storage.init_db) when it has permission.

create or replace function public.profiles_no_update() returns trigger
language plpgsql as $$
begin
  raise exception 'questionnaire already saved; answers cannot be changed'
    using errcode = 'check_violation';
end $$;

drop trigger if exists profiles_no_update on public.profiles;
create trigger profiles_no_update
  before update on public.profiles
  for each row execute function public.profiles_no_update();

-- Check: this should fail with "questionnaire already saved" if any profile exists.
-- update public.profiles set tue = tue where user_id = (select user_id from public.profiles limit 1);
