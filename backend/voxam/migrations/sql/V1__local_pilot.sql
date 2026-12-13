create table account (
    id bigint generated always as identity primary key,
    email text not null unique,
    name text not null,
    role text not null check (role in ('ADMIN','TEACHER','STUDENT')),
    password_hash text,
    activation_hash text,
    activation_until timestamptz,
    active boolean not null default true,
    auth_version integer not null default 0
);
create table classroom (
    id bigint generated always as identity primary key,
    teacher_id bigint not null references account,
    name text not null,
    section text not null,
    code_hash text not null unique,
    color integer not null
);
create table membership (
    class_id bigint not null references classroom,
    student_id bigint not null references account,
    primary key(class_id, student_id)
);
create table material (
    id bigint generated always as identity primary key,
    class_id bigint not null references classroom,
    owner_id bigint not null references account,
    kind text not null check (kind in ('PROJECT','SYLLABUS')),
    label text not null,
    storage_key text not null unique,
    github_repo text,
    digest text,
    revision text,
    status text not null default 'PENDING',
    error text,
    created_at timestamptz not null default now()
);
create table evaluation (
    id bigint generated always as identity primary key,
    class_id bigint not null references classroom,
    title text not null,
    opens_at timestamptz not null,
    closes_at timestamptz not null check (closes_at > opens_at),
    requires_project boolean not null,
    syllabus_id bigint references material,
    pass_mark int not null check (pass_mark between 1 and 100),
    initial_seconds int not null check (initial_seconds > 0),
    cap_seconds int not null check (cap_seconds >= initial_seconds),
    difficulty int not null check (difficulty between 1 and 5),
    difficulty_floor int not null check (difficulty_floor between 1 and difficulty),
    published boolean not null default false,
    check (requires_project or syllabus_id is not null)
);
create table criterion (
    id bigint generated always as identity primary key,
    evaluation_id bigint not null references evaluation,
    label text not null,
    description text not null,
    points int not null check (points between 1 and 100)
);
create table attempt (
    id bigint generated always as identity primary key,
    evaluation_id bigint not null references evaluation,
    student_id bigint not null references account,
    state text not null default 'SETUP',
    voice boolean not null default false,
    elapsed_ms bigint not null default 0,
    clock_at bigint,
    heartbeat_at bigint,
    paused_at bigint,
    phase text not null default 'IN_PROGRESS',
    incidents int not null default 0,
    reason text,
    consent_version text,
    final_mark int check (final_mark between 0 and 100),
    finalized_at timestamptz,
    created_at timestamptz not null default now(),
    unique(evaluation_id, student_id)
);
create unique index one_exam_seat on attempt ((true))
  where state in ('IN_PROGRESS','EXTENDED','PAUSED');
create table attempt_source (
    attempt_id bigint not null references attempt,
    material_id bigint not null references material,
    primary key(attempt_id, material_id)
);
create table turn (
    id bigint generated always as identity primary key,
    attempt_id bigint not null references attempt,
    position int not null,
    criterion_id bigint not null references criterion,
    question text,
    language text not null default 'en-IN',
    difficulty int not null,
    transcript text,
    status text not null default 'QUESTION',
    uncertainty boolean not null default false,
    opened_at timestamptz,
    unique(attempt_id, position)
);
create table evidence (
    turn_id bigint primary key references turn,
    points int not null check (points between 0 and 100),
    justification text not null
);
create table exam_event (
    attempt_id bigint not null references attempt,
    event_key text not null,
    kind text not null,
    occurred_at timestamptz not null default now(),
    primary key(attempt_id, event_key)
);
create table mark_revision (
    id bigint generated always as identity primary key,
    attempt_id bigint not null references attempt,
    teacher_id bigint not null references account,
    before_mark int not null,
    after_mark int not null,
    reason text not null,
    created_at timestamptz not null default now()
);
alter table attempt add column stalled boolean not null default false;
alter table attempt add column version integer not null default 0;
alter table turn add column recording boolean not null default false;
alter table turn add column question_audio_key text;
create table audio_part (
    turn_id bigint not null references turn,
    sequence int not null,
    storage_key text not null unique,
    digest text not null,
    transcript text,
    primary key(turn_id, sequence)
);
alter table turn add column target_language text;
alter table turn add column audio_fallback boolean not null default false;
alter table attempt add column retry_at bigint;
alter table attempt add column updated_at timestamptz not null default now();
create function touch_attempt() returns trigger language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end
$$;
create trigger attempt_touch before update on attempt for each row execute function touch_attempt();
