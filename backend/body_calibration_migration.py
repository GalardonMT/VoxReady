"""Additive schema for versioned bodily references and capture authorization."""

TABLE_COLUMNS = {
    "body_baseline": ("id", "user_id", "client_id", "source_session_id", "capture_id", "revision",
                      "reference_json", "created_at"),
    "session_body_consent": ("id", "session_id", "user_id", "client_id", "policy_version",
                             "notice_version", "accepted_at"),
    "body_capture_lease": ("client_id", "user_id", "lease_id", "expires_at"),
    "session_body_reference": ("session_id", "user_id", "client_id", "reference_id", "consent_id",
                               "action", "contract_version", "scoring_version", "result_json",
                               "idempotency_key", "request_digest", "created_at"),
}

SCHEMA_STEPS = (
    """IF COL_LENGTH(N'dbo.session',N'body_calibration_contract_version') IS NULL
       ALTER TABLE dbo.[session] ADD body_calibration_contract_version NVARCHAR(32) NULL;""",
    """IF OBJECT_ID(N'dbo.body_baseline', N'U') IS NULL
       CREATE TABLE dbo.body_baseline (
           id UNIQUEIDENTIFIER NOT NULL PRIMARY KEY,
           user_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.app_user(id),
           client_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.client(id),
           source_session_id UNIQUEIDENTIFIER NOT NULL,
           capture_id UNIQUEIDENTIFIER NOT NULL,
           revision INT NOT NULL CHECK(revision >= 1),
           reference_json NVARCHAR(MAX) NOT NULL
               CHECK(ISJSON(reference_json) = 1 AND DATALENGTH(reference_json) <= 24000),
           created_at DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME(),
           CONSTRAINT UQ_body_baseline_revision UNIQUE(client_id,user_id,revision),
           CONSTRAINT UQ_body_baseline_capture UNIQUE(client_id,user_id,capture_id)
       );""",
    """IF OBJECT_ID(N'dbo.session_body_consent', N'U') IS NULL
       CREATE TABLE dbo.session_body_consent (
           id UNIQUEIDENTIFIER NOT NULL PRIMARY KEY,
           session_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.[session](id),
           user_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.app_user(id),
           client_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.client(id),
           policy_version NVARCHAR(64) NOT NULL,
           notice_version NVARCHAR(64) NOT NULL,
           accepted_at DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME(),
           CONSTRAINT UQ_session_body_consent_version
               UNIQUE(session_id,client_id,user_id,policy_version,notice_version)
       );""",
    """IF OBJECT_ID(N'dbo.body_capture_lease', N'U') IS NULL
       CREATE TABLE dbo.body_capture_lease (
           client_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.client(id),
           user_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.app_user(id),
           lease_id UNIQUEIDENTIFIER NOT NULL,
           expires_at DATETIME2(3) NOT NULL,
           CONSTRAINT PK_body_capture_lease PRIMARY KEY(client_id,user_id)
       );""",
    """IF OBJECT_ID(N'dbo.session_body_reference', N'U') IS NULL
       CREATE TABLE dbo.session_body_reference (
           session_id UNIQUEIDENTIFIER NOT NULL PRIMARY KEY REFERENCES dbo.[session](id),
           user_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.app_user(id),
           client_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.client(id),
           reference_id UNIQUEIDENTIFIER NULL REFERENCES dbo.body_baseline(id),
           consent_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.session_body_consent(id),
           action NVARCHAR(20) NOT NULL CHECK(action IN ('create_and_bind','reuse','unavailable')),
           contract_version NVARCHAR(32) NOT NULL,
           scoring_version NVARCHAR(64) NOT NULL,
           result_json NVARCHAR(MAX) NOT NULL
               CHECK(ISJSON(result_json)=1 AND DATALENGTH(result_json)<=24000),
           idempotency_key UNIQUEIDENTIFIER NOT NULL,
           request_digest CHAR(64) NOT NULL,
           created_at DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME(),
           CONSTRAINT CK_session_body_reference_mode CHECK(
               (action='unavailable' AND reference_id IS NULL)
               OR (action IN ('create_and_bind','reuse') AND reference_id IS NOT NULL)),
           CONSTRAINT UQ_session_body_reference_key UNIQUE(client_id,user_id,idempotency_key)
       );""",
)


def migrate(cursor):
    for step in SCHEMA_STEPS:
        cursor.execute(step)


def verify(cursor):
    if cursor.execute("SELECT COL_LENGTH(N'dbo.session',N'body_calibration_contract_version')").fetchone()[0] is None:
        raise RuntimeError("Falta dbo.session.body_calibration_contract_version.")
    for table, columns in TABLE_COLUMNS.items():
        for column in columns:
            if cursor.execute("SELECT COL_LENGTH(?,?)", f"dbo.{table}", column).fetchone()[0] is None:
                raise RuntimeError(f"Falta dbo.{table}.{column} para la referencia corporal.")
    for table, constraint in (
        ("body_baseline", "UQ_body_baseline_revision"),
        ("body_baseline", "UQ_body_baseline_capture"),
        ("session_body_consent", "UQ_session_body_consent_version"),
        ("body_capture_lease", "PK_body_capture_lease"),
        ("session_body_reference", "UQ_session_body_reference_key"),
    ):
        row = cursor.execute("""SELECT is_unique,is_disabled FROM sys.indexes
            WHERE object_id=OBJECT_ID(?) AND name=?""", f"dbo.{table}", constraint).fetchone()
        if not row or not row[0] or row[1]:
            raise RuntimeError(f"Falta la restricción activa {constraint}.")


def rollback_empty(cursor):
    """Reverse an unused installation. Once populated, retain history on rollback."""
    for table in TABLE_COLUMNS:
        exists = cursor.execute("SELECT OBJECT_ID(?,N'U')", f"dbo.{table}").fetchone()[0]
        if exists is not None and cursor.execute(f"SELECT TOP 1 1 FROM dbo.{table} WITH (TABLOCKX,HOLDLOCK)").fetchone():
            raise RuntimeError("La migración contiene datos. Desactiva la función y conserva las tablas.")
    column_exists = cursor.execute(
        "SELECT COL_LENGTH(N'dbo.session',N'body_calibration_contract_version')"
    ).fetchone()[0] is not None
    if column_exists and cursor.execute("""SELECT TOP 1 1 FROM dbo.[session] WITH (TABLOCKX,HOLDLOCK)
            WHERE body_calibration_contract_version IS NOT NULL""").fetchone():
        raise RuntimeError("La migración contiene sesiones habilitadas. Conserva el contrato.")
    for table in reversed(TABLE_COLUMNS):
        cursor.execute(f"DROP TABLE IF EXISTS dbo.{table}")
    if column_exists:
        cursor.execute("ALTER TABLE dbo.[session] DROP COLUMN body_calibration_contract_version")
