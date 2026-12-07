"""Additive session lifecycle schema migration and verification for Azure SQL.

Defines the canonical session state machine (``created``, ``analyzing``,
``cancelled``, ``failed``, ``completed``), adds recording and retry metadata
columns on ``dbo.session`` and ``dbo.analysis_job``, normalizes legacy status
aliases before enforcing trusted ``CHECK`` constraints, and creates the
filtered index supporting on-demand reconciliation and Master rescue views.
"""

import re


SESSION_STATUSES = (
    "created",
    "analyzing",
    "cancelled",
    "failed",
    "completed",
)
ACTIVE_SESSION_STATUSES = ("created", "analyzing")
TERMINAL_SESSION_STATUSES = ("cancelled", "failed", "completed")

SESSION_LIFECYCLE_COLUMN_STEPS = (
    """
IF COL_LENGTH(N'dbo.session', N'recording_blob_path') IS NULL
    ALTER TABLE dbo.session ADD recording_blob_path NVARCHAR(500) NULL;
IF COL_LENGTH(N'dbo.session', N'recording_uploaded_at') IS NULL
    ALTER TABLE dbo.session ADD recording_uploaded_at DATETIME2(3) NULL;
""",
    """
IF COL_LENGTH(N'dbo.analysis_job', N'failure_code') IS NULL
    ALTER TABLE dbo.analysis_job ADD failure_code NVARCHAR(64) NULL;
IF COL_LENGTH(N'dbo.analysis_job', N'is_retryable') IS NULL
    ALTER TABLE dbo.analysis_job
        ADD is_retryable BIT NOT NULL
            CONSTRAINT DF_analysis_job_is_retryable DEFAULT (1);
IF COL_LENGTH(N'dbo.analysis_job', N'attempt_no') IS NULL
    ALTER TABLE dbo.analysis_job
        ADD attempt_no INT NOT NULL
            CONSTRAINT DF_analysis_job_attempt_no DEFAULT (1);
""",
)

SESSION_LIFECYCLE_NORMALIZATION_STEPS = (
    """
UPDATE dbo.session
SET status = CASE
    WHEN LOWER(LTRIM(RTRIM(status))) IN (N'processing', N'analyzing') THEN N'analyzing'
    WHEN LOWER(LTRIM(RTRIM(status))) IN (N'canceled', N'cancelled') THEN N'cancelled'
    WHEN LOWER(LTRIM(RTRIM(status))) = N'created' THEN N'created'
    WHEN LOWER(LTRIM(RTRIM(status))) = N'failed' THEN N'failed'
    WHEN LOWER(LTRIM(RTRIM(status))) = N'completed' THEN N'completed'
    ELSE status
END
WHERE status NOT IN (N'created', N'analyzing', N'cancelled', N'failed', N'completed')
  AND LOWER(LTRIM(RTRIM(status))) IN (
      N'created', N'processing', N'analyzing', N'canceled', N'cancelled', N'failed', N'completed'
  );

IF EXISTS (
    SELECT 1
    FROM dbo.session
    WHERE status IS NULL
       OR status NOT IN (N'created', N'analyzing', N'cancelled', N'failed', N'completed')
)
    THROW 51001, 'dbo.session contiene estados fuera del conjunto canonico (created, analyzing, cancelled, failed, completed).', 1;

IF EXISTS (SELECT 1 FROM dbo.analysis_job WHERE attempt_no < 1)
    THROW 51002, 'dbo.analysis_job contiene attempt_no menor que 1.', 1;
""",
)

SESSION_LIFECYCLE_CONSTRAINT_STEPS = (
    """
IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.session')
      AND name = N'CK_session_status'
)
    ALTER TABLE dbo.session WITH CHECK
        ADD CONSTRAINT CK_session_status
        CHECK (status IN (N'created', N'analyzing', N'cancelled', N'failed', N'completed'));
""",
    """
IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.analysis_job')
      AND name = N'CK_analysis_job_attempt_no'
)
    ALTER TABLE dbo.analysis_job WITH CHECK
        ADD CONSTRAINT CK_analysis_job_attempt_no
        CHECK (attempt_no >= 1);
""",
)

SESSION_LIFECYCLE_INDEX_STEPS = (
    """
IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.session')
      AND name = N'IX_session_status_updated'
)
    CREATE INDEX IX_session_status_updated
        ON dbo.session (status, updated_at)
        INCLUDE (client_id, user_id, external_session_id, recording_blob_path, finished_at)
        WHERE is_deleted = 0;
""",
)

SESSION_LIFECYCLE_SCHEMA_STEPS = (
    SESSION_LIFECYCLE_COLUMN_STEPS
    + SESSION_LIFECYCLE_NORMALIZATION_STEPS
    + SESSION_LIFECYCLE_CONSTRAINT_STEPS
    + SESSION_LIFECYCLE_INDEX_STEPS
)

EXPECTED_COLUMNS = {
    "session": {
        "recording_blob_path": ("nvarchar", True),
        "recording_uploaded_at": ("datetime2", True),
    },
    "analysis_job": {
        "failure_code": ("nvarchar", True),
        "is_retryable": ("bit", False),
        "attempt_no": ("int", False),
    },
}

EXPECTED_INDEX_KEYS = ("status", "updated_at")
EXPECTED_INDEX_INCLUDES = (
    "client_id",
    "user_id",
    "external_session_id",
    "recording_blob_path",
    "finished_at",
)


def _normalize_filter(value):
    return (
        "".join(str(value or "").lower().replace("[", "").replace("]", "").split())
        .replace("(", "")
        .replace(")", "")
    )


def _extract_quoted_literals(definition):
    return {match.lower() for match in re.findall(r"'([^']+)'", str(definition or ""))}


def migrate(cursor):
    """Apply additive session lifecycle schema steps idempotently."""
    for step in SESSION_LIFECYCLE_SCHEMA_STEPS:
        cursor.execute(step)


def verify(cursor, error_type=RuntimeError):
    """Verify session lifecycle columns, trusted CHECK constraints, and index."""
    for table, columns in EXPECTED_COLUMNS.items():
        object_name = f"dbo.{table}"
        for column, (expected_type, expected_nullable) in columns.items():
            cursor.execute("SELECT COL_LENGTH(?, ?)", object_name, column)
            length_row = cursor.fetchone()
            if not length_row or length_row[0] is None:
                raise error_type(
                    f"Falta dbo.{table}.{column}; ejecuta la preparación de Azure SQL."
                )
            cursor.execute(
                """SELECT TYPE_NAME(user_type_id), is_nullable
                   FROM sys.columns
                   WHERE object_id = OBJECT_ID(?) AND name = ?""",
                object_name,
                column,
            )
            col_row = cursor.fetchone()
            if (
                not col_row
                or str(col_row[0]).lower() != expected_type
                or bool(col_row[1]) != expected_nullable
            ):
                raise error_type(
                    f"La definición de dbo.{table}.{column} no coincide con el esquema de ciclo de vida."
                )

    cursor.execute(
        """SELECT is_disabled, is_not_trusted, definition
           FROM sys.check_constraints
           WHERE parent_object_id = OBJECT_ID(N'dbo.session')
             AND name = N'CK_session_status'"""
    )
    status_check = cursor.fetchone()
    if not status_check or status_check[0] or status_check[1]:
        raise error_type(
            "Falta la restricción activa y confiable CK_session_status en dbo.session."
        )
    allowed_statuses = _extract_quoted_literals(status_check[2])
    if allowed_statuses != set(SESSION_STATUSES):
        raise error_type(
            "La restricción CK_session_status no coincide con los estados canónicos permitidos."
        )

    cursor.execute(
        """SELECT is_disabled, is_not_trusted, definition
           FROM sys.check_constraints
           WHERE parent_object_id = OBJECT_ID(N'dbo.analysis_job')
             AND name = N'CK_analysis_job_attempt_no'"""
    )
    attempt_check = cursor.fetchone()
    if not attempt_check or attempt_check[0] or attempt_check[1]:
        raise error_type(
            "Falta la restricción activa y confiable CK_analysis_job_attempt_no en dbo.analysis_job."
        )

    cursor.execute(
        """SELECT is_unique, is_disabled, has_filter, filter_definition
           FROM sys.indexes
           WHERE object_id = OBJECT_ID(N'dbo.session')
             AND name = N'IX_session_status_updated'"""
    )
    idx_row = cursor.fetchone()
    if not idx_row or bool(idx_row[0]) or idx_row[1] or not bool(idx_row[2]):
        raise error_type(
            "Falta o no coincide el índice filtrado activo IX_session_status_updated."
        )
    if _normalize_filter(idx_row[3]) != "is_deleted=0":
        raise error_type(
            "El filtro del índice IX_session_status_updated debe ser is_deleted = 0."
        )

    cursor.execute(
        """SELECT c.name, ic.key_ordinal, ic.is_included_column, ic.index_column_id
           FROM sys.indexes i
           JOIN sys.index_columns ic
             ON ic.object_id = i.object_id AND ic.index_id = i.index_id
           JOIN sys.columns c
             ON c.object_id = ic.object_id AND c.column_id = ic.column_id
           WHERE i.object_id = OBJECT_ID(N'dbo.session')
             AND i.name = N'IX_session_status_updated'
           ORDER BY ic.index_column_id"""
    )
    idx_columns = list(cursor.fetchall())
    keys = tuple(
        str(col[0]).lower()
        for col in sorted(
            (col for col in idx_columns if not col[2]),
            key=lambda col: col[1],
        )
    )
    includes = tuple(str(col[0]).lower() for col in idx_columns if col[2])
    if keys != EXPECTED_INDEX_KEYS or set(includes) != set(EXPECTED_INDEX_INCLUDES):
        raise error_type(
            "Las columnas del índice IX_session_status_updated no coinciden con el contrato."
        )
