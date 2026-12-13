alter table account
    add column avatar_id text,
    add column photo_key text,
    add constraint account_avatar_choice check (avatar_id is null or photo_key is null),
    add constraint account_photo_key_format check (photo_key is null or photo_key ~ '^[a-f0-9]{40}$');
