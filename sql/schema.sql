-- Postgres schema (Supabase / Neon). The app also creates these automatically
-- on first start via storage.init_db(); this file is for reference / manual setup.

create table if not exists users (
    user_id     varchar(255) primary key,          -- "google:<sub>" from the OIDC identity
    created_at  timestamptz not null default now()  -- no password column anywhere
);

create table if not exists profiles (
    user_id              varchar(255) primary key references users(user_id),
    age                  double precision,
    gender               integer, family_history integer, favc integer, fcvc integer,
    ncp                  integer, caec integer, smoke integer, ch2o integer, scc integer,
    calc                 integer, mtrans integer, tue integer,
    usual_activity_level integer,
    last_edited          timestamptz
);

create table if not exists activity_days (
    id               serial primary key,
    user_id          varchar(255) not null references users(user_id),
    date             date not null,
    steps            integer,
    exercise_minutes double precision,
    valid_day        boolean not null
);
create index if not exists ix_activity_days_user_id on activity_days(user_id);

create table if not exists assessments (
    id                  serial primary key,
    user_id             varchar(255) not null references users(user_id),
    timestamp           timestamptz not null,
    activity_level_used integer,
    activity_source     varchar(16),        -- 'typed' | 'watch'
    activity_days_used  integer,
    predicted_class     varchar(64),
    probabilities       jsonb,
    confidence_label    varchar(16),
    top_factors         jsonb,
    profile_snapshot    jsonb,
    model_version       varchar(32)
);
create index if not exists ix_assessments_user_id on assessments(user_id);

-- Supabase exposes tables through its REST API by default. This app only
-- connects with the database URL, so lock the REST path down:
alter table users          enable row level security;
alter table profiles       enable row level security;
alter table activity_days  enable row level security;
alter table assessments    enable row level security;

-- Patient-controlled physician sharing (see storage.py / app_pages/physician.py).
create table if not exists physician_shares (
    id               serial primary key,
    patient_user_id  varchar(255) not null references users(user_id),
    patient_label    varchar(120) not null,
    physician_email  varchar(320) not null,
    created_at       timestamptz not null,
    revoked_at       timestamptz
);
create index if not exists ix_physician_shares_patient_user_id on physician_shares(patient_user_id);
create index if not exists ix_physician_shares_physician_email on physician_shares(physician_email);

create table if not exists physician_reviews (
    id                 serial primary key,
    assessment_id      integer not null references assessments(id),
    patient_user_id    varchar(255) not null references users(user_id),
    physician_user_id  varchar(255) not null,
    physician_email    varchar(320) not null,
    note               varchar(500) not null,
    reviewed_at        timestamptz not null
);
create index if not exists ix_physician_reviews_assessment_id on physician_reviews(assessment_id);
create index if not exists ix_physician_reviews_patient_user_id on physician_reviews(patient_user_id);

create table if not exists physician_access_events (
    id                 serial primary key,
    physician_user_id  varchar(255) not null,
    patient_user_id    varchar(255) not null,
    timestamp          timestamptz not null
);

alter table physician_shares        enable row level security;
alter table physician_reviews       enable row level security;
alter table physician_access_events enable row level security;

-- Old shared-password reviewer log (no longer used by the app):
-- drop table if exists reviewer_access_events;

-- Automatic Watch upload (phone link code + upload history): see sql/phone_upload.sql,
-- which creates phone_upload_tokens and phone_uploads with row-level security.

-- Questionnaire answers are saved once and never updated (see sql/questionnaire_lock.sql).
create or replace function profiles_no_update() returns trigger language plpgsql as $$
begin
  raise exception 'questionnaire already saved; answers cannot be changed' using errcode = 'check_violation';
end $$;
drop trigger if exists profiles_no_update on profiles;
create trigger profiles_no_update before update on profiles
  for each row execute function profiles_no_update();
