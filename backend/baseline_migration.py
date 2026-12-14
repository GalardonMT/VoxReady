"""Additive Azure SQL schema migration and verification for session body baselines.

Creates ``dbo.session_body_baseline`` (one row per session) without altering
``dbo.session``, storing only numeric baseline metrics and zone visibility
metadata (never retaining calibration video).
"""

BASELINE_ALLOWED_STATUSES = ("pending", "ready", "skipped", "failed")
BASELINE_ALLOWED_QUALITIES = ("good", "partial", "poor")

BASELINE_SCHEMA_STEPS = (
    """
IF OBJECT_ID(N'dbo.session', N'U') IS NULL
    THROW 51040, 'Falta la tabla base dbo.session en Azure SQL.', 1;

IF OBJECT_ID(N'dbo.client', N'U') IS NULL
    THROW 51041, 'Falta la tabla base dbo.client en Azure SQL.', 1;

IF OBJECT_ID(N'dbo.session_body_baseline', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.session_body_baseline (
        id UNIQUEIDENTIFIER NOT NULL
            CONSTRAINT PK_session_body_baseline PRIMARY KEY,
        session_id UNIQUEIDENTIFIER NOT NULL,
        client_id UNIQUEIDENTIFIER NOT NULL,
        status NVARCHAR(20) NOT NULL,
        quality_status NVARCHAR(20) NULL,
        duration_sec FLOAT NULL,
        frames_analyzed INT NULL,
        visible_zones_json NVARCHAR(500) NULL,
        excluded_zones_json NVARCHAR(500) NULL,
        baseline_metrics_json NVARCHAR(MAX) NULL,
        error_message NVARCHAR(500) NULL,
        created_at DATETIME2 NOT NULL
            CONSTRAINT DF_session_body_baseline_created DEFAULT SYSUTCDATETIME(),
        updated_at DATETIME2 NOT NULL
            CONSTRAINT DF_session_body_baseline_updated DEFAULT SYSUTCDATETIME()
    );
END;
""",
    """
IF NOT EXISTS (
    SELECT 1
    FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID(N'dbo.session_body_baseline')
      AND name = N'FK_session_body_baseline_session'
)
    ALTER TABLE dbo.session_body_baseline WITH CHECK
        ADD CONSTRAINT FK_session_body_baseline_session
        FOREIGN KEY (session_id) REFERENCES dbo.session(id);

IF NOT EXISTS (
    SELECT 1
    FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID(N'dbo.session_body_baseline')
      AND name = N'FK_session_body_baseline_client'
)
    ALTER TABLE dbo.session_body_baseline WITH CHECK
        ADD CONSTRAINT FK_session_body_baseline_client
        FOREIGN KEY (client_id) REFERENCES dbo.client(id);

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.session_body_baseline')
      AND name = N'CK_session_body_baseline_status'
)
    ALTER TABLE dbo.session_body_baseline WITH CHECK
        ADD CONSTRAINT CK_session_body_baseline_status
        CHECK (status IN (N'pending', N'ready', N'skipped', N'failed'));

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.session_body_baseline')
      AND name = N'CK_session_body_baseline_quality'
)
    ALTER TABLE dbo.session_body_baseline WITH CHECK
        ADD CONSTRAINT CK_session_body_baseline_quality
        CHECK (quality_status IS NULL OR quality_status IN (N'good', N'partial', N'poor'));
""",
    """
IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.session_body_baseline')
      AND name = N'UQ_session_body_baseline_session'
)
    CREATE UNIQUE INDEX UQ_session_body_baseline_session
        ON dbo.session_body_baseline (session_id);

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.session_body_baseline')
      AND name = N'IX_session_body_baseline_client_status'
)
    CREATE INDEX IX_session_body_baseline_client_status
        ON dbo.session_body_baseline (client_id, status)
        INCLUDE (session_id, updated_at);
""",
)

REQUIRED_BASELINE_COLUMNS = (
    "id",
    "session_id",
    "client_id",
    "status",
    "quality_status",
    "duration_sec",
    "frames_analyzed",
    "visible_zones_json",
    "excluded_zones_json",
    "baseline_metrics_json",
    "error_message",
    "created_at",
    "updated_at",
)

REQUIRED_BASELINE_FOREIGN_KEYS = (
    "FK_session_body_baseline_session",
    "FK_session_body_baseline_client",
)

REQUIRED_BASELINE_CHECKS = (
    "CK_session_body_baseline_status",
    "CK_session_body_baseline_quality",
)

REQUIRED_BASELINE_INDEXES = (
    ("UQ_session_body_baseline_session", True),
    ("IX_session_body_baseline_client_status", False),
)


def migrate(cursor) -> None:
    """Apply additive idempotent DDL for dbo.session_body_baseline."""
    for ddl in BASELINE_SCHEMA_STEPS:
        cursor.execute(ddl)


def verify(cursor, error_cls=RuntimeError) -> None:
    """Verify dbo.session_body_baseline table, columns, constraints, and indexes."""
    cursor.execute("SELECT OBJECT_ID(N'dbo.session_body_baseline', N'U')")
    row = cursor.fetchone()
    if not row or row[0] is None:
        raise error_cls("Falta la tabla dbo.session_body_baseline; ejecuta la preparación de Azure SQL.")

    for column in REQUIRED_BASELINE_COLUMNS:
        cursor.execute("SELECT COL_LENGTH(N'dbo.session_body_baseline', ?)", column)
        col_row = cursor.fetchone()
        if not col_row or col_row[0] is None:
            raise error_cls(f"Falta dbo.session_body_baseline.{column}.")

    for fk_name in REQUIRED_BASELINE_FOREIGN_KEYS:
        cursor.execute(
            """SELECT is_disabled, is_not_trusted
               FROM sys.foreign_keys
               WHERE parent_object_id = OBJECT_ID(N'dbo.session_body_baseline')
                 AND name = ?""",
            fk_name,
        )
        fk_row = cursor.fetchone()
        if not fk_row or fk_row[0] or fk_row[1]:
            raise error_cls(f"Falta la clave foránea activa y verificada {fk_name}.")

    for check_name in REQUIRED_BASELINE_CHECKS:
        cursor.execute(
            """SELECT is_disabled, is_not_trusted
               FROM sys.check_constraints
               WHERE parent_object_id = OBJECT_ID(N'dbo.session_body_baseline')
                 AND name = ?""",
            check_name,
        )
        ck_row = cursor.fetchone()
        if not ck_row or ck_row[0] or ck_row[1]:
            raise error_cls(f"Falta la restricción activa y verificada {check_name}.")

    for index_name, expected_unique in REQUIRED_BASELINE_INDEXES:
        cursor.execute(
            """SELECT is_unique, is_disabled
               FROM sys.indexes
               WHERE object_id = OBJECT_ID(N'dbo.session_body_baseline')
                 AND name = ?""",
            index_name,
        )
        idx_row = cursor.fetchone()
        if not idx_row or bool(idx_row[0]) != expected_unique or idx_row[1]:
            raise error_cls(f"Falta el índice activo {index_name} en dbo.session_body_baseline.")
