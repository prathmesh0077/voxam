# 0008 · Podman packaging and extraction isolation

## Context

Voxam depends on local OCR and ZIP analysis. The application must build and run with rootless Podman.

## Decision

Compile React in a Node build stage and serve it from a Python runtime image. Run PostgreSQL on a private Podman network and keep database records and application files on separate volumes. Keep Bubblewrap's namespaces, read-only tool bindings, per-job directory and resource limits. Provide a temporary device directory with only the required character devices so the extractor works without a nested devpts mount.

## Tradeoffs and verification

The runtime must support user and network namespaces. A sandbox failure marks the material as failed. Verify extraction from the running image and check restart and volume persistence.
