# 0006 · Server-side authentication sessions

## Context

The frontend uses an opaque session cookie and obtains a CSRF token from the session endpoint. Existing accounts are stored with BCrypt password hashes.

## Decision

Keep the process-local session store and rotate the identifier at login. Resolve account status and authentication version against PostgreSQL per request. Preserve BCrypt cost, CSRF, login throttling and role checks. Serve a single backend process per database.

## Tradeoffs and verification

A restart ends active login sessions, consistent with the prior servlet deployment. Shared session storage would add an infrastructure dependency. Exercise activation, cookie rotation, logout, account reset and access against existing hashes.

See [ADR 0002](0002-identity-and-marks.md) for the original identity rules.
