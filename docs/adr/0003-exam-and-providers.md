# 0003 · Exam timing, context and providers

## Context

A viva must recover from interruptions, stay coherent across questions, and give the student a chance to demonstrate knowledge in an easier follow-up.

## Decision

Persist the phase, elapsed active time, heartbeat and turn stage. Use a seat constraint and lock the attempt before transitions. At the checkpoint, close the turn and score saved evidence. Extend when the threshold remains unmet, reduce difficulty within the configured floor and retain the best demonstrated score per criterion. Count distinct client-observed focus incidents separately from scoring.

Use Groq, Sarvam STT and Sarvam TTS behind small provider interfaces. Persist audio parts before transcription. Preserve original-language text, retry saved stages and give the student a text fallback on TTS failure. Send bounded excerpts of immutable source artifacts and recent answers to the examiner. Use source and rubric terms for deterministic prioritization.

## Alternatives

A continuously open microphone would complicate intentional turn boundaries. A vector store would add a local dependency and more data to maintain. Browser-only timing would lose the authoritative clock on reload.

## Consequences

Fullscreen events represent browser observations. The application needs a live provider rehearsal for language accuracy and latency. Recorded audio stays available locally for recent teacher reviews, with a 30-day pilot cleanup rule.
