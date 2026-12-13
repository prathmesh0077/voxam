# 0002 · Identity and teacher-owned marks

## Context

The college approves exact email identities. Teachers own their classes and need evidence to explain final results.

## Decision

Preapprove email addresses using admin-issued, expiring one-time codes. Use BCrypt password hashes and same-origin sessions with a session CSRF token. Authorize access against class ownership and membership. Preserve AI evidence per turn and append a new mark revision for each teacher release or override. Freeze the published rubric and the material IDs selected for the attempt.

## Alternatives

College SSO and email delivery add external dependencies. Overwriting the AI total would make the final decision harder to audit.

## Consequences

The administrator distributes activation codes locally. The teacher sees the AI and final marks separately, with a recorded reason and version check for each revision.
