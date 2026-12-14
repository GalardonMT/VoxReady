"""Additive UK GDPR retention_policy schema hardening and verification for Azure SQL.

Builds directly on the existing ``dbo.retention_policy`` table by enforcing:
- trusted ``CHECK`` constraints on ``keep``, ``term_days`` (1..365 when
  ``full_recording``, ``NULL`` when ``metrics_only``) and ``version_label``;
- a filtered unique index ``UX_retention_policy_client_current`` guaranteeing
  at most one active (``is_current = 1``) policy per client;
- a unique index ``UX_retention_policy_client_version`` guaranteeing unique
  version labels per client.
"""

import re

RETENTION_ALLOWED_KEEP = ("full_recording", "metrics_only")
RETENTION_ALLOWED_PURGE_REASONS = (
    "metrics_only",
    "expired",
    "deletion_request",
    "missing_blob",
)
RETENTION_MIN_TERM_DAYS = 1
RETENTION_MAX_TERM_DAYS = 365

RETENTION_VALIDATION_STEPS = (
    """
IF OBJECT_ID(N'dbo.retention_policy', N'U') IS NULL
    THROW 51020, 'Falta la tabla base dbo.retention_policy en Azure SQL.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.retention_policy
    WHERE keep IS NULL OR keep NOT IN (N'full_recording', N'metrics_only')
)
    THROW 51021, 'dbo.retention_policy contiene valores invalidos en keep.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.retention_policy
    WHERE keep = N'full_recording'
      AND (term_days IS NULL OR term_days NOT BETWEEN 1 AND 365)
)
    THROW 51022, 'dbo.retention_policy tiene registros full_recording sin term_days valido (1..365).', 1;

IF EXISTS (
    SELECT 1 FROM dbo.retention_policy
    WHERE keep = N'metrics_only' AND term_days IS NOT NULL
)
    THROW 51023, 'dbo.retention_policy tiene registros metrics_only con term_days no nulo.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.retention_policy
    WHERE version_label IS NULL OR LEN(LTRIM(RTRIM(version_label))) = 0
)
    THROW 51024, 'dbo.retention_policy contiene registros sin version_label.', 1;

IF EXISTS (
    SELECT client_id
    FROM dbo.retention_policy
    WHERE is_current = 1
    GROUP BY client_id
    HAVING COUNT(*) > 1
)
    THROW 51025, 'dbo.retention_policy contiene multiples politicas activas (is_current=1) para un mismo cliente.', 1;

IF EXISTS (
    SELECT client_id, version_label
    FROM dbo.retention_policy
    GROUP BY client_id, version_label
    HAVING COUNT(*) > 1
)
    THROW 51026, 'dbo.retention_policy contiene etiquetas version_label duplicadas para un mismo cliente.', 1;
""",
)

RETENTION_CONSTRAINT_STEPS = (
    """
IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.retention_policy')
      AND name = N'CK_retention_policy_keep'
)
    ALTER TABLE dbo.retention_policy WITH CHECK
        ADD CONSTRAINT CK_retention_policy_keep
        CHECK (keep IN (N'full_recording', N'metrics_only'));

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.retention_policy')
      AND name = N'CK_retention_policy_term_days'
)
    ALTER TABLE dbo.retention_policy WITH CHECK
        ADD CONSTRAINT CK_retention_policy_term_days
        CHECK (
            (keep = N'full_recording' AND term_days BETWEEN 1 AND 365)
            OR (keep = N'metrics_only' AND term_days IS NULL)
        );

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.retention_policy')
      AND name = N'CK_retention_policy_version_label'
)
    ALTER TABLE dbo.retention_policy WITH CHECK
        ADD CONSTRAINT CK_retention_policy_version_label
        CHECK (LEN(LTRIM(RTRIM(version_label))) >= 1);
""",
)

RETENTION_INDEX_STEPS = (
    """
IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.retention_policy')
      AND name = N'UX_retention_policy_client_current'
)
    CREATE UNIQUE INDEX UX_retention_policy_client_current
        ON dbo.retention_policy (client_id)
        WHERE is_current = 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.retention_policy')
      AND name = N'UX_retention_policy_client_version'
)
    CREATE UNIQUE INDEX UX_retention_policy_client_version
        ON dbo.retention_policy (client_id, version_label);
""",
)

RETENTION_SESSION_COLUMN_STEPS = (
    """
IF OBJECT_ID(N'dbo.session', N'U') IS NULL
    THROW 51027, 'Falta la tabla base dbo.session en Azure SQL.', 1;

IF COL_LENGTH(N'dbo.session', N'media_purged_at') IS NULL
    ALTER TABLE dbo.session ADD media_purged_at DATETIME2 NULL;
IF COL_LENGTH(N'dbo.session', N'media_purge_reason') IS NULL
    ALTER TABLE dbo.session ADD media_purge_reason NVARCHAR(30) NULL;

IF OBJECT_ID(N'dbo.labeling_case', N'U') IS NOT NULL
   AND COL_LENGTH(N'dbo.labeling_case', N'evidence_purged_at') IS NULL
    ALTER TABLE dbo.labeling_case ADD evidence_purged_at DATETIME2 NULL;
""",
)

RETENTION_SESSION_CONSTRAINT_AND_INDEX_STEPS = (
    """
IF EXISTS (
    SELECT 1 FROM dbo.session
    WHERE media_purge_reason IS NOT NULL
      AND media_purge_reason NOT IN (N'metrics_only', N'expired', N'deletion_request', N'missing_blob')
)
    THROW 51028, 'dbo.session contiene valores invalidos en media_purge_reason.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.session')
      AND name = N'CK_session_media_purge_reason'
)
    ALTER TABLE dbo.session WITH CHECK
        ADD CONSTRAINT CK_session_media_purge_reason
        CHECK (
            media_purge_reason IS NULL
            OR media_purge_reason IN (N'metrics_only', N'expired', N'deletion_request', N'missing_blob')
        );

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.session')
      AND name = N'IX_session_retention_pending'
)
    CREATE INDEX IX_session_retention_pending
        ON dbo.session (status, media_purged_at, finished_at)
        WHERE is_deleted = 0 AND media_purged_at IS NULL;

IF OBJECT_ID(N'dbo.labeling_case', N'U') IS NOT NULL
   AND NOT EXISTS (
       SELECT 1
       FROM sys.indexes
       WHERE object_id = OBJECT_ID(N'dbo.labeling_case')
         AND name = N'IX_labeling_case_evidence_pending'
   )
    CREATE INDEX IX_labeling_case_evidence_pending
        ON dbo.labeling_case (session_id, status, created_at)
        WHERE evidence_purged_at IS NULL AND recording_evidence_path IS NOT NULL;
""",
)

RETENTION_SCHEMA_STEPS = (
    *RETENTION_VALIDATION_STEPS,
    *RETENTION_CONSTRAINT_STEPS,
    *RETENTION_INDEX_STEPS,
    *RETENTION_SESSION_COLUMN_STEPS,
    *RETENTION_SESSION_CONSTRAINT_AND_INDEX_STEPS,
)

REQUIRED_RETENTION_COLUMNS = {
    "id": "uniqueidentifier",
    "client_id": "uniqueidentifier",
    "keep": "nvarchar",
    "term_days": "int",
    "version_label": "nvarchar",
    "is_current": "bit",
    "effective_from": "datetime2",
    "created_by": "uniqueidentifier",
    "created_at": "datetime2",
    "updated_at": "datetime2",
}

REQUIRED_RETENTION_CHECKS = (
    "CK_retention_policy_keep",
    "CK_retention_policy_term_days",
    "CK_retention_policy_version_label",
)


def _normalize_sql(text: str) -> str:
    return re.sub(r"[\s\[\]\(\)]+", "", (text or "").lower())


def migrate(cursor) -> None:
    """Apply additive, idempotent retention_policy constraints and unique indexes."""
    for statement in RETENTION_SCHEMA_STEPS:
        cursor.execute(statement)


def verify(cursor, error_type=RuntimeError) -> None:
    """Verify dbo.retention_policy columns, trusted CHECK constraints, and unique indexes."""
    cursor.execute(
        """SELECT name, TYPE_NAME(user_type_id), is_nullable
           FROM sys.columns
           WHERE object_id = OBJECT_ID(N'dbo.retention_policy')"""
    )
    columns = {
        str(row[0]).lower(): (str(row[1]).lower(), bool(row[2]))
        for row in cursor.fetchall()
    }
    for col_name, expected_type in REQUIRED_RETENTION_COLUMNS.items():
        actual = columns.get(col_name)
        if not actual or actual[0] != expected_type:
            raise error_type(
                f"Falta o no coincide dbo.retention_policy.{col_name} ({expected_type})."
            )
    if not columns["term_days"][1]:
        raise error_type(
            "dbo.retention_policy.term_days debe admitir NULL para politicas metrics_only."
        )

    for check_name in REQUIRED_RETENTION_CHECKS:
        cursor.execute(
            """SELECT is_disabled, is_not_trusted
               FROM sys.check_constraints
               WHERE parent_object_id = OBJECT_ID(N'dbo.retention_policy')
                 AND name = ?""",
            check_name,
        )
        row = cursor.fetchone()
        if not row or row[0] or row[1]:
            raise error_type(
                f"Falta la restriccion activa y confiable dbo.retention_policy.{check_name}."
            )

    cursor.execute(
        """SELECT name, is_unique, is_disabled, filter_definition
           FROM sys.indexes
           WHERE object_id = OBJECT_ID(N'dbo.retention_policy')
             AND name IN (
                 N'UX_retention_policy_client_current',
                 N'UX_retention_policy_client_version'
             )"""
    )
    indexes = {
        str(row[0]): (bool(row[1]), bool(row[2]), str(row[3] or ""))
        for row in cursor.fetchall()
    }

    current_idx = indexes.get("UX_retention_policy_client_current")
    if (
        not current_idx
        or not current_idx[0]
        or current_idx[1]
        or "is_current=1" not in _normalize_sql(current_idx[2])
    ):
        raise error_type(
            "Falta el indice unico filtrado activo UX_retention_policy_client_current en dbo.retention_policy."
        )

    version_idx = indexes.get("UX_retention_policy_client_version")
    if not version_idx or not version_idx[0] or version_idx[1]:
        raise error_type(
            "Falta el indice unico activo UX_retention_policy_client_version en dbo.retention_policy."
        )

    cursor.execute(
        """SELECT name, TYPE_NAME(user_type_id), is_nullable
           FROM sys.columns
           WHERE object_id = OBJECT_ID(N'dbo.session')
             AND name IN (N'media_purged_at', N'media_purge_reason')"""
    )
    session_cols = {
        str(row[0]).lower(): (str(row[1]).lower(), bool(row[2]))
        for row in cursor.fetchall()
    }
    if session_cols.get("media_purged_at") != ("datetime2", True):
        raise error_type(
            "Falta o no coincide dbo.session.media_purged_at (DATETIME2 NULL)."
        )
    if session_cols.get("media_purge_reason") != ("nvarchar", True):
        raise error_type(
            "Falta o no coincide dbo.session.media_purge_reason (NVARCHAR NULL)."
        )

    cursor.execute(
        """SELECT is_disabled, is_not_trusted
           FROM sys.check_constraints
           WHERE parent_object_id = OBJECT_ID(N'dbo.session')
             AND name = N'CK_session_media_purge_reason'"""
    )
    purge_check = cursor.fetchone()
    if not purge_check or purge_check[0] or purge_check[1]:
        raise error_type(
            "Falta la restriccion activa y confiable dbo.session.CK_session_media_purge_reason."
        )

    cursor.execute(
        """SELECT is_disabled, filter_definition
           FROM sys.indexes
           WHERE object_id = OBJECT_ID(N'dbo.session')
             AND name = N'IX_session_retention_pending'"""
    )
    pending_idx = cursor.fetchone()
    if (
        not pending_idx
        or pending_idx[0]
        or "media_purged_atisnull" not in _normalize_sql(str(pending_idx[1] or ""))
    ):
        raise error_type(
            "Falta el indice filtrado activo IX_session_retention_pending en dbo.session."
        )

    cursor.execute("SELECT OBJECT_ID(N'dbo.labeling_case', N'U')")
    has_labeling_case = cursor.fetchone()
    if has_labeling_case and has_labeling_case[0] is not None:
        cursor.execute(
            """SELECT TYPE_NAME(user_type_id), is_nullable
               FROM sys.columns
               WHERE object_id = OBJECT_ID(N'dbo.labeling_case')
                 AND name = N'evidence_purged_at'"""
        )
        ev_col = cursor.fetchone()
        if not ev_col or str(ev_col[0]).lower() != "datetime2" or not bool(ev_col[1]):
            raise error_type(
                "Falta o no coincide dbo.labeling_case.evidence_purged_at (DATETIME2 NULL)."
            )
        cursor.execute(
            """SELECT is_disabled, filter_definition
               FROM sys.indexes
               WHERE object_id = OBJECT_ID(N'dbo.labeling_case')
                 AND name = N'IX_labeling_case_evidence_pending'"""
        )
        ev_idx = cursor.fetchone()
        if (
            not ev_idx
            or ev_idx[0]
            or "evidence_purged_atisnull" not in _normalize_sql(str(ev_idx[1] or ""))
        ):
            raise error_type(
                "Falta el indice filtrado activo IX_labeling_case_evidence_pending en dbo.labeling_case."
            )
