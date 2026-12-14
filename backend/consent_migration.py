"""Additive UK GDPR biometric consent schema migration and verification for Azure SQL.

Builds directly on the existing ``dbo.consent`` table (``id``, ``session_id``,
``user_id``, ``accept_recording``, ``acknowledge_deletion``, ``policy_version``,
``consented_at``) by adding auditable tenant/retention snapshot columns,
enforcing trusted ``CHECK`` constraints so incomplete consents cannot exist in
SQL, and ensuring ``dbo.session`` accepts the ``consented`` lifecycle state.
"""

import re


CONSENT_ALLOWED_SESSION_STATUSES = (
    "created",
    "consented",
    "analyzing",
    "canceled",
    "failed",
    "completed",
)

CONSENT_COLUMN_STEPS = (
    """
IF OBJECT_ID(N'dbo.consent', N'U') IS NULL
    THROW 51010, 'Falta la tabla base dbo.consent en Azure SQL.', 1;

IF COL_LENGTH(N'dbo.consent', N'client_id') IS NULL
    ALTER TABLE dbo.consent ADD client_id UNIQUEIDENTIFIER NULL;
IF COL_LENGTH(N'dbo.consent', N'retention_keep') IS NULL
    ALTER TABLE dbo.consent ADD retention_keep NVARCHAR(20) NULL;
IF COL_LENGTH(N'dbo.consent', N'retention_term_days') IS NULL
    ALTER TABLE dbo.consent ADD retention_term_days INT NULL;
IF COL_LENGTH(N'dbo.consent', N'ip_hash') IS NULL
    ALTER TABLE dbo.consent ADD ip_hash CHAR(64) NULL;
IF COL_LENGTH(N'dbo.consent', N'user_agent') IS NULL
    ALTER TABLE dbo.consent ADD user_agent NVARCHAR(300) NULL;
""",
)

CONSENT_DATA_BACKFILL_STEPS = (
    """
UPDATE c
SET c.client_id = s.client_id
FROM dbo.consent c
JOIN dbo.session s ON s.id = c.session_id
WHERE c.client_id IS NULL;

IF EXISTS (
    SELECT 1 FROM dbo.consent
    WHERE accept_recording <> 1 OR acknowledge_deletion <> 1
)
    THROW 51011, 'dbo.consent contiene registros incompletos (accept_recording o acknowledge_deletion en 0).', 1;

IF EXISTS (
    SELECT 1 FROM dbo.consent
    WHERE policy_version IS NULL OR LEN(LTRIM(RTRIM(policy_version))) = 0
)
    THROW 51012, 'dbo.consent contiene registros sin policy_version.', 1;
""",
)

CONSENT_CONSTRAINT_STEPS = (
    """
IF NOT EXISTS (
    SELECT 1
    FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID(N'dbo.consent')
      AND name = N'FK_consent_client'
)
    ALTER TABLE dbo.consent WITH CHECK
        ADD CONSTRAINT FK_consent_client FOREIGN KEY (client_id) REFERENCES dbo.client(id);

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.consent')
      AND name = N'CK_consent_both_accepted'
)
    ALTER TABLE dbo.consent WITH CHECK
        ADD CONSTRAINT CK_consent_both_accepted
        CHECK (accept_recording = 1 AND acknowledge_deletion = 1);

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.consent')
      AND name = N'CK_consent_policy_version'
)
    ALTER TABLE dbo.consent WITH CHECK
        ADD CONSTRAINT CK_consent_policy_version
        CHECK (LEN(LTRIM(RTRIM(policy_version))) >= 1);

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.consent')
      AND name = N'CK_consent_retention_keep'
)
    ALTER TABLE dbo.consent WITH CHECK
        ADD CONSTRAINT CK_consent_retention_keep
        CHECK (retention_keep IS NULL OR retention_keep IN (N'full_recording', N'metrics_only'));
""",
)

CONSENT_INDEX_STEPS = (
    """
IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes i
    JOIN sys.index_columns ic
      ON ic.object_id = i.object_id AND ic.index_id = i.index_id
    JOIN sys.columns c
      ON c.object_id = ic.object_id AND c.column_id = ic.column_id
    WHERE i.object_id = OBJECT_ID(N'dbo.consent')
      AND i.is_unique = 1
      AND i.is_disabled = 0
      AND ic.is_included_column = 0
    GROUP BY i.index_id
    HAVING COUNT(*) = 1 AND MAX(c.name) = N'session_id'
)
    CREATE UNIQUE INDEX UQ_consent_session ON dbo.consent (session_id);

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.consent')
      AND name = N'IX_consent_client_user'
)
    CREATE INDEX IX_consent_client_user
        ON dbo.consent (client_id, user_id, consented_at DESC)
        WHERE client_id IS NOT NULL;
""",
)

CONSENT_SESSION_STATUS_STEPS = (
    """
IF EXISTS (
    SELECT 1 FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.session')
      AND name = N'CK_session_status'
      AND (LOWER(definition) LIKE N'%''cancelled''%'
           OR LOWER(definition) NOT LIKE N'%''canceled''%'
           OR LOWER(definition) NOT LIKE N'%''consented''%')
)
    ALTER TABLE dbo.session DROP CONSTRAINT CK_session_status;

UPDATE dbo.session
SET status = CASE
    WHEN LOWER(LTRIM(RTRIM(status))) IN (N'processing', N'analyzing') THEN N'analyzing'
    WHEN LOWER(LTRIM(RTRIM(status))) IN (N'canceled', N'cancelled') THEN N'canceled'
    ELSE LOWER(LTRIM(RTRIM(status)))
END
WHERE status NOT IN (N'created', N'consented', N'analyzing', N'canceled', N'failed', N'completed')
  AND LOWER(LTRIM(RTRIM(status))) IN (
      N'created', N'consented', N'processing', N'analyzing', N'canceled', N'cancelled', N'failed', N'completed'
  );

IF EXISTS (
    SELECT 1
    FROM dbo.session
    WHERE status IS NULL
       OR status NOT IN (N'created', N'consented', N'analyzing', N'canceled', N'failed', N'completed')
)
    THROW 51013, 'dbo.session contiene estados fuera del conjunto canonico con consented.', 1;

IF EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.session')
      AND name = N'CK_session_status'
      AND (LOWER(definition) NOT LIKE N'%''consented''%'
           OR LOWER(definition) NOT LIKE N'%''canceled''%'
           OR LOWER(definition) LIKE N'%''cancelled''%')
)
BEGIN
    ALTER TABLE dbo.session DROP CONSTRAINT CK_session_status;
END;

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dbo.session')
      AND name = N'CK_session_status'
)
    ALTER TABLE dbo.session WITH CHECK
        ADD CONSTRAINT CK_session_status
        CHECK (status IN (N'created', N'consented', N'analyzing', N'canceled', N'failed', N'completed'));
""",
)

CONSENT_SCHEMA_STEPS = (
    CONSENT_COLUMN_STEPS
    + CONSENT_DATA_BACKFILL_STEPS
    + CONSENT_CONSTRAINT_STEPS
    + CONSENT_INDEX_STEPS
    + CONSENT_SESSION_STATUS_STEPS
)

EXPECTED_CONSENT_COLUMNS = {
    "id": ("uniqueidentifier", False),
    "session_id": ("uniqueidentifier", False),
    "user_id": ("uniqueidentifier", False),
    "accept_recording": ("bit", False),
    "acknowledge_deletion": ("bit", False),
    "policy_version": ("nvarchar", False),
    "consented_at": ("datetime2", False),
    "client_id": ("uniqueidentifier", True),
    "retention_keep": ("nvarchar", True),
    "retention_term_days": ("int", True),
    "ip_hash": ("char", True),
    "user_agent": ("nvarchar", True),
}

REQUIRED_CONSENT_CHECKS = (
    "CK_consent_both_accepted",
    "CK_consent_policy_version",
    "CK_consent_retention_keep",
)


def _extract_quoted_literals(definition):
    return {match.lower() for match in re.findall(r"'([^']+)'", str(definition or ""))}


def migrate(cursor):
    """Apply additive consent schema migration and extend CK_session_status."""
    for step in CONSENT_SCHEMA_STEPS:
        cursor.execute(step)


def verify(cursor, error_type=RuntimeError):
    """Verify dbo.consent columns, trusted constraints, unique session index, and CK_session_status."""
    for column, (expected_type, expected_nullable) in EXPECTED_CONSENT_COLUMNS.items():
        cursor.execute("SELECT COL_LENGTH(N'dbo.consent', ?)", column)
        length_row = cursor.fetchone()
        if not length_row or length_row[0] is None:
            raise error_type(
                f"Falta dbo.consent.{column}; ejecuta la preparación de Azure SQL."
            )
        cursor.execute(
            """SELECT TYPE_NAME(user_type_id), is_nullable
               FROM sys.columns
               WHERE object_id = OBJECT_ID(N'dbo.consent') AND name = ?""",
            column,
        )
        col_row = cursor.fetchone()
        if (
            not col_row
            or str(col_row[0]).lower() != expected_type
            or bool(col_row[1]) != expected_nullable
        ):
            raise error_type(
                f"La definición de dbo.consent.{column} no coincide con el esquema auditable."
            )

    cursor.execute(
        """SELECT is_disabled, is_not_trusted
           FROM sys.foreign_keys
           WHERE parent_object_id = OBJECT_ID(N'dbo.consent')
             AND name = N'FK_consent_client'"""
    )
    fk_row = cursor.fetchone()
    if not fk_row or fk_row[0] or fk_row[1]:
        raise error_type("Falta la clave foránea activa y confiable FK_consent_client en dbo.consent.")

    for check_name in REQUIRED_CONSENT_CHECKS:
        cursor.execute(
            """SELECT is_disabled, is_not_trusted
               FROM sys.check_constraints
               WHERE parent_object_id = OBJECT_ID(N'dbo.consent')
                 AND name = ?""",
            check_name,
        )
        chk_row = cursor.fetchone()
        if not chk_row or chk_row[0] or chk_row[1]:
            raise error_type(
                f"Falta la restricción activa y confiable {check_name} en dbo.consent."
            )

    cursor.execute(
        """SELECT i.index_id
           FROM sys.indexes i
           JOIN sys.index_columns ic
             ON ic.object_id = i.object_id AND ic.index_id = i.index_id
           JOIN sys.columns c
             ON c.object_id = ic.object_id AND c.column_id = ic.column_id
           WHERE i.object_id = OBJECT_ID(N'dbo.consent')
             AND i.is_unique = 1
             AND i.is_disabled = 0
             AND ic.is_included_column = 0
           GROUP BY i.index_id
           HAVING COUNT(*) = 1 AND MAX(c.name) = N'session_id'"""
    )
    if cursor.fetchone() is None:
        raise error_type("Falta un índice único activo sobre dbo.consent(session_id).")

    cursor.execute(
        """SELECT is_unique, is_disabled, has_filter
           FROM sys.indexes
           WHERE object_id = OBJECT_ID(N'dbo.consent')
             AND name = N'IX_consent_client_user'"""
    )
    idx_row = cursor.fetchone()
    if not idx_row or bool(idx_row[0]) or idx_row[1] or not bool(idx_row[2]):
        raise error_type("Falta el índice filtrado activo IX_consent_client_user en dbo.consent.")

    cursor.execute(
        """SELECT is_disabled, is_not_trusted, definition
           FROM sys.check_constraints
           WHERE parent_object_id = OBJECT_ID(N'dbo.session')
             AND name = N'CK_session_status'"""
    )
    status_check = cursor.fetchone()
    if not status_check or status_check[0] or status_check[1]:
        raise error_type("Falta la restricción activa y confiable CK_session_status en dbo.session.")
    allowed_statuses = _extract_quoted_literals(status_check[2])
    if allowed_statuses != set(CONSENT_ALLOWED_SESSION_STATUSES):
        raise error_type(
            "La restricción CK_session_status debe incluir exactamente los 6 estados canónicos (incluyendo consented)."
        )
