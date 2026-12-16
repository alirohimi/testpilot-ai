-- 0003: password reset tokens (single-use, expiring grants)
-- Pairs with the SQLAlchemy model PasswordResetToken (api/models.py),
-- which SQLAlchemy auto-creates on dev/SQLite via init_db().
-- This migration keeps the Supabase Postgres schema in step for production.

CREATE TABLE IF NOT EXISTS password_reset_tokens (
  id          SERIAL PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash  CHAR(64) NOT NULL UNIQUE,
  created_at  TIMESTAMP NOT NULL DEFAULT NOW(),
  expires_at  TIMESTAMP NOT NULL,
  used_at     TIMESTAMP
);

CREATE INDEX IF NOT EXISTS prt_user_idx ON password_reset_tokens(user_id);
CREATE INDEX IF NOT EXISTS prt_hash_idx ON password_reset_tokens(token_hash);
