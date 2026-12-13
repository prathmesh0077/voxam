# 0004 · FastAPI backend and React delivery

## Context

Voxam needs to retain its React workflows, API contracts and PostgreSQL behavior through the backend migration.

## Decision

Use FastAPI routers split by domain and serve the same Vite build on the API origin. Map domain errors to the existing HTTP statuses and problem responses. Use Pydantic at boundaries and SQLAlchemy Core with Psycopg for the existing JDBC queries.

## Tradeoffs and verification

An ORM rewrite would introduce a second change to query and locking behavior. Retaining the SQL keeps transaction boundaries and database-specific logic visible. Compare the route inventory and response contract against the Java baseline and exercise the role workflows against PostgreSQL.

This supersedes the server and database access tooling named in [ADR 0001](0001-local-pilot.md).
