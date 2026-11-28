-- Runs in POSTGRES_DB on first initialization of an empty PostgreSQL volume.
-- Safe to run again manually against an existing database; creates no app schema.
CREATE EXTENSION IF NOT EXISTS vector;
