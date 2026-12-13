# 0005 · PostgreSQL compatibility and migration history

## Context

Existing Voxam installations have Flyway history, PostgreSQL records and related local files.

## Decision

Keep migration SQL V1 through V11 byte-for-byte. Use Alembic revisions that apply the same SQL. Check Flyway migration order, checksums and schema markers before stamping an existing schema. Apply later revisions inside a PostgreSQL transaction. Retain Flyway history.

## Tradeoffs and verification

Alembic records its version in one additional metadata table. Replaying earlier migrations could alter existing records. Reject unknown history and rehearse the transition with a copy of a Java-created database. Compare PostgreSQL schema dumps and verify existing BCrypt hashes and application data. Restore the database and matched file backup together if rollback is required after a schema upgrade.
