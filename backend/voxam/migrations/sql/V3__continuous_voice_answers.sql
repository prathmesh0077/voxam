alter table turn
    add column answer_text text,
    add column answer_audio_key text,
    add column recording_take integer not null default 0,
    add column stt_retry_at bigint,
    add column stt_incomplete boolean not null default false;
