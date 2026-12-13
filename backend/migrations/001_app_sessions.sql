BEGIN;

CREATE TABLE app_sessions (
    session_id varchar(64) PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES expenses_user(id) ON DELETE CASCADE,
    csrf_token varchar(64) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);

CREATE INDEX app_sessions_expires_at_idx ON app_sessions (expires_at);

COMMIT;
