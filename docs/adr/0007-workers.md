# 0007 · Exam workers and state recovery

## Context

Timing and recoverability must hold while external speech and language services are running.

## Decision

Run independent fixed-delay loops for material work, exam work and the clock in the FastAPI process. Keep audio retention with exam work. Keep database locks, the one-seat index, startup recovery, attempt state transitions and provider retry policy.

## Tradeoffs and verification

An external job queue would change how work is scheduled and recovered. A single application process preserves the original scheduler model. Exercise pauses, resume, concurrent starts, retries, rate limits, recorded answers, review deadlines and final marks with deterministic providers. See [ADR 0003](0003-exam-and-providers.md).
