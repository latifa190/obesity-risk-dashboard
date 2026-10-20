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

-- Successful reviewer unlocks only. No password, email, user ID, or IP is stored.
-- Only the trusted application backend should insert or read these events.
create table if not exists reviewer_access_events (
    id        serial primary key,
    timestamp timestamptz not null
);
alter table reviewer_access_events enable row level security;

