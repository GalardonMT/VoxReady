"""Additive UK GDPR deletion_request schema hardening and verification for Azure SQL.

Builds directly on the existing ``dbo.deletion_request`` table by adding:
- ``scope`` (``single_session`` | ``all_recordings`` | ``full_account``),
  ``resolution_note``, and ``execution_summary_json``;
- trusted ``CHECK`` constraints on status, scope/session consistency, and
  processing metadata;
- filtered unique indexes preventing duplicate pending deletion requests per
  user/scope or user/session under concurrency.
"""

import re

DELETION_ALLOWED_SCOPES = ("single_session", "all_recordings", "full_account")
DELETION_ALLOWED_STATUSES = ("pending", "completed", "rejected")

DELETION_COLUMN_STEPS = (
    """
IF OBJECT_ID(N'dbo.deletion_request', N'U') IS NULL
    THROW 51030, 'Falta la tabla base dbo.deletion_request en Azure SQL.', 1;

IF COL_LENGTH(N'dbo.deletion_request', N'scope') IS NULL
    ALTER TABLE dbo.deletion_request ADD scope NVARCHAR(30) NOT NULL
        CONSTRAINT DF_deletion_request_scope DEFAULT N'all_recordings';
IF COL_LENGTH(N'dbo.deletion_request', N'resolution_note') IS NULL
    ALTER TABLE dbo.deletion_request ADD resolution_note NVARCHAR(500) NULL;
IF COL_LENGTH(N'dbo.deletion_request', N'execution_summary_json') IS NULL
    ALTER TABLE dbo.deletion_request ADD execution_summary_json NVARCHAR(MAX) NULL;
""",
)

DELETION_VALIDATION_AND_CONSTRAINT_STEPS = (
    """
UPDATE dbo.deletion_request
SET scope = N'single_session'
WHERE session_id IS NOT NULL AND scope = N'all_recordings';

IF EXISTS (
    SELECT 1 FROM dbo.deletion_request
    WHERE status IS NULL OR status NOT IN (N'pending', N'completed', N'rejected')
)
    THROW 51031, 'dbo.deletion_request contiene valores invalidos en status.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.deletion_request
    WHERE scope IS NULL OR scope NOT IN (N'single_session', N'all_recordings', N'full_account')
)
    THROW 51032, 'dbo.deletion_request contiene valores invalidos en scope.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.deletion_request
    WHERE (scope = N'single_session' AND session_id IS NULL)
       OR (scope IN (N'all_recordings', N'full_account') AND session_id IS NOT NULL)
)
    THROW 51033, 'dbo.deletion_request tiene incoherencia entre scope y session_id.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.deletion_request
    WHERE (status = N'pending' AND (processed_at IS NOT NULL OR processed_by IS NOT NULL))
       OR (status IN (N'completed', N'rejected') AND (processed_at IS NULL OR processed_by IS NULL))
)
    THROW 51034, 'dbo.deletion_request tiene metadatos de procesamiento incoherentes con status.', 1;

IF EXISTS (
    SELECT subject_user_id, scope
    FROM dbo.deletion_request
    WHERE status = N'pending' AND session_id IS NULL
    GROUP BY subject_user_id, scope
    HAVING COUNT(*) > 1
)
    THROW 51035, 'dbo.deletion_request tiene solicitudes pendientes duplicadas por usuario y alcance.', 1;

IF EXISTS (
    SELECT subject_user_id, session_id
    FROM dbo.deletion_request
    WHERE status = N'pending' AND session_id IS NOT NULL
    GROUP BY subject_user_id, session_id
    HAVING COUNT(*) > 1
)
    THROW 51036, 'dbo.deletion_request tiene solicitudes pendientes duplicadas para la misma sesion.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.deletion_request')
      AND name = N'CK_deletion_request_status'
)
    ALTER TABLE dbo.deletion_request WITH CHECK
        ADD CONSTRAINT CK_deletion_request_status
        CHECK (status IN (N'pending', N'completed', N'rejected'));

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.deletion_request')
      AND name = N'CK_deletion_request_scope'
)
    ALTER TABLE dbo.deletion_request WITH CHECK
        ADD CONSTRAINT CK_deletion_request_scope
        CHECK (scope IN (N'single_session', N'all_recordings', N'full_account'));

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.deletion_request')
      AND name = N'CK_deletion_request_scope_session'
)
    ALTER TABLE dbo.deletion_request WITH CHECK
        ADD CONSTRAINT CK_deletion_request_scope_session
        CHECK (
            (scope = N'single_session' AND session_id IS NOT NULL)
            OR (scope IN (N'all_recordings', N'full_account') AND session_id IS NULL)
        );

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.deletion_request')
      AND name = N'CK_deletion_request_processed'
)
    ALTER TABLE dbo.deletion_request WITH CHECK
        ADD CONSTRAINT CK_deletion_request_processed
        CHECK (
            (status = N'pending' AND processed_at IS NULL AND processed_by IS NULL)
            OR (status IN (N'completed', N'rejected') AND processed_at IS NOT NULL AND processed_by IS NOT NULL)
        );
""",
)

DELETION_INDEX_STEPS = (
    """
IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.deletion_request')
      AND name = N'UX_deletion_request_pending_user_scope'
)
    CREATE UNIQUE INDEX UX_deletion_request_pending_user_scope
        ON dbo.deletion_request (subject_user_id, scope)
        WHERE status = N'pending' AND session_id IS NULL;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.deletion_request')
      AND name = N'UX_deletion_request_pending_session'
)
    CREATE UNIQUE INDEX UX_deletion_request_pending_session
        ON dbo.deletion_request (subject_user_id, session_id)
        WHERE status = N'pending' AND session_id IS NOT NULL;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.deletion_request')
      AND name = N'IX_deletion_request_subject_requested'
)
    CREATE INDEX IX_deletion_request_subject_requested
        ON dbo.deletion_request (subject_user_id, requested_at DESC);
""",
)

DELETION_SCHEMA_STEPS = (
    *DELETION_COLUMN_STEPS,
    *DELETION_VALIDATION_AND_CONSTRAINT_STEPS,
    *DELETION_INDEX_STEPS,
)

REQUIRED_DELETION_COLUMNS = {
    "id": "uniqueidentifier",
    "client_id": "uniqueidentifier",
    "subject_user_id": "uniqueidentifier",
    "session_id": "uniqueidentifier",
    "scope": "nvarchar",
    "reason": "nvarchar",
    "status": "nvarchar",
    "requested_at": "datetime2",
    "processed_at": "datetime2",
    "processed_by": "uniqueidentifier",
    "resolution_note": "nvarchar",
    "execution_summary_json": "nvarchar",
    "created_at": "datetime2",
    "updated_at": "datetime2",
}

REQUIRED_DELETION_CHECKS = (
    "CK_deletion_request_status",
    "CK_deletion_request_scope",
    "CK_deletion_request_scope_session",
    "CK_deletion_request_processed",
)


def _normalize_sql(text: str) -> str:
    return re.sub(r"[\s\[\]\(\)]+", "", (text or "").lower())


def migrate(cursor) -> None:
    """Apply additive, idempotent deletion_request columns, constraints, and unique indexes."""
    for statement in DELETION_SCHEMA_STEPS:
        cursor.execute(statement)


def verify(cursor, error_type=RuntimeError) -> None:
    """Verify dbo.deletion_request columns, trusted CHECK constraints, and indexes."""
    cursor.execute(
        """SELECT name, TYPE_NAME(user_type_id), is_nullable
           FROM sys.columns
           WHERE object_id = OBJECT_ID(N'dbo.deletion_request')"""
    )
    columns = {
        str(row[0]).lower(): (str(row[1]).lower(), bool(row[2]))
        for row in cursor.fetchall()
    }
    for col_name, expected_type in REQUIRED_DELETION_COLUMNS.items():
        actual = columns.get(col_name)
        if not actual or actual[0] != expected_type:
            raise error_type(
                f"Falta o no coincide dbo.deletion_request.{col_name} ({expected_type})."
            )
    if columns["scope"][1]:
        raise error_type("dbo.deletion_request.scope debe ser NOT NULL.")

    for check_name in REQUIRED_DELETION_CHECKS:
        cursor.execute(
            """SELECT is_disabled, is_not_trusted
               FROM sys.check_constraints
               WHERE parent_object_id = OBJECT_ID(N'dbo.deletion_request')
                 AND name = ?""",
            check_name,
        )
        row = cursor.fetchone()
        if not row or row[0] or row[1]:
            raise error_type(
                f"Falta la restriccion activa y confiable dbo.deletion_request.{check_name}."
            )

    cursor.execute(
        """SELECT name, is_unique, is_disabled, filter_definition
           FROM sys.indexes
           WHERE object_id = OBJECT_ID(N'dbo.deletion_request')
             AND name IN (
                 N'UX_deletion_request_pending_user_scope',
                 N'UX_deletion_request_pending_session',
                 N'IX_deletion_request_subject_requested'
             )"""
    )
    indexes = {
        str(row[0]): (bool(row[1]), bool(row[2]), str(row[3] or ""))
        for row in cursor.fetchall()
    }

    user_scope_idx = indexes.get("UX_deletion_request_pending_user_scope")
    if (
        not user_scope_idx
        or not user_scope_idx[0]
        or user_scope_idx[1]
        or "status=n'pending'" not in _normalize_sql(user_scope_idx[2]).replace("status='pending'", "status=n'pending'")
    ):
        raise error_type(
            "Falta el indice unico filtrado activo UX_deletion_request_pending_user_scope en dbo.deletion_request."
        )

    session_idx = indexes.get("UX_deletion_request_pending_session")
    if (
        not session_idx
        or not session_idx[0]
        or session_idx[1]
        or "session_idisnotnull" not in _normalize_sql(session_idx[2])
    ):
        raise error_type(
            "Falta el indice unico filtrado activo UX_deletion_request_pending_session en dbo.deletion_request."
        )

    subject_idx = indexes.get("IX_deletion_request_subject_requested")
    if not subject_idx or subject_idx[1]:
        raise error_type(
            "Falta el indice activo IX_deletion_request_subject_requested en dbo.deletion_request."
        )
