alter table material alter column class_id drop not null;
update material set class_id=null where kind='PROJECT';
alter table material add check ((kind='PROJECT') = (class_id is null));

alter table evaluation add column stopped_at timestamptz;
