# 0001 · Local pilot architecture

## Context

One college needs a working laptop pilot. A student supplies a public repo or ZIP, a teacher can attach PDF or slides, and a teacher releases the final mark. Network access during the pilot is limited to GitHub and the AI and speech providers.

## Decision

Serve React and the REST API from a loopback-bound Spring Boot process. Use PostgreSQL and Flyway for state, JDBC transactions for domain changes, and private files for larger artifacts. Bundle UI fonts. Separate database-backed extraction and exam-stage workers so local OCR and provider calls do not block browser events. Run untrusted parsers under resource limits in a networkless bubblewrap process.

## Alternatives

Separate services would add local setup and more recovery paths. Browser-only storage would complicate server-owned timing and access controls. In-process extraction would put parsing failures in the main server process.

## Consequences

PostgreSQL and Linux sandbox support are required locally. This pilot assumes one backend process and protects one live seat with a database constraint. A deployment decision follows successful local operation.

## Subsequent decisions

[ADR 0004](0004-fastapi.md) supersedes the application runtime, and
[ADR 0005](0005-postgres-compatibility.md) records the migration history transition.
