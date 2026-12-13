alter table attempt add column started_at timestamptz;

update attempt a
set started_at=coalesce(
    (select min(t.opened_at) from turn t where t.attempt_id=a.id),
    a.created_at
)
where a.state<>'SETUP';
