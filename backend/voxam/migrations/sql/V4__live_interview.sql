alter table attempt add column live_interview boolean not null default false;

alter table turn
    add column last_audio_at bigint,
    add column review_until bigint,
    add column review_limit bigint,
    add column answer_id uuid unique,
    add column answer_submitted_at timestamptz,
    add column answer_duration_ms bigint;
