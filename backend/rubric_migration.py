"""Additive rubric editor schema. No historical scores or descriptors are seeded."""

SCHEMA_STEPS = (
    """IF OBJECT_ID(N'dbo.rubric_descriptor',N'U') IS NULL
       CREATE TABLE dbo.rubric_descriptor (
         id UNIQUEIDENTIFIER NOT NULL PRIMARY KEY,
         rubric_area_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.rubric_area(id),
         level NVARCHAR(10) NOT NULL CHECK(level IN ('high','medium','low')),
         description NVARCHAR(1000) NOT NULL,
         created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
         updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
         CONSTRAINT UQ_rubric_descriptor_area_level UNIQUE(rubric_area_id,level)
       );""",
    """IF OBJECT_ID(N'dbo.rubric_edit_draft',N'U') IS NULL
       CREATE TABLE dbo.rubric_edit_draft (
         draft_slot TINYINT NOT NULL PRIMARY KEY CHECK(draft_slot=1),
         id UNIQUEIDENTIFIER NOT NULL UNIQUE,
         source_version_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.rubric_version(id),
         version_label NVARCHAR(20) NOT NULL,
         revision INT NOT NULL CHECK(revision>=1),
         areas_json NVARCHAR(MAX) NOT NULL CHECK(ISJSON(areas_json)=1),
         updated_by UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.app_user(id),
         created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
         updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
       );""",
    """IF OBJECT_ID(N'dbo.rubric_publication',N'U') IS NULL
       CREATE TABLE dbo.rubric_publication (
         id UNIQUEIDENTIFIER NOT NULL PRIMARY KEY REFERENCES dbo.rubric_version(id),
         source_version_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.rubric_version(id),
         actor_user_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.app_user(id),
         draft_id UNIQUEIDENTIFIER NOT NULL,
         draft_revision INT NOT NULL,
         published_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
       );""",
)


def migrate(cursor):
    for step in SCHEMA_STEPS:
        cursor.execute(step)


def verify(cursor):
    for table, columns in {
        'rubric_descriptor': ('rubric_area_id', 'level', 'description'),
        'rubric_edit_draft': ('draft_slot', 'id', 'source_version_id', 'version_label',
                              'revision', 'areas_json', 'updated_by', 'updated_at'),
        'rubric_publication': ('id', 'source_version_id', 'actor_user_id', 'draft_id', 'draft_revision'),
    }.items():
        for column in columns:
            cursor.execute('SELECT COL_LENGTH(?,?)', 'dbo.' + table, column)
            if cursor.fetchone()[0] is None:
                raise RuntimeError(f'Falta dbo.{table}.{column}; ejecuta la preparación de Azure SQL.')
