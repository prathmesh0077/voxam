create table rubric_preset (
    id bigint generated always as identity primary key,
    teacher_id bigint not null references account,
    name text not null,
    criteria jsonb not null
);

create unique index rubric_preset_teacher_name on rubric_preset (teacher_id, lower(name));
