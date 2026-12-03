"""Idempotent non-destructive database schema migration for existing SQLite/Postgres DBs."""

from sqlalchemy import Engine, inspect, text


_ADD_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "users": [
        ("org_id", "INTEGER NOT NULL DEFAULT 1"),
        ("email", "VARCHAR(160)"),
        ("user_code", "VARCHAR(16)"),
    ],
    "node_configs": [
        ("org_id", "INTEGER NOT NULL DEFAULT 1"),
        ("site_id", "INTEGER NOT NULL DEFAULT 1"),
        ("calibration_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("firmware_version", "VARCHAR(32) NOT NULL DEFAULT 'v1.0.0'"),
        ("last_seen_at", "DATETIME"),
    ],
    "telemetry_records": [
        ("org_id", "INTEGER NOT NULL DEFAULT 1"),
        ("packet_seq", "INTEGER"),
        ("message_id", "VARCHAR(64)"),
        ("gateway_id", "VARCHAR(64)"),
        ("server_received_at", "DATETIME"),
    ],
    "alert_records": [
        ("org_id", "INTEGER NOT NULL DEFAULT 1"),
    ],
    "audit_logs": [
        ("org_id", "INTEGER NOT NULL DEFAULT 1"),
        ("prev_hash", "VARCHAR(64)"),
        ("entry_hash", "VARCHAR(64)"),
    ],
}

_INDEXES: list[str] = [
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email_unique ON users (email)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_code_unique ON users (user_code)",
    "CREATE INDEX IF NOT EXISTS ix_users_org_id ON users (org_id)",
    "CREATE INDEX IF NOT EXISTS ix_nodes_org_id ON node_configs (org_id)",
    "CREATE INDEX IF NOT EXISTS ix_telemetry_org_id ON telemetry_records (org_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_telemetry_records_message_id ON telemetry_records (message_id)",
    "CREATE INDEX IF NOT EXISTS ix_telemetry_records_gateway_id ON telemetry_records (gateway_id)",
    "CREATE INDEX IF NOT EXISTS ix_alerts_org_id ON alert_records (org_id)",
    "CREATE INDEX IF NOT EXISTS ix_audit_org_id ON audit_logs (org_id)",
]


def run_schema_migrations(engine: Engine) -> None:
    """Safely add missing columns and indexes to existing tables without losing data."""
    datetime_type = "TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "DATETIME"
    add_columns = {
        table_name: [
            (column_name, datetime_type if ddl == "DATETIME" else ddl)
            for column_name, ddl in columns
        ]
        for table_name, columns in _ADD_COLUMNS.items()
    }
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    with engine.begin() as conn:
        for table_name, columns in add_columns.items():
            if table_name not in existing_tables:
                continue
            existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
            for col_name, col_ddl in columns:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))

        for ddl in _INDEXES:
            conn.execute(text(ddl))
