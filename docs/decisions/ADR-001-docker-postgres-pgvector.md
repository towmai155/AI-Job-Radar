# ADR-001: Use Dockerized PostgreSQL with pgvector

## Context

AI Job Radar needs relational persistence, vector retrieval, and repeatable
schema migrations. The development machine does not need a native PostgreSQL
installation.

## Decision

Run PostgreSQL 16 with pgvector through Docker Compose on host port `5432`.
The application connects through `postgresql+asyncpg`. Alembic owns schema
migrations, and the initial revision enables the PostgreSQL `vector` extension.

Redis and a background queue are intentionally omitted. Local Agent tasks run
directly in the API process.

## Consequences

- Developers need Docker Desktop but do not need native PostgreSQL.
- Database data persists in a named Docker volume.
- The local runtime has one fewer infrastructure dependency.
