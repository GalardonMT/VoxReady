-- =============================================================================
-- VoxReady — 01_schema_completo.sql
-- Esquema completo e idempotente para Azure SQL Database (SQL Server).
-- Tablas activas incluidas: 44
-- Colacion recomendada de la base de datos: SQL_Latin1_General_CP1_CI_AS
-- =============================================================================
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
SET XACT_ABORT ON;
GO

-- -----------------------------------------------------------------------------
-- 1. TABLAS, CLAVES PRIMARIAS Y RESTRICCIONES UNICAS
-- -----------------------------------------------------------------------------
IF OBJECT_ID(N'dbo.[analysis_job]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[analysis_job] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [session_id] UNIQUEIDENTIFIER NOT NULL,
        [status] NVARCHAR(20) NOT NULL DEFAULT ('queued'),
        [rubric_version_id] UNIQUEIDENTIFIER NOT NULL,
        [estimated_seconds] INT NULL,
        [started_at] DATETIME2 NULL,
        [completed_at] DATETIME2 NULL,
        [failure_reason] NVARCHAR(500) NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [failure_code] NVARCHAR(64) NULL,
        [is_retryable] BIT NOT NULL CONSTRAINT [DF_analysis_job_is_retryable] DEFAULT ((1)),
        [attempt_no] INT NOT NULL CONSTRAINT [DF_analysis_job_attempt_no] DEFAULT ((1)),
        CONSTRAINT [PK_analysis_job] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[analysis_pipeline_result]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[analysis_pipeline_result] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [analysis_job_id] UNIQUEIDENTIFIER NOT NULL,
        [pipeline] NVARCHAR(20) NOT NULL,
        [status] NVARCHAR(20) NOT NULL DEFAULT ('pending'),
        [summary_json] NVARCHAR(MAX) NULL,
        [raw_blob_path] NVARCHAR(400) NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_analysis_pipeline_result] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[app_user]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[app_user] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [client_id] UNIQUEIDENTIFIER NULL,
        [email] NVARCHAR(255) NOT NULL,
        [display_name] NVARCHAR(150) NOT NULL,
        [role] NVARCHAR(30) NOT NULL DEFAULT ('spokesperson'),
        [preferred_language] CHAR(2) NOT NULL DEFAULT ('es'),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [is_deleted] BIT NOT NULL DEFAULT ((0)),
        [deleted_at] DATETIME2 NULL,
        [password] NVARCHAR(255) NULL,
        [password_hash] NVARCHAR(255) NULL,
        [account_status] NVARCHAR(20) NOT NULL CONSTRAINT [DF_app_user_account_status] DEFAULT ('active'),
        CONSTRAINT [PK_app_user] PRIMARY KEY CLUSTERED ([id]),
        CONSTRAINT [UQ_app_user_1F9B32] UNIQUE ([email])
    );
END;
GO

IF OBJECT_ID(N'dbo.[area_score]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[area_score] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [report_id] UNIQUEIDENTIFIER NOT NULL,
        [rubric_area_id] UNIQUEIDENTIFIER NOT NULL,
        [value] INT NOT NULL,
        CONSTRAINT [PK_area_score] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[audit_event]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[audit_event] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [client_id] UNIQUEIDENTIFIER NULL,
        [actor_user_id] UNIQUEIDENTIFIER NULL,
        [event_type] NVARCHAR(40) NOT NULL,
        [entity_type] NVARCHAR(40) NULL,
        [entity_id] UNIQUEIDENTIFIER NULL,
        [detail_json] NVARCHAR(MAX) NULL,
        [occurred_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_audit_event] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[client]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[client] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [name] NVARCHAR(150) NOT NULL,
        [status] NVARCHAR(20) NOT NULL DEFAULT ('active'),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [is_deleted] BIT NOT NULL DEFAULT ((0)),
        [deleted_at] DATETIME2 NULL,
        [description] NVARCHAR(2000) NULL,
        CONSTRAINT [PK_client] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[consent]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[consent] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [session_id] UNIQUEIDENTIFIER NOT NULL,
        [user_id] UNIQUEIDENTIFIER NOT NULL,
        [accept_recording] BIT NOT NULL DEFAULT ((1)),
        [acknowledge_deletion] BIT NOT NULL DEFAULT ((1)),
        [policy_version] NVARCHAR(50) NOT NULL DEFAULT ('v1.0'),
        [consented_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [client_id] UNIQUEIDENTIFIER NULL,
        [retention_keep] NVARCHAR(20) NULL,
        [retention_term_days] INT NULL,
        [ip_hash] CHAR(64) NULL,
        [user_agent] NVARCHAR(300) NULL,
        CONSTRAINT [PK_consent] PRIMARY KEY CLUSTERED ([id]),
        CONSTRAINT [UQ_consent_79BF2F] UNIQUE ([session_id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[deletion_request]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[deletion_request] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [subject_user_id] UNIQUEIDENTIFIER NOT NULL,
        [session_id] UNIQUEIDENTIFIER NULL,
        [reason] NVARCHAR(500) NULL,
        [status] NVARCHAR(20) NOT NULL DEFAULT ('pending'),
        [requested_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [processed_at] DATETIME2 NULL,
        [processed_by] UNIQUEIDENTIFIER NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [scope] NVARCHAR(30) NOT NULL CONSTRAINT [DF_deletion_request_scope] DEFAULT (N'all_recordings'),
        [resolution_note] NVARCHAR(500) NULL,
        [execution_summary_json] NVARCHAR(MAX) NULL,
        CONSTRAINT [PK_deletion_request] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[entra_identity]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[entra_identity] (
        [tenant_id] UNIQUEIDENTIFIER NOT NULL,
        [object_id] UNIQUEIDENTIFIER NOT NULL,
        [user_id] UNIQUEIDENTIFIER NOT NULL,
        [issuer] NVARCHAR(512) COLLATE Latin1_General_100_BIN2 NOT NULL,
        [created_at] DATETIME2 NOT NULL CONSTRAINT [DF_entra_identity_created] DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_entra_identity] PRIMARY KEY CLUSTERED ([tenant_id], [object_id]),
        CONSTRAINT [UQ_entra_identity_user] UNIQUE ([user_id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[labeling_case]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[labeling_case] (
        [id] UNIQUEIDENTIFIER NOT NULL,
        [case_number] BIGINT IDENTITY(1,1) NOT NULL,
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [session_id] UNIQUEIDENTIFIER NOT NULL,
        [report_id] UNIQUEIDENTIFIER NOT NULL,
        [analysis_job_id] UNIQUEIDENTIFIER NOT NULL,
        [rubric_version_id] UNIQUEIDENTIFIER NOT NULL,
        [session_finished_at] DATETIME2(3) NOT NULL,
        [queue_reason] NVARCHAR(20) NOT NULL,
        [reason_detail_json] NVARCHAR(4000) NOT NULL,
        [ai_snapshot_json] NVARCHAR(MAX) NOT NULL,
        [snapshot_schema_version] SMALLINT NOT NULL,
        [source_status] NVARCHAR(20) NOT NULL,
        [recording_evidence_path] NVARCHAR(1024) NULL,
        [recording_version_id] NVARCHAR(255) NULL,
        [recording_sha256] BINARY(32) NULL,
        [recording_etag] NVARCHAR(255) NULL,
        [recording_content_type] NVARCHAR(100) NULL,
        [recording_duration_seconds] DECIMAL(12,3) NULL,
        [status] NVARCHAR(20) NOT NULL CONSTRAINT [DF_labeling_case_status] DEFAULT ('pending'),
        [lock_owner_id] UNIQUEIDENTIFIER NULL,
        [lock_token_hash] BINARY(32) NULL,
        [lock_acquired_at] DATETIME2(3) NULL,
        [lock_expires_at] DATETIME2(3) NULL,
        [lease_generation] BIGINT NOT NULL CONSTRAINT [DF_labeling_case_lease_generation] DEFAULT ((0)),
        [content_revision] BIGINT NOT NULL CONSTRAINT [DF_labeling_case_content_revision] DEFAULT ((1)),
        [resolved_by] UNIQUEIDENTIFIER NULL,
        [resolved_at] DATETIME2(3) NULL,
        [created_at] DATETIME2(3) NOT NULL CONSTRAINT [DF_labeling_case_created_at] DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2(3) NOT NULL CONSTRAINT [DF_labeling_case_updated_at] DEFAULT (sysutcdatetime()),
        [evidence_purged_at] DATETIME2 NULL,
        CONSTRAINT [PK_labeling_case] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[labeling_correction]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[labeling_correction] (
        [id] UNIQUEIDENTIFIER NOT NULL,
        [labeling_case_id] UNIQUEIDENTIFIER NULL,
        [session_id] UNIQUEIDENTIFIER NOT NULL,
        [metric_key] NVARCHAR(80) NULL,
        [ai_value] DECIMAL(12,4) NOT NULL,
        [corrected_value] DECIMAL(12,4) NOT NULL,
        [created_at] DATETIME2 NOT NULL CONSTRAINT [DF_labeling_correction_created] DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_labeling_correction] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[labeling_metric_correction]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[labeling_metric_correction] (
        [review_id] UNIQUEIDENTIFIER NOT NULL,
        [metric_key] NVARCHAR(80) NOT NULL,
        [mapping_version] SMALLINT NOT NULL,
        [unit] NVARCHAR(30) NOT NULL,
        [ai_value] DECIMAL(19,6) NOT NULL,
        [corrected_value] DECIMAL(19,6) NOT NULL,
        [comment] NVARCHAR(2000) NULL,
        [created_at] DATETIME2(3) NOT NULL CONSTRAINT [DF_labeling_metric_correction_created_at] DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_labeling_metric_correction] PRIMARY KEY CLUSTERED ([review_id], [metric_key])
    );
END;
GO

IF OBJECT_ID(N'dbo.[labeling_review]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[labeling_review] (
        [id] UNIQUEIDENTIFIER NOT NULL,
        [labeling_case_id] UNIQUEIDENTIFIER NOT NULL,
        [reviewer_id] UNIQUEIDENTIFIER NOT NULL,
        [review_no] INT NOT NULL,
        [overall_comment] NVARCHAR(4000) NOT NULL,
        [supersedes_review_id] UNIQUEIDENTIFIER NULL,
        [is_current] BIT NOT NULL CONSTRAINT [DF_labeling_review_is_current] DEFAULT ((1)),
        [idempotency_key] UNIQUEIDENTIFIER NOT NULL,
        [request_hash] BINARY(32) NOT NULL,
        [submitted_at] DATETIME2(3) NOT NULL CONSTRAINT [DF_labeling_review_submitted_at] DEFAULT (sysutcdatetime()),
        [created_at] DATETIME2(3) NOT NULL CONSTRAINT [DF_labeling_review_created_at] DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_labeling_review] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[labeling_rubric_correction]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[labeling_rubric_correction] (
        [review_id] UNIQUEIDENTIFIER NOT NULL,
        [rubric_area_id] UNIQUEIDENTIFIER NOT NULL,
        [ai_value] DECIMAL(6,2) NOT NULL,
        [corrected_value] DECIMAL(6,2) NOT NULL,
        [comment] NVARCHAR(2000) NULL,
        [created_at] DATETIME2(3) NOT NULL CONSTRAINT [DF_labeling_rubric_correction_created_at] DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_labeling_rubric_correction] PRIMARY KEY CLUSTERED ([review_id], [rubric_area_id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[legacy_access_profile]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[legacy_access_profile] (
        [user_id] UNIQUEIDENTIFIER NOT NULL,
        [recorded_at] DATETIME2 NOT NULL CONSTRAINT [DF_legacy_access_profile_recorded] DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_legacy_access_profile] PRIMARY KEY CLUSTERED ([user_id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[master_access]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[master_access] (
        [id] UNIQUEIDENTIFIER NOT NULL,
        [display_name] NVARCHAR(150) NOT NULL,
        [created_by] UNIQUEIDENTIFIER NOT NULL,
        [created_at] DATETIME2 NOT NULL CONSTRAINT [DF_master_access_created] DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL CONSTRAINT [DF_master_access_updated] DEFAULT (sysutcdatetime()),
        [token_hash] CHAR(64) COLLATE Latin1_General_100_BIN2 NULL,
        [expires_at] DATETIME2 NULL,
        [generation] INT NOT NULL CONSTRAINT [DF_master_access_generation] DEFAULT ((0)),
        [used_at] DATETIME2 NULL,
        [completed_user_id] UNIQUEIDENTIFIER NULL,
        CONSTRAINT [PK_master_access] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[microlesson]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[microlesson] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [title] NVARCHAR(150) NOT NULL,
        [topic_tag] NVARCHAR(50) NULL,
        [duration_minutes] INT NULL,
        [video_blob_path] NVARCHAR(400) NULL,
        [example_content] NVARCHAR(MAX) NULL,
        [status] NVARCHAR(20) NOT NULL DEFAULT ('active'),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [is_deleted] BIT NOT NULL DEFAULT ((0)),
        [deleted_at] DATETIME2 NULL,
        [scenario_id] UNIQUEIDENTIFIER NOT NULL,
        [learning_objective] NVARCHAR(MAX) NOT NULL,
        [theory_content] NVARCHAR(MAX) NOT NULL,
        [video_file_name] NVARCHAR(255) NULL,
        [video_content_type] NVARCHAR(100) NULL,
        [video_size_bytes] BIGINT NULL,
        CONSTRAINT [PK_microlesson] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[microlesson_assignment]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[microlesson_assignment] (
        [id] UNIQUEIDENTIFIER NOT NULL,
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [microlesson_id] UNIQUEIDENTIFIER NOT NULL,
        [user_id] UNIQUEIDENTIFIER NOT NULL,
        [status] NVARCHAR(20) NOT NULL CONSTRAINT [DF_microlesson_assignment_status] DEFAULT ('assigned'),
        [sort_order] INT NOT NULL,
        [assigned_by] UNIQUEIDENTIFIER NOT NULL,
        [assigned_at] DATETIME2(3) NOT NULL CONSTRAINT [DF_microlesson_assignment_assigned_at] DEFAULT (sysutcdatetime()),
        [started_at] DATETIME2(3) NULL,
        [completed_at] DATETIME2(3) NULL,
        [revoked_at] DATETIME2(3) NULL,
        [created_at] DATETIME2(3) NOT NULL CONSTRAINT [DF_microlesson_assignment_created_at] DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2(3) NOT NULL CONSTRAINT [DF_microlesson_assignment_updated_at] DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_microlesson_assignment] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[pending_access]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[pending_access] (
        [id] UNIQUEIDENTIFIER NOT NULL,
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [role] NVARCHAR(30) NOT NULL,
        [display_name] NVARCHAR(150) NOT NULL,
        [expected_email] NVARCHAR(255) NULL,
        [created_by] UNIQUEIDENTIFIER NOT NULL,
        [created_at] DATETIME2 NOT NULL CONSTRAINT [DF_pending_access_created] DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL CONSTRAINT [DF_pending_access_updated] DEFAULT (sysutcdatetime()),
        [token_hash] CHAR(64) COLLATE Latin1_General_100_BIN2 NULL,
        [expires_at] DATETIME2 NULL,
        [generation] INT NOT NULL CONSTRAINT [DF_pending_access_generation] DEFAULT ((0)),
        [used_at] DATETIME2 NULL,
        [completed_user_id] UNIQUEIDENTIFIER NULL,
        [account_choice] BIT NOT NULL CONSTRAINT [DF_pending_access_account_choice] DEFAULT ((0)),
        CONSTRAINT [PK_pending_access] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[question]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[question] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [client_id] UNIQUEIDENTIFIER NULL,
        [topic_id] UNIQUEIDENTIFIER NOT NULL,
        [text] NVARCHAR(500) NOT NULL,
        [source] NVARCHAR(20) NOT NULL DEFAULT ('ai'),
        [base_language] CHAR(2) NOT NULL DEFAULT ('es'),
        [avg_rating] DECIMAL(3,2) NULL,
        [rating_count] INT NOT NULL DEFAULT ((0)),
        [in_bank] BIT NOT NULL DEFAULT ((1)),
        [status] NVARCHAR(20) NOT NULL DEFAULT ('active'),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [is_deleted] BIT NOT NULL DEFAULT ((0)),
        [deleted_at] DATETIME2 NULL,
        [sort_order] INT NOT NULL CONSTRAINT [DF_question_sort_order] DEFAULT ((0)),
        CONSTRAINT [PK_question] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[recommendation]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[recommendation] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [user_id] UNIQUEIDENTIFIER NOT NULL,
        [title] NVARCHAR(150) NOT NULL,
        [detail] NVARCHAR(500) NOT NULL,
        [microlesson_id] UNIQUEIDENTIFIER NULL,
        [source] NVARCHAR(20) NOT NULL DEFAULT ('generated'),
        [status] NVARCHAR(20) NOT NULL DEFAULT ('active'),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_recommendation] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[recording]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[recording] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [session_id] UNIQUEIDENTIFIER NOT NULL,
        [blob_container] NVARCHAR(100) NOT NULL DEFAULT ('recordings'),
        [blob_path] NVARCHAR(400) NOT NULL,
        [content_type] NVARCHAR(50) NOT NULL DEFAULT ('video/webm'),
        [duration_seconds] INT NULL,
        [status] NVARCHAR(20) NOT NULL DEFAULT ('available'),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_recording] PRIMARY KEY CLUSTERED ([id]),
        CONSTRAINT [UQ_recording_8F4B81] UNIQUE ([session_id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[report]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[report] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [session_id] UNIQUEIDENTIFIER NOT NULL,
        [rubric_version_id] UNIQUEIDENTIFIER NOT NULL,
        [overall_score] INT NOT NULL,
        [narrative_strengths] NVARCHAR(MAX) NULL,
        [narrative_improvements] NVARCHAR(MAX) NULL,
        [cross_signal_observation] NVARCHAR(1000) NULL,
        [version_no] INT NOT NULL DEFAULT ((1)),
        [is_current] BIT NOT NULL DEFAULT ((1)),
        [generated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [analysis_job_id] UNIQUEIDENTIFIER NULL,
        CONSTRAINT [PK_report] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[retention_policy]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[retention_policy] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [keep] NVARCHAR(20) NOT NULL DEFAULT ('full_recording'),
        [term_days] INT NULL,
        [version_label] NVARCHAR(20) NOT NULL DEFAULT ('v1.0'),
        [is_current] BIT NOT NULL DEFAULT ((1)),
        [effective_from] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [created_by] UNIQUEIDENTIFIER NOT NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_retention_policy] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[rubric_area]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[rubric_area] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [rubric_version_id] UNIQUEIDENTIFIER NOT NULL,
        [area_key] NVARCHAR(30) NOT NULL,
        [name] NVARCHAR(60) NOT NULL,
        [channel] NVARCHAR(60) NOT NULL,
        [criteria] NVARCHAR(500) NOT NULL,
        [weight] INT NOT NULL,
        [sort_order] INT NOT NULL,
        CONSTRAINT [PK_rubric_area] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[rubric_descriptor]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[rubric_descriptor] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [rubric_area_id] UNIQUEIDENTIFIER NOT NULL,
        [level] NVARCHAR(10) NOT NULL,
        [description] NVARCHAR(1000) NOT NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_rubric_descriptor] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[rubric_edit_draft]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[rubric_edit_draft] (
        [draft_slot] TINYINT NOT NULL,
        [id] UNIQUEIDENTIFIER NOT NULL,
        [source_version_id] UNIQUEIDENTIFIER NOT NULL,
        [version_label] NVARCHAR(20) NOT NULL,
        [revision] INT NOT NULL,
        [areas_json] NVARCHAR(MAX) NOT NULL,
        [updated_by] UNIQUEIDENTIFIER NOT NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_rubric_edit_draft] PRIMARY KEY CLUSTERED ([draft_slot]),
        CONSTRAINT [UQ_rubric_edit_draft_500998] UNIQUE ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[rubric_metric_definition]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[rubric_metric_definition] (
        [metric_key] NVARCHAR(80) NOT NULL,
        [category] NVARCHAR(30) NOT NULL,
        [label] NVARCHAR(120) NOT NULL,
        [description] NVARCHAR(500) NOT NULL,
        [unit] NVARCHAR(30) NOT NULL,
        [min_value] DECIMAL(12,4) NOT NULL,
        [max_value] DECIMAL(12,4) NOT NULL,
        [step_value] DECIMAL(12,4) NOT NULL,
        [control] NVARCHAR(20) NOT NULL,
        [threshold_keys] NVARCHAR(300) NOT NULL,
        [sort_order] INT NOT NULL,
        CONSTRAINT [PK_rubric_metric_definition] PRIMARY KEY CLUSTERED ([metric_key]),
        CONSTRAINT [UQ_rubric_metric_definition_00177A] UNIQUE ([sort_order])
    );
END;
GO

IF OBJECT_ID(N'dbo.[rubric_metric_draft]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[rubric_metric_draft] (
        [id] UNIQUEIDENTIFIER NOT NULL,
        [source_version_id] UNIQUEIDENTIFIER NOT NULL,
        [version_label] NVARCHAR(20) NOT NULL,
        [revision] INT NOT NULL CONSTRAINT [DF_rubric_metric_draft_revision] DEFAULT ((1)),
        [draft_slot] TINYINT NOT NULL CONSTRAINT [DF_rubric_metric_draft_slot] DEFAULT ((1)),
        [created_at] DATETIME2 NOT NULL CONSTRAINT [DF_rubric_metric_draft_created] DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_rubric_metric_draft] PRIMARY KEY CLUSTERED ([id]),
        CONSTRAINT [UQ_rubric_metric_draft_slot] UNIQUE ([draft_slot])
    );
END;
GO

IF OBJECT_ID(N'dbo.[rubric_metric_draft_value]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[rubric_metric_draft_value] (
        [draft_id] UNIQUEIDENTIFIER NOT NULL,
        [metric_key] NVARCHAR(80) NOT NULL,
        [thresholds_json] NVARCHAR(1000) NOT NULL,
        CONSTRAINT [PK_rubric_metric_draft_value] PRIMARY KEY CLUSTERED ([draft_id], [metric_key])
    );
END;
GO

IF OBJECT_ID(N'dbo.[rubric_metric_value]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[rubric_metric_value] (
        [rubric_version_id] UNIQUEIDENTIFIER NOT NULL,
        [metric_key] NVARCHAR(80) NOT NULL,
        [thresholds_json] NVARCHAR(1000) NOT NULL,
        CONSTRAINT [PK_rubric_metric_value] PRIMARY KEY CLUSTERED ([rubric_version_id], [metric_key])
    );
END;
GO

IF OBJECT_ID(N'dbo.[rubric_publication]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[rubric_publication] (
        [id] UNIQUEIDENTIFIER NOT NULL,
        [source_version_id] UNIQUEIDENTIFIER NOT NULL,
        [actor_user_id] UNIQUEIDENTIFIER NOT NULL,
        [draft_id] UNIQUEIDENTIFIER NOT NULL,
        [draft_revision] INT NOT NULL,
        [published_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_rubric_publication] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[rubric_version]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[rubric_version] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [version_label] NVARCHAR(20) NOT NULL,
        [status] NVARCHAR(20) NOT NULL DEFAULT ('published'),
        [notes] NVARCHAR(500) NULL,
        [published_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_rubric_version] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[scenario]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[scenario] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [topic_id] UNIQUEIDENTIFIER NOT NULL,
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [title] NVARCHAR(150) NOT NULL,
        [category] NVARCHAR(20) NOT NULL DEFAULT ('operational'),
        [difficulty] NVARCHAR(20) NOT NULL DEFAULT ('intermediate'),
        [estimated_minutes] INT NOT NULL DEFAULT ((5)),
        [question_count] INT NOT NULL DEFAULT ((3)),
        [status] NVARCHAR(20) NOT NULL DEFAULT ('active'),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [is_deleted] BIT NOT NULL DEFAULT ((0)),
        CONSTRAINT [PK_scenario] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[scenario_question]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[scenario_question] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [scenario_id] UNIQUEIDENTIFIER NOT NULL,
        [question_id] UNIQUEIDENTIFIER NOT NULL,
        [sequence_no] INT NOT NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [status] NVARCHAR(20) NOT NULL CONSTRAINT [DF_scenario_question_status] DEFAULT ('active'),
        CONSTRAINT [PK_scenario_question] PRIMARY KEY CLUSTERED ([id]),
        CONSTRAINT [UQ_scenario_question] UNIQUE ([scenario_id], [question_id]),
        CONSTRAINT [UQ_scenario_sequence] UNIQUE ([scenario_id], [sequence_no])
    );
END;
GO

IF OBJECT_ID(N'dbo.[schedule]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[schedule] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [user_id] UNIQUEIDENTIFIER NOT NULL,
        [scheduled_date] DATE NOT NULL,
        [scenario_id] UNIQUEIDENTIFIER NULL,
        [status] NVARCHAR(20) NOT NULL DEFAULT ('scheduled'),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [session_id] UNIQUEIDENTIFIER NULL,
        CONSTRAINT [PK_schedule] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[session]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[session] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [user_id] UNIQUEIDENTIFIER NOT NULL,
        [scenario_id] UNIQUEIDENTIFIER NOT NULL,
        [language] CHAR(2) NOT NULL DEFAULT ('es'),
        [status] NVARCHAR(20) NOT NULL DEFAULT ('created'),
        [rubric_version_id] UNIQUEIDENTIFIER NOT NULL,
        [started_at] DATETIME2 NULL,
        [finished_at] DATETIME2 NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [is_deleted] BIT NOT NULL DEFAULT ((0)),
        [external_session_id] NVARCHAR(150) NULL,
        [idempotency_key] NVARCHAR(150) NULL,
        [recording_blob_path] NVARCHAR(500) NULL,
        [recording_uploaded_at] DATETIME2(3) NULL,
        [media_purged_at] DATETIME2 NULL,
        [media_purge_reason] NVARCHAR(30) NULL,
        [body_calibration_contract_version] NVARCHAR(32) NULL,
        CONSTRAINT [PK_session] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[session_body_baseline]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[session_body_baseline] (
        [id] UNIQUEIDENTIFIER NOT NULL,
        [session_id] UNIQUEIDENTIFIER NOT NULL,
        [client_id] UNIQUEIDENTIFIER NOT NULL,
        [status] NVARCHAR(20) NOT NULL,
        [quality_status] NVARCHAR(20) NULL,
        [duration_sec] FLOAT NULL,
        [frames_analyzed] INT NULL,
        [visible_zones_json] NVARCHAR(500) NULL,
        [excluded_zones_json] NVARCHAR(500) NULL,
        [baseline_metrics_json] NVARCHAR(MAX) NULL,
        [error_message] NVARCHAR(500) NULL,
        [created_at] DATETIME2 NOT NULL CONSTRAINT [DF_session_body_baseline_created] DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL CONSTRAINT [DF_session_body_baseline_updated] DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_session_body_baseline] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[session_question]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[session_question] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [session_id] UNIQUEIDENTIFIER NOT NULL,
        [question_id] UNIQUEIDENTIFIER NOT NULL,
        [sequence_no] INT NOT NULL,
        [asked_at] DATETIME2 NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [question_text] NVARCHAR(500) NULL,
        [response_text] NVARCHAR(MAX) NULL,
        CONSTRAINT [PK_session_question] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[session_turn]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[session_turn] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [session_id] UNIQUEIDENTIFIER NOT NULL,
        [session_question_id] UNIQUEIDENTIFIER NULL,
        [parent_turn_id] UNIQUEIDENTIFIER NULL,
        [base_sequence_no] INT NOT NULL,
        [turn_index] INT NOT NULL,
        [followup_depth] INT NOT NULL DEFAULT ((0)),
        [turn_kind] NVARCHAR(20) NOT NULL,
        [question_text] NVARCHAR(MAX) NOT NULL,
        [followup_generated] BIT NOT NULL DEFAULT ((0)),
        [followup_question_text] NVARCHAR(MAX) NULL,
        [followup_trigger_reason] NVARCHAR(500) NULL,
        [start_offset_ms] INT NULL,
        [end_offset_ms] INT NULL,
        [audio_mime_type] NVARCHAR(100) NULL,
        [audio_bytes] INT NULL,
        [audio_duration_sec] FLOAT NULL,
        [speech_time_sec] FLOAT NULL,
        [silence_time_sec] FLOAT NULL,
        [phonation_ratio] FLOAT NULL,
        [acoustic_pauses_json] NVARCHAR(MAX) NULL,
        [transcript] NVARCHAR(MAX) NULL,
        [words_json] NVARCHAR(MAX) NULL,
        [asr_status] NVARCHAR(20) NOT NULL DEFAULT ('pending'),
        [asr_error] NVARCHAR(500) NULL,
        [gemini_latency_ms] INT NULL,
        [ffmpeg_latency_ms] INT NULL,
        [parakeet_latency_ms] INT NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_session_turn] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[topic]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[topic] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [client_id] UNIQUEIDENTIFIER NULL,
        [name] NVARCHAR(150) NOT NULL,
        [context] NVARCHAR(MAX) NOT NULL,
        [optics] NVARCHAR(20) NOT NULL DEFAULT ('empathetic'),
        [audience] NVARCHAR(50) NOT NULL DEFAULT ('leadership'),
        [status] NVARCHAR(20) NOT NULL DEFAULT ('active'),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [is_deleted] BIT NOT NULL DEFAULT ((0)),
        CONSTRAINT [PK_topic] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[topic_key_message]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[topic_key_message] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [topic_id] UNIQUEIDENTIFIER NOT NULL,
        [text] NVARCHAR(500) NOT NULL,
        [sort_order] INT NOT NULL DEFAULT ((1)),
        [status] NVARCHAR(20) NOT NULL CONSTRAINT [DF_topic_key_message_status] DEFAULT ('active'),
        CONSTRAINT [PK_topic_key_message] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[topic_red_line]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[topic_red_line] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [topic_id] UNIQUEIDENTIFIER NOT NULL,
        [text] NVARCHAR(500) NOT NULL,
        [sort_order] INT NOT NULL DEFAULT ((1)),
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [status] NVARCHAR(20) NOT NULL CONSTRAINT [DF_topic_red_line_status] DEFAULT ('active'),
        CONSTRAINT [PK_topic_red_line] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

IF OBJECT_ID(N'dbo.[user_area_progress]', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.[user_area_progress] (
        [id] UNIQUEIDENTIFIER NOT NULL DEFAULT (newid()),
        [user_id] UNIQUEIDENTIFIER NOT NULL,
        [rubric_area_id] UNIQUEIDENTIFIER NOT NULL,
        [current_value] INT NULL,
        [delta] INT NULL,
        [sessions_count] INT NOT NULL DEFAULT ((0)),
        [last_session_at] DATETIME2 NULL,
        [created_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        [updated_at] DATETIME2 NOT NULL DEFAULT (sysutcdatetime()),
        CONSTRAINT [PK_user_area_progress] PRIMARY KEY CLUSTERED ([id])
    );
END;
GO

-- -----------------------------------------------------------------------------
-- 2. RESTRICCIONES CHECK
-- -----------------------------------------------------------------------------
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[analysis_job]') AND name = N'CK_analysis_job_attempt_no')
    ALTER TABLE dbo.[analysis_job] WITH CHECK ADD CONSTRAINT [CK_analysis_job_attempt_no] CHECK ([attempt_no]>=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[app_user]') AND name = N'CK_app_user_account_status')
    ALTER TABLE dbo.[app_user] WITH CHECK ADD CONSTRAINT [CK_app_user_account_status] CHECK (([account_status]='suspended' OR [account_status]='active') AND ([role]<>'master_config' OR [account_status]='active'));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[client]') AND name = N'CK_client_name')
    ALTER TABLE dbo.[client] WITH CHECK ADD CONSTRAINT [CK_client_name] CHECK (len(ltrim(rtrim([name])))>=(1) AND len(ltrim(rtrim([name])))<=(150));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[client]') AND name = N'CK_client_status')
    ALTER TABLE dbo.[client] WITH CHECK ADD CONSTRAINT [CK_client_status] CHECK ([status]='suspended' OR [status]='active');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[consent]') AND name = N'CK_consent_both_accepted')
    ALTER TABLE dbo.[consent] WITH CHECK ADD CONSTRAINT [CK_consent_both_accepted] CHECK ([accept_recording]=(1) AND [acknowledge_deletion]=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[consent]') AND name = N'CK_consent_policy_version')
    ALTER TABLE dbo.[consent] WITH CHECK ADD CONSTRAINT [CK_consent_policy_version] CHECK (len(ltrim(rtrim([policy_version])))>=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[consent]') AND name = N'CK_consent_retention_keep')
    ALTER TABLE dbo.[consent] WITH CHECK ADD CONSTRAINT [CK_consent_retention_keep] CHECK ([retention_keep] IS NULL OR ([retention_keep]=N'metrics_only' OR [retention_keep]=N'full_recording'));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'CK_deletion_request_processed')
    ALTER TABLE dbo.[deletion_request] WITH CHECK ADD CONSTRAINT [CK_deletion_request_processed] CHECK ([status]=N'pending' AND [processed_at] IS NULL AND [processed_by] IS NULL OR ([status]=N'rejected' OR [status]=N'completed') AND [processed_at] IS NOT NULL AND [processed_by] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'CK_deletion_request_scope')
    ALTER TABLE dbo.[deletion_request] WITH CHECK ADD CONSTRAINT [CK_deletion_request_scope] CHECK ([scope]=N'full_account' OR [scope]=N'all_recordings' OR [scope]=N'single_session');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'CK_deletion_request_scope_session')
    ALTER TABLE dbo.[deletion_request] WITH CHECK ADD CONSTRAINT [CK_deletion_request_scope_session] CHECK ([scope]=N'single_session' AND [session_id] IS NOT NULL OR ([scope]=N'full_account' OR [scope]=N'all_recordings') AND [session_id] IS NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'CK_deletion_request_status')
    ALTER TABLE dbo.[deletion_request] WITH CHECK ADD CONSTRAINT [CK_deletion_request_status] CHECK ([status]=N'rejected' OR [status]=N'completed' OR [status]=N'pending');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_complete_evidence')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_complete_evidence] CHECK ([source_status]<>'complete' OR [recording_evidence_path] IS NOT NULL AND [recording_sha256] IS NOT NULL AND [recording_etag] IS NOT NULL AND [recording_content_type] IS NOT NULL AND len(ltrim(rtrim([recording_evidence_path])))>(0) AND len(ltrim(rtrim([recording_etag])))>(0) AND len(ltrim(rtrim([recording_content_type])))>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_lease_shape')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_lease_shape] CHECK ([lock_owner_id] IS NULL AND [lock_token_hash] IS NULL AND [lock_acquired_at] IS NULL AND [lock_expires_at] IS NULL OR [lock_owner_id] IS NOT NULL AND [lock_token_hash] IS NOT NULL AND [lock_acquired_at] IS NOT NULL AND [lock_expires_at]>[lock_acquired_at]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_queue_reason')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_queue_reason] CHECK ([queue_reason]='routine' OR [queue_reason]='disparity' OR [queue_reason]='borderline' OR [queue_reason]='critical');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_reason_json')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_reason_json] CHECK (isjson([reason_detail_json])=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_recording_duration')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_recording_duration] CHECK ([recording_duration_seconds] IS NULL OR [recording_duration_seconds]>=(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_resolution_shape')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_resolution_shape] CHECK ([status]='pending' AND [resolved_by] IS NULL AND [resolved_at] IS NULL OR [status]='reviewed' AND [resolved_by] IS NOT NULL AND [resolved_at] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_revisions')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_revisions] CHECK ([lease_generation]>=(0) AND [content_revision]>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_snapshot_json')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_snapshot_json] CHECK (isjson([ai_snapshot_json])=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_snapshot_version')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_snapshot_version] CHECK ([snapshot_schema_version]>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_source_status')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_source_status] CHECK ([source_status]='ambiguous' OR [source_status]='partial' OR [source_status]='complete');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'CK_labeling_case_status')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [CK_labeling_case_status] CHECK ([status]='reviewed' OR [status]='pending');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_metric_correction]') AND name = N'CK_labeling_metric_correction_comment')
    ALTER TABLE dbo.[labeling_metric_correction] WITH CHECK ADD CONSTRAINT [CK_labeling_metric_correction_comment] CHECK ([corrected_value]=[ai_value] OR [comment] IS NOT NULL AND len(ltrim(rtrim([comment])))>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_metric_correction]') AND name = N'CK_labeling_metric_correction_mapping')
    ALTER TABLE dbo.[labeling_metric_correction] WITH CHECK ADD CONSTRAINT [CK_labeling_metric_correction_mapping] CHECK ([mapping_version]>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_metric_correction]') AND name = N'CK_labeling_metric_correction_unit')
    ALTER TABLE dbo.[labeling_metric_correction] WITH CHECK ADD CONSTRAINT [CK_labeling_metric_correction_unit] CHECK (len(ltrim(rtrim([unit])))>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'CK_labeling_review_comment')
    ALTER TABLE dbo.[labeling_review] WITH CHECK ADD CONSTRAINT [CK_labeling_review_comment] CHECK (len(ltrim(rtrim([overall_comment])))>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'CK_labeling_review_number')
    ALTER TABLE dbo.[labeling_review] WITH CHECK ADD CONSTRAINT [CK_labeling_review_number] CHECK ([review_no]>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'CK_labeling_review_supersedes')
    ALTER TABLE dbo.[labeling_review] WITH CHECK ADD CONSTRAINT [CK_labeling_review_supersedes] CHECK ([supersedes_review_id] IS NULL OR [supersedes_review_id]<>[id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_rubric_correction]') AND name = N'CK_labeling_rubric_correction_ai')
    ALTER TABLE dbo.[labeling_rubric_correction] WITH CHECK ADD CONSTRAINT [CK_labeling_rubric_correction_ai] CHECK ([ai_value]>=(0) AND [ai_value]<=(100));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_rubric_correction]') AND name = N'CK_labeling_rubric_correction_comment')
    ALTER TABLE dbo.[labeling_rubric_correction] WITH CHECK ADD CONSTRAINT [CK_labeling_rubric_correction_comment] CHECK ([corrected_value]=[ai_value] OR [comment] IS NOT NULL AND len(ltrim(rtrim([comment])))>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_rubric_correction]') AND name = N'CK_labeling_rubric_correction_value')
    ALTER TABLE dbo.[labeling_rubric_correction] WITH CHECK ADD CONSTRAINT [CK_labeling_rubric_correction_value] CHECK ([corrected_value]>=(0) AND [corrected_value]<=(100));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[master_access]') AND name = N'CK_master_access_completion')
    ALTER TABLE dbo.[master_access] WITH CHECK ADD CONSTRAINT [CK_master_access_completion] CHECK ([used_at] IS NULL AND [completed_user_id] IS NULL OR [used_at] IS NOT NULL AND [completed_user_id] IS NOT NULL AND [token_hash] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[master_access]') AND name = N'CK_master_access_name')
    ALTER TABLE dbo.[master_access] WITH CHECK ADD CONSTRAINT [CK_master_access_name] CHECK (len(ltrim(rtrim([display_name])))>=(1) AND len(ltrim(rtrim([display_name])))<=(150));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[master_access]') AND name = N'CK_master_access_token')
    ALTER TABLE dbo.[master_access] WITH CHECK ADD CONSTRAINT [CK_master_access_token] CHECK ([token_hash] IS NULL AND [expires_at] IS NULL AND [generation]=(0) OR [token_hash] IS NOT NULL AND [expires_at] IS NOT NULL AND [generation]>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson]') AND name = N'CK_microlesson_duration')
    ALTER TABLE dbo.[microlesson] WITH CHECK ADD CONSTRAINT [CK_microlesson_duration] CHECK ([duration_minutes] IS NULL OR [duration_minutes]>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson]') AND name = N'CK_microlesson_status')
    ALTER TABLE dbo.[microlesson] WITH CHECK ADD CONSTRAINT [CK_microlesson_status] CHECK ([status]='archived' OR [status]='active');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson]') AND name = N'CK_microlesson_video_size')
    ALTER TABLE dbo.[microlesson] WITH CHECK ADD CONSTRAINT [CK_microlesson_video_size] CHECK ([video_size_bytes] IS NULL OR [video_size_bytes]>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson_assignment]') AND name = N'CK_microlesson_assignment_sort_order')
    ALTER TABLE dbo.[microlesson_assignment] WITH CHECK ADD CONSTRAINT [CK_microlesson_assignment_sort_order] CHECK ([sort_order]>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson_assignment]') AND name = N'CK_microlesson_assignment_status')
    ALTER TABLE dbo.[microlesson_assignment] WITH CHECK ADD CONSTRAINT [CK_microlesson_assignment_status] CHECK ([status]='revoked' OR [status]='completed' OR [status]='in_progress' OR [status]='assigned');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[pending_access]') AND name = N'CK_pending_access_completion')
    ALTER TABLE dbo.[pending_access] WITH CHECK ADD CONSTRAINT [CK_pending_access_completion] CHECK ([used_at] IS NULL AND [completed_user_id] IS NULL OR [used_at] IS NOT NULL AND [completed_user_id] IS NOT NULL AND [token_hash] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[pending_access]') AND name = N'CK_pending_access_role_email')
    ALTER TABLE dbo.[pending_access] WITH CHECK ADD CONSTRAINT [CK_pending_access_role_email] CHECK ([role]='client_admin' AND [expected_email] IS NULL OR [role]='spokesperson' AND ([expected_email] IS NULL AND [account_choice]=(1) OR [expected_email] IS NOT NULL AND len([expected_email])>(3)));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[pending_access]') AND name = N'CK_pending_access_token')
    ALTER TABLE dbo.[pending_access] WITH CHECK ADD CONSTRAINT [CK_pending_access_token] CHECK ([token_hash] IS NULL AND [expires_at] IS NULL AND [generation]=(0) OR [token_hash] IS NOT NULL AND [expires_at] IS NOT NULL AND [generation]>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[retention_policy]') AND name = N'CK_retention_policy_keep')
    ALTER TABLE dbo.[retention_policy] WITH CHECK ADD CONSTRAINT [CK_retention_policy_keep] CHECK ([keep]=N'metrics_only' OR [keep]=N'full_recording');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[retention_policy]') AND name = N'CK_retention_policy_term_days')
    ALTER TABLE dbo.[retention_policy] WITH CHECK ADD CONSTRAINT [CK_retention_policy_term_days] CHECK ([keep]=N'full_recording' AND ([term_days]>=(1) AND [term_days]<=(365)) OR [keep]=N'metrics_only' AND [term_days] IS NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[retention_policy]') AND name = N'CK_retention_policy_version_label')
    ALTER TABLE dbo.[retention_policy] WITH CHECK ADD CONSTRAINT [CK_retention_policy_version_label] CHECK (len(ltrim(rtrim([version_label])))>=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_edit_draft]') AND name = N'CK__rubric_ed__areas__7A8729A3')
    ALTER TABLE dbo.[rubric_edit_draft] WITH CHECK ADD CONSTRAINT [CK__rubric_ed__areas__7A8729A3] CHECK (isjson([areas_json])=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_edit_draft]') AND name = N'CK__rubric_ed__draft__77AABCF8')
    ALTER TABLE dbo.[rubric_edit_draft] WITH CHECK ADD CONSTRAINT [CK__rubric_ed__draft__77AABCF8] CHECK ([draft_slot]=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_edit_draft]') AND name = N'CK__rubric_ed__revis__7993056A')
    ALTER TABLE dbo.[rubric_edit_draft] WITH CHECK ADD CONSTRAINT [CK__rubric_ed__revis__7993056A] CHECK ([revision]>=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_metric_definition]') AND name = N'CK_rubric_metric_definition_bounds')
    ALTER TABLE dbo.[rubric_metric_definition] WITH CHECK ADD CONSTRAINT [CK_rubric_metric_definition_bounds] CHECK ([min_value]<[max_value] AND [step_value]>(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_metric_draft]') AND name = N'CK_rubric_metric_draft_slot')
    ALTER TABLE dbo.[rubric_metric_draft] WITH CHECK ADD CONSTRAINT [CK_rubric_metric_draft_slot] CHECK ([draft_slot]=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_metric_draft_value]') AND name = N'CK_rubric_metric_draft_value_json')
    ALTER TABLE dbo.[rubric_metric_draft_value] WITH CHECK ADD CONSTRAINT [CK_rubric_metric_draft_value_json] CHECK (isjson([thresholds_json])=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_metric_value]') AND name = N'CK_rubric_metric_value_json')
    ALTER TABLE dbo.[rubric_metric_value] WITH CHECK ADD CONSTRAINT [CK_rubric_metric_value_json] CHECK (isjson([thresholds_json])=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[session]') AND name = N'CK_session_media_purge_reason')
    ALTER TABLE dbo.[session] WITH CHECK ADD CONSTRAINT [CK_session_media_purge_reason] CHECK ([media_purge_reason] IS NULL OR ([media_purge_reason]=N'missing_blob' OR [media_purge_reason]=N'deletion_request' OR [media_purge_reason]=N'expired' OR [media_purge_reason]=N'metrics_only'));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[session]') AND name = N'CK_session_status')
    ALTER TABLE dbo.[session] WITH CHECK ADD CONSTRAINT [CK_session_status] CHECK ([status]=N'completed' OR [status]=N'failed' OR [status]=N'cancelled' OR [status]=N'analyzing' OR [status]=N'consented' OR [status]=N'created');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[session_body_baseline]') AND name = N'CK_session_body_baseline_quality')
    ALTER TABLE dbo.[session_body_baseline] WITH CHECK ADD CONSTRAINT [CK_session_body_baseline_quality] CHECK ([quality_status] IS NULL OR ([quality_status]=N'poor' OR [quality_status]=N'partial' OR [quality_status]=N'good'));
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[session_body_baseline]') AND name = N'CK_session_body_baseline_status')
    ALTER TABLE dbo.[session_body_baseline] WITH CHECK ADD CONSTRAINT [CK_session_body_baseline_status] CHECK ([status]=N'failed' OR [status]=N'skipped' OR [status]=N'ready' OR [status]=N'pending');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[session_turn]') AND name = N'CK_session_turn_asr_status')
    ALTER TABLE dbo.[session_turn] WITH CHECK ADD CONSTRAINT [CK_session_turn_asr_status] CHECK ([asr_status]='fallback_worker' OR [asr_status]='failed' OR [asr_status]='completed' OR [asr_status]='processing' OR [asr_status]='pending');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(N'dbo.[session_turn]') AND name = N'CK_session_turn_kind')
    ALTER TABLE dbo.[session_turn] WITH CHECK ADD CONSTRAINT [CK_session_turn_kind] CHECK ([turn_kind]='follow_up' OR [turn_kind]='base');
GO

-- -----------------------------------------------------------------------------
-- 3. CLAVES FORANEAS (FOREIGN KEYS)
-- -----------------------------------------------------------------------------
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[analysis_job]') AND name = N'FK_analysis_job_rubric')
    ALTER TABLE dbo.[analysis_job] WITH CHECK ADD CONSTRAINT [FK_analysis_job_rubric] FOREIGN KEY ([rubric_version_id]) REFERENCES dbo.[rubric_version] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[analysis_job]') AND name = N'FK_analysis_job_session')
    ALTER TABLE dbo.[analysis_job] WITH CHECK ADD CONSTRAINT [FK_analysis_job_session] FOREIGN KEY ([session_id]) REFERENCES dbo.[session] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[analysis_pipeline_result]') AND name = N'FK_analysis_pipeline_job')
    ALTER TABLE dbo.[analysis_pipeline_result] WITH CHECK ADD CONSTRAINT [FK_analysis_pipeline_job] FOREIGN KEY ([analysis_job_id]) REFERENCES dbo.[analysis_job] ([id]) ON DELETE CASCADE;
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[app_user]') AND name = N'FK__app_user__client__787EE5A0')
    ALTER TABLE dbo.[app_user] WITH CHECK ADD CONSTRAINT [FK__app_user__client__787EE5A0] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[area_score]') AND name = N'FK__area_scor__repor__4A8310C6')
    ALTER TABLE dbo.[area_score] WITH CHECK ADD CONSTRAINT [FK__area_scor__repor__4A8310C6] FOREIGN KEY ([report_id]) REFERENCES dbo.[report] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[area_score]') AND name = N'FK__area_scor__rubri__4B7734FF')
    ALTER TABLE dbo.[area_score] WITH CHECK ADD CONSTRAINT [FK__area_scor__rubri__4B7734FF] FOREIGN KEY ([rubric_area_id]) REFERENCES dbo.[rubric_area] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[audit_event]') AND name = N'FK_audit_event_client')
    ALTER TABLE dbo.[audit_event] WITH CHECK ADD CONSTRAINT [FK_audit_event_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[audit_event]') AND name = N'FK_audit_event_user')
    ALTER TABLE dbo.[audit_event] WITH CHECK ADD CONSTRAINT [FK_audit_event_user] FOREIGN KEY ([actor_user_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[consent]') AND name = N'FK__consent__session__31B762FC')
    ALTER TABLE dbo.[consent] WITH CHECK ADD CONSTRAINT [FK__consent__session__31B762FC] FOREIGN KEY ([session_id]) REFERENCES dbo.[session] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[consent]') AND name = N'FK__consent__user_id__32AB8735')
    ALTER TABLE dbo.[consent] WITH CHECK ADD CONSTRAINT [FK__consent__user_id__32AB8735] FOREIGN KEY ([user_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[consent]') AND name = N'FK_consent_client')
    ALTER TABLE dbo.[consent] WITH CHECK ADD CONSTRAINT [FK_consent_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'FK_deletion_request_client')
    ALTER TABLE dbo.[deletion_request] WITH CHECK ADD CONSTRAINT [FK_deletion_request_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'FK_deletion_request_processor')
    ALTER TABLE dbo.[deletion_request] WITH CHECK ADD CONSTRAINT [FK_deletion_request_processor] FOREIGN KEY ([processed_by]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'FK_deletion_request_session')
    ALTER TABLE dbo.[deletion_request] WITH CHECK ADD CONSTRAINT [FK_deletion_request_session] FOREIGN KEY ([session_id]) REFERENCES dbo.[session] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'FK_deletion_request_subject')
    ALTER TABLE dbo.[deletion_request] WITH CHECK ADD CONSTRAINT [FK_deletion_request_subject] FOREIGN KEY ([subject_user_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[entra_identity]') AND name = N'FK_entra_identity_user')
    ALTER TABLE dbo.[entra_identity] WITH CHECK ADD CONSTRAINT [FK_entra_identity_user] FOREIGN KEY ([user_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'FK_labeling_case_client')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [FK_labeling_case_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'FK_labeling_case_job_identity')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [FK_labeling_case_job_identity] FOREIGN KEY ([analysis_job_id], [session_id], [rubric_version_id]) REFERENCES dbo.[analysis_job] ([id], [session_id], [rubric_version_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'FK_labeling_case_lock_owner')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [FK_labeling_case_lock_owner] FOREIGN KEY ([lock_owner_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'FK_labeling_case_report_identity')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [FK_labeling_case_report_identity] FOREIGN KEY ([report_id], [session_id], [analysis_job_id], [rubric_version_id]) REFERENCES dbo.[report] ([id], [session_id], [analysis_job_id], [rubric_version_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'FK_labeling_case_resolved_by')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [FK_labeling_case_resolved_by] FOREIGN KEY ([resolved_by]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'FK_labeling_case_rubric_version')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [FK_labeling_case_rubric_version] FOREIGN KEY ([rubric_version_id]) REFERENCES dbo.[rubric_version] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'FK_labeling_case_session_client')
    ALTER TABLE dbo.[labeling_case] WITH CHECK ADD CONSTRAINT [FK_labeling_case_session_client] FOREIGN KEY ([session_id], [client_id]) REFERENCES dbo.[session] ([id], [client_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_metric_correction]') AND name = N'FK_labeling_metric_correction_definition')
    ALTER TABLE dbo.[labeling_metric_correction] WITH CHECK ADD CONSTRAINT [FK_labeling_metric_correction_definition] FOREIGN KEY ([metric_key]) REFERENCES dbo.[rubric_metric_definition] ([metric_key]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_metric_correction]') AND name = N'FK_labeling_metric_correction_review')
    ALTER TABLE dbo.[labeling_metric_correction] WITH CHECK ADD CONSTRAINT [FK_labeling_metric_correction_review] FOREIGN KEY ([review_id]) REFERENCES dbo.[labeling_review] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'FK_labeling_review_case')
    ALTER TABLE dbo.[labeling_review] WITH CHECK ADD CONSTRAINT [FK_labeling_review_case] FOREIGN KEY ([labeling_case_id]) REFERENCES dbo.[labeling_case] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'FK_labeling_review_reviewer')
    ALTER TABLE dbo.[labeling_review] WITH CHECK ADD CONSTRAINT [FK_labeling_review_reviewer] FOREIGN KEY ([reviewer_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'FK_labeling_review_supersedes')
    ALTER TABLE dbo.[labeling_review] WITH CHECK ADD CONSTRAINT [FK_labeling_review_supersedes] FOREIGN KEY ([supersedes_review_id], [labeling_case_id]) REFERENCES dbo.[labeling_review] ([id], [labeling_case_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_rubric_correction]') AND name = N'FK_labeling_rubric_correction_area')
    ALTER TABLE dbo.[labeling_rubric_correction] WITH CHECK ADD CONSTRAINT [FK_labeling_rubric_correction_area] FOREIGN KEY ([rubric_area_id]) REFERENCES dbo.[rubric_area] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[labeling_rubric_correction]') AND name = N'FK_labeling_rubric_correction_review')
    ALTER TABLE dbo.[labeling_rubric_correction] WITH CHECK ADD CONSTRAINT [FK_labeling_rubric_correction_review] FOREIGN KEY ([review_id]) REFERENCES dbo.[labeling_review] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[legacy_access_profile]') AND name = N'FK_legacy_access_profile_user')
    ALTER TABLE dbo.[legacy_access_profile] WITH CHECK ADD CONSTRAINT [FK_legacy_access_profile_user] FOREIGN KEY ([user_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[master_access]') AND name = N'FK_master_access_completed')
    ALTER TABLE dbo.[master_access] WITH CHECK ADD CONSTRAINT [FK_master_access_completed] FOREIGN KEY ([completed_user_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[master_access]') AND name = N'FK_master_access_creator')
    ALTER TABLE dbo.[master_access] WITH CHECK ADD CONSTRAINT [FK_master_access_creator] FOREIGN KEY ([created_by]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson]') AND name = N'FK_microlesson_client')
    ALTER TABLE dbo.[microlesson] WITH CHECK ADD CONSTRAINT [FK_microlesson_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson]') AND name = N'FK_microlesson_scenario')
    ALTER TABLE dbo.[microlesson] WITH CHECK ADD CONSTRAINT [FK_microlesson_scenario] FOREIGN KEY ([scenario_id]) REFERENCES dbo.[scenario] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson]') AND name = N'FK_microlesson_scenario_client')
    ALTER TABLE dbo.[microlesson] WITH CHECK ADD CONSTRAINT [FK_microlesson_scenario_client] FOREIGN KEY ([scenario_id], [client_id]) REFERENCES dbo.[scenario] ([id], [client_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson_assignment]') AND name = N'FK_microlesson_assignment_assigned_by')
    ALTER TABLE dbo.[microlesson_assignment] WITH CHECK ADD CONSTRAINT [FK_microlesson_assignment_assigned_by] FOREIGN KEY ([assigned_by]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson_assignment]') AND name = N'FK_microlesson_assignment_client')
    ALTER TABLE dbo.[microlesson_assignment] WITH CHECK ADD CONSTRAINT [FK_microlesson_assignment_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson_assignment]') AND name = N'FK_microlesson_assignment_lesson_client')
    ALTER TABLE dbo.[microlesson_assignment] WITH CHECK ADD CONSTRAINT [FK_microlesson_assignment_lesson_client] FOREIGN KEY ([microlesson_id], [client_id]) REFERENCES dbo.[microlesson] ([id], [client_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[microlesson_assignment]') AND name = N'FK_microlesson_assignment_user_client')
    ALTER TABLE dbo.[microlesson_assignment] WITH CHECK ADD CONSTRAINT [FK_microlesson_assignment_user_client] FOREIGN KEY ([user_id], [client_id]) REFERENCES dbo.[app_user] ([id], [client_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[pending_access]') AND name = N'FK_pending_access_client')
    ALTER TABLE dbo.[pending_access] WITH CHECK ADD CONSTRAINT [FK_pending_access_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[pending_access]') AND name = N'FK_pending_access_completed')
    ALTER TABLE dbo.[pending_access] WITH CHECK ADD CONSTRAINT [FK_pending_access_completed] FOREIGN KEY ([completed_user_id], [client_id]) REFERENCES dbo.[app_user] ([id], [client_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[pending_access]') AND name = N'FK_pending_access_creator')
    ALTER TABLE dbo.[pending_access] WITH CHECK ADD CONSTRAINT [FK_pending_access_creator] FOREIGN KEY ([created_by]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[question]') AND name = N'FK_question_client')
    ALTER TABLE dbo.[question] WITH CHECK ADD CONSTRAINT [FK_question_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[question]') AND name = N'FK_question_topic')
    ALTER TABLE dbo.[question] WITH CHECK ADD CONSTRAINT [FK_question_topic] FOREIGN KEY ([topic_id]) REFERENCES dbo.[topic] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[recommendation]') AND name = N'FK_recommendation_client')
    ALTER TABLE dbo.[recommendation] WITH CHECK ADD CONSTRAINT [FK_recommendation_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[recommendation]') AND name = N'FK_recommendation_lesson')
    ALTER TABLE dbo.[recommendation] WITH CHECK ADD CONSTRAINT [FK_recommendation_lesson] FOREIGN KEY ([microlesson_id]) REFERENCES dbo.[microlesson] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[recommendation]') AND name = N'FK_recommendation_user')
    ALTER TABLE dbo.[recommendation] WITH CHECK ADD CONSTRAINT [FK_recommendation_user] FOREIGN KEY ([user_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[recording]') AND name = N'FK__recording__sessi__3B40CD36')
    ALTER TABLE dbo.[recording] WITH CHECK ADD CONSTRAINT [FK__recording__sessi__3B40CD36] FOREIGN KEY ([session_id]) REFERENCES dbo.[session] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[report]') AND name = N'FK__report__rubric_v__43D61337')
    ALTER TABLE dbo.[report] WITH CHECK ADD CONSTRAINT [FK__report__rubric_v__43D61337] FOREIGN KEY ([rubric_version_id]) REFERENCES dbo.[rubric_version] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[report]') AND name = N'FK__report__session___42E1EEFE')
    ALTER TABLE dbo.[report] WITH CHECK ADD CONSTRAINT [FK__report__session___42E1EEFE] FOREIGN KEY ([session_id]) REFERENCES dbo.[session] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[retention_policy]') AND name = N'FK_retention_policy_client')
    ALTER TABLE dbo.[retention_policy] WITH CHECK ADD CONSTRAINT [FK_retention_policy_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[retention_policy]') AND name = N'FK_retention_policy_user')
    ALTER TABLE dbo.[retention_policy] WITH CHECK ADD CONSTRAINT [FK_retention_policy_user] FOREIGN KEY ([created_by]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_area]') AND name = N'FK__rubric_ar__rubri__06CD04F7')
    ALTER TABLE dbo.[rubric_area] WITH CHECK ADD CONSTRAINT [FK__rubric_ar__rubri__06CD04F7] FOREIGN KEY ([rubric_version_id]) REFERENCES dbo.[rubric_version] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_descriptor]') AND name = N'FK_rubric_descriptor_area')
    ALTER TABLE dbo.[rubric_descriptor] WITH CHECK ADD CONSTRAINT [FK_rubric_descriptor_area] FOREIGN KEY ([rubric_area_id]) REFERENCES dbo.[rubric_area] ([id]) ON DELETE CASCADE;
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_edit_draft]') AND name = N'FK__rubric_ed__sourc__789EE131')
    ALTER TABLE dbo.[rubric_edit_draft] WITH CHECK ADD CONSTRAINT [FK__rubric_ed__sourc__789EE131] FOREIGN KEY ([source_version_id]) REFERENCES dbo.[rubric_version] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_edit_draft]') AND name = N'FK__rubric_ed__updat__7B7B4DDC')
    ALTER TABLE dbo.[rubric_edit_draft] WITH CHECK ADD CONSTRAINT [FK__rubric_ed__updat__7B7B4DDC] FOREIGN KEY ([updated_by]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_metric_draft]') AND name = N'FK_rubric_metric_draft_source')
    ALTER TABLE dbo.[rubric_metric_draft] WITH CHECK ADD CONSTRAINT [FK_rubric_metric_draft_source] FOREIGN KEY ([source_version_id]) REFERENCES dbo.[rubric_version] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_metric_draft_value]') AND name = N'FK_rubric_metric_draft_value_definition')
    ALTER TABLE dbo.[rubric_metric_draft_value] WITH CHECK ADD CONSTRAINT [FK_rubric_metric_draft_value_definition] FOREIGN KEY ([metric_key]) REFERENCES dbo.[rubric_metric_definition] ([metric_key]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_metric_draft_value]') AND name = N'FK_rubric_metric_draft_value_draft')
    ALTER TABLE dbo.[rubric_metric_draft_value] WITH CHECK ADD CONSTRAINT [FK_rubric_metric_draft_value_draft] FOREIGN KEY ([draft_id]) REFERENCES dbo.[rubric_metric_draft] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_metric_value]') AND name = N'FK_rubric_metric_value_definition')
    ALTER TABLE dbo.[rubric_metric_value] WITH CHECK ADD CONSTRAINT [FK_rubric_metric_value_definition] FOREIGN KEY ([metric_key]) REFERENCES dbo.[rubric_metric_definition] ([metric_key]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_metric_value]') AND name = N'FK_rubric_metric_value_version')
    ALTER TABLE dbo.[rubric_metric_value] WITH CHECK ADD CONSTRAINT [FK_rubric_metric_value_version] FOREIGN KEY ([rubric_version_id]) REFERENCES dbo.[rubric_version] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_publication]') AND name = N'FK__rubric_pu__actor__02284B6B')
    ALTER TABLE dbo.[rubric_publication] WITH CHECK ADD CONSTRAINT [FK__rubric_pu__actor__02284B6B] FOREIGN KEY ([actor_user_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_publication]') AND name = N'FK__rubric_pu__sourc__01342732')
    ALTER TABLE dbo.[rubric_publication] WITH CHECK ADD CONSTRAINT [FK__rubric_pu__sourc__01342732] FOREIGN KEY ([source_version_id]) REFERENCES dbo.[rubric_version] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[rubric_publication]') AND name = N'FK__rubric_publi__id__004002F9')
    ALTER TABLE dbo.[rubric_publication] WITH CHECK ADD CONSTRAINT [FK__rubric_publi__id__004002F9] FOREIGN KEY ([id]) REFERENCES dbo.[rubric_version] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[scenario]') AND name = N'FK__scenario__client__19DFD96B')
    ALTER TABLE dbo.[scenario] WITH CHECK ADD CONSTRAINT [FK__scenario__client__19DFD96B] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[scenario]') AND name = N'FK__scenario__topic___18EBB532')
    ALTER TABLE dbo.[scenario] WITH CHECK ADD CONSTRAINT [FK__scenario__topic___18EBB532] FOREIGN KEY ([topic_id]) REFERENCES dbo.[topic] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[scenario_question]') AND name = N'FK_scenario_question_question')
    ALTER TABLE dbo.[scenario_question] WITH CHECK ADD CONSTRAINT [FK_scenario_question_question] FOREIGN KEY ([question_id]) REFERENCES dbo.[question] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[scenario_question]') AND name = N'FK_scenario_question_scenario')
    ALTER TABLE dbo.[scenario_question] WITH CHECK ADD CONSTRAINT [FK_scenario_question_scenario] FOREIGN KEY ([scenario_id]) REFERENCES dbo.[scenario] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[schedule]') AND name = N'FK_schedule_client')
    ALTER TABLE dbo.[schedule] WITH CHECK ADD CONSTRAINT [FK_schedule_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[schedule]') AND name = N'FK_schedule_scenario')
    ALTER TABLE dbo.[schedule] WITH CHECK ADD CONSTRAINT [FK_schedule_scenario] FOREIGN KEY ([scenario_id]) REFERENCES dbo.[scenario] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[schedule]') AND name = N'FK_schedule_session')
    ALTER TABLE dbo.[schedule] WITH CHECK ADD CONSTRAINT [FK_schedule_session] FOREIGN KEY ([session_id]) REFERENCES dbo.[session] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[schedule]') AND name = N'FK_schedule_user')
    ALTER TABLE dbo.[schedule] WITH CHECK ADD CONSTRAINT [FK_schedule_user] FOREIGN KEY ([user_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session]') AND name = N'FK__session__client___25518C17')
    ALTER TABLE dbo.[session] WITH CHECK ADD CONSTRAINT [FK__session__client___25518C17] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session]') AND name = N'FK__session__rubric___2A164134')
    ALTER TABLE dbo.[session] WITH CHECK ADD CONSTRAINT [FK__session__rubric___2A164134] FOREIGN KEY ([rubric_version_id]) REFERENCES dbo.[rubric_version] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session]') AND name = N'FK__session__scenari__2739D489')
    ALTER TABLE dbo.[session] WITH CHECK ADD CONSTRAINT [FK__session__scenari__2739D489] FOREIGN KEY ([scenario_id]) REFERENCES dbo.[scenario] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session]') AND name = N'FK__session__user_id__2645B050')
    ALTER TABLE dbo.[session] WITH CHECK ADD CONSTRAINT [FK__session__user_id__2645B050] FOREIGN KEY ([user_id]) REFERENCES dbo.[app_user] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session_body_baseline]') AND name = N'FK_session_body_baseline_client')
    ALTER TABLE dbo.[session_body_baseline] WITH CHECK ADD CONSTRAINT [FK_session_body_baseline_client] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session_body_baseline]') AND name = N'FK_session_body_baseline_session')
    ALTER TABLE dbo.[session_body_baseline] WITH CHECK ADD CONSTRAINT [FK_session_body_baseline_session] FOREIGN KEY ([session_id]) REFERENCES dbo.[session] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session_question]') AND name = N'FK_session_question_question')
    ALTER TABLE dbo.[session_question] WITH CHECK ADD CONSTRAINT [FK_session_question_question] FOREIGN KEY ([question_id]) REFERENCES dbo.[question] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session_question]') AND name = N'FK_session_question_session')
    ALTER TABLE dbo.[session_question] WITH CHECK ADD CONSTRAINT [FK_session_question_session] FOREIGN KEY ([session_id]) REFERENCES dbo.[session] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session_turn]') AND name = N'FK_session_turn_parent')
    ALTER TABLE dbo.[session_turn] WITH CHECK ADD CONSTRAINT [FK_session_turn_parent] FOREIGN KEY ([parent_turn_id]) REFERENCES dbo.[session_turn] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session_turn]') AND name = N'FK_session_turn_session')
    ALTER TABLE dbo.[session_turn] WITH CHECK ADD CONSTRAINT [FK_session_turn_session] FOREIGN KEY ([session_id]) REFERENCES dbo.[session] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[session_turn]') AND name = N'FK_session_turn_session_question')
    ALTER TABLE dbo.[session_turn] WITH CHECK ADD CONSTRAINT [FK_session_turn_session_question] FOREIGN KEY ([session_question_id]) REFERENCES dbo.[session_question] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[topic]') AND name = N'FK__topic__client_id__0A9D95DB')
    ALTER TABLE dbo.[topic] WITH CHECK ADD CONSTRAINT [FK__topic__client_id__0A9D95DB] FOREIGN KEY ([client_id]) REFERENCES dbo.[client] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[topic_key_message]') AND name = N'FK__topic_key__topic__14270015')
    ALTER TABLE dbo.[topic_key_message] WITH CHECK ADD CONSTRAINT [FK__topic_key__topic__14270015] FOREIGN KEY ([topic_id]) REFERENCES dbo.[topic] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[topic_red_line]') AND name = N'FK_topic_red_line_topic')
    ALTER TABLE dbo.[topic_red_line] WITH CHECK ADD CONSTRAINT [FK_topic_red_line_topic] FOREIGN KEY ([topic_id]) REFERENCES dbo.[topic] ([id]) ON DELETE CASCADE;
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[user_area_progress]') AND name = N'FK_user_area_progress_area')
    ALTER TABLE dbo.[user_area_progress] WITH CHECK ADD CONSTRAINT [FK_user_area_progress_area] FOREIGN KEY ([rubric_area_id]) REFERENCES dbo.[rubric_area] ([id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE parent_object_id = OBJECT_ID(N'dbo.[user_area_progress]') AND name = N'FK_user_area_progress_user')
    ALTER TABLE dbo.[user_area_progress] WITH CHECK ADD CONSTRAINT [FK_user_area_progress_user] FOREIGN KEY ([user_id]) REFERENCES dbo.[app_user] ([id]);
GO

-- -----------------------------------------------------------------------------
-- 4. INDICES SECUNDARIOS Y FILTRADOS
-- -----------------------------------------------------------------------------
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[analysis_job]') AND name = N'idx_analysis_job_session')
    CREATE NONCLUSTERED INDEX [idx_analysis_job_session] ON dbo.[analysis_job] ([session_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[analysis_job]') AND name = N'UQ_analysis_job_labeling_identity')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_analysis_job_labeling_identity] ON dbo.[analysis_job] ([id], [session_id], [rubric_version_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[analysis_pipeline_result]') AND name = N'idx_analysis_pipeline_job')
    CREATE NONCLUSTERED INDEX [idx_analysis_pipeline_job] ON dbo.[analysis_pipeline_result] ([analysis_job_id], [pipeline]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[analysis_pipeline_result]') AND name = N'UQ_analysis_pipeline_result_fusion')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_analysis_pipeline_result_fusion] ON dbo.[analysis_pipeline_result] ([analysis_job_id]) WHERE ([pipeline]=N'fusion');
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[app_user]') AND name = N'UQ_app_user_id_client')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_app_user_id_client] ON dbo.[app_user] ([id], [client_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[audit_event]') AND name = N'idx_audit_event_client')
    CREATE NONCLUSTERED INDEX [idx_audit_event_client] ON dbo.[audit_event] ([client_id], [event_type], [occurred_at]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[consent]') AND name = N'IX_consent_client_user')
    CREATE NONCLUSTERED INDEX [IX_consent_client_user] ON dbo.[consent] ([client_id], [user_id], [consented_at] DESC) WHERE ([client_id] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'idx_deletion_request_client')
    CREATE NONCLUSTERED INDEX [idx_deletion_request_client] ON dbo.[deletion_request] ([client_id], [status]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'IX_deletion_request_subject_requested')
    CREATE NONCLUSTERED INDEX [IX_deletion_request_subject_requested] ON dbo.[deletion_request] ([subject_user_id], [requested_at] DESC);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'UX_deletion_request_pending_session')
    CREATE UNIQUE NONCLUSTERED INDEX [UX_deletion_request_pending_session] ON dbo.[deletion_request] ([subject_user_id], [session_id]) WHERE ([status]=N'pending' AND [session_id] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[deletion_request]') AND name = N'UX_deletion_request_pending_user_scope')
    CREATE UNIQUE NONCLUSTERED INDEX [UX_deletion_request_pending_user_scope] ON dbo.[deletion_request] ([subject_user_id], [scope]) WHERE ([status]=N'pending' AND [session_id] IS NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'IX_labeling_case_evidence_pending')
    CREATE NONCLUSTERED INDEX [IX_labeling_case_evidence_pending] ON dbo.[labeling_case] ([session_id], [status], [created_at]) WHERE ([evidence_purged_at] IS NULL AND [recording_evidence_path] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'IX_labeling_case_lease')
    CREATE NONCLUSTERED INDEX [IX_labeling_case_lease] ON dbo.[labeling_case] ([status], [lock_expires_at]) INCLUDE ([lock_owner_id], [lease_generation], [content_revision]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'IX_labeling_case_queue')
    CREATE NONCLUSTERED INDEX [IX_labeling_case_queue] ON dbo.[labeling_case] ([status], [session_finished_at] DESC, [id] DESC) INCLUDE ([queue_reason], [client_id], [report_id], [lock_owner_id], [lock_expires_at]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'UQ_labeling_case_number')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_labeling_case_number] ON dbo.[labeling_case] ([case_number]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_case]') AND name = N'UQ_labeling_case_report')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_labeling_case_report] ON dbo.[labeling_case] ([report_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_metric_correction]') AND name = N'IX_labeling_metric_correction_metric')
    CREATE NONCLUSTERED INDEX [IX_labeling_metric_correction_metric] ON dbo.[labeling_metric_correction] ([metric_key], [mapping_version], [unit], [review_id]) INCLUDE ([ai_value], [corrected_value]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'IX_labeling_review_recent')
    CREATE NONCLUSTERED INDEX [IX_labeling_review_recent] ON dbo.[labeling_review] ([submitted_at] DESC, [id] DESC) INCLUDE ([labeling_case_id], [reviewer_id], [review_no], [is_current]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'UQ_labeling_review_case_number')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_labeling_review_case_number] ON dbo.[labeling_review] ([labeling_case_id], [review_no]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'UQ_labeling_review_current')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_labeling_review_current] ON dbo.[labeling_review] ([labeling_case_id]) WHERE ([is_current]=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'UQ_labeling_review_idempotency')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_labeling_review_idempotency] ON dbo.[labeling_review] ([labeling_case_id], [idempotency_key]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_review]') AND name = N'UQ_labeling_review_identity')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_labeling_review_identity] ON dbo.[labeling_review] ([id], [labeling_case_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[labeling_rubric_correction]') AND name = N'IX_labeling_rubric_correction_area')
    CREATE NONCLUSTERED INDEX [IX_labeling_rubric_correction_area] ON dbo.[labeling_rubric_correction] ([rubric_area_id], [review_id]) INCLUDE ([ai_value], [corrected_value]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[master_access]') AND name = N'UQ_master_access_token')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_master_access_token] ON dbo.[master_access] ([token_hash]) WHERE ([token_hash] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[microlesson]') AND name = N'idx_microlesson_client')
    CREATE NONCLUSTERED INDEX [idx_microlesson_client] ON dbo.[microlesson] ([client_id], [status]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[microlesson]') AND name = N'idx_microlesson_client_status')
    CREATE NONCLUSTERED INDEX [idx_microlesson_client_status] ON dbo.[microlesson] ([client_id], [status], [is_deleted]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[microlesson]') AND name = N'idx_microlesson_scenario')
    CREATE NONCLUSTERED INDEX [idx_microlesson_scenario] ON dbo.[microlesson] ([scenario_id], [is_deleted]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[microlesson]') AND name = N'UQ_microlesson_id_client')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_microlesson_id_client] ON dbo.[microlesson] ([id], [client_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[microlesson_assignment]') AND name = N'IX_microlesson_assignment_lesson')
    CREATE NONCLUSTERED INDEX [IX_microlesson_assignment_lesson] ON dbo.[microlesson_assignment] ([client_id], [microlesson_id], [status]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[microlesson_assignment]') AND name = N'IX_microlesson_assignment_user')
    CREATE NONCLUSTERED INDEX [IX_microlesson_assignment_user] ON dbo.[microlesson_assignment] ([client_id], [user_id], [status], [sort_order], [assigned_at]) INCLUDE ([microlesson_id], [completed_at]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[microlesson_assignment]') AND name = N'UQ_microlesson_assignment_active')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_microlesson_assignment_active] ON dbo.[microlesson_assignment] ([client_id], [user_id], [microlesson_id]) WHERE ([status] IN ('assigned', 'in_progress'));
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[pending_access]') AND name = N'IX_pending_access_client')
    CREATE NONCLUSTERED INDEX [IX_pending_access_client] ON dbo.[pending_access] ([client_id], [created_at]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[pending_access]') AND name = N'UQ_pending_access_email')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_pending_access_email] ON dbo.[pending_access] ([expected_email]) WHERE ([expected_email] IS NOT NULL AND [used_at] IS NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[pending_access]') AND name = N'UQ_pending_access_token')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_pending_access_token] ON dbo.[pending_access] ([token_hash]) WHERE ([token_hash] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[question]') AND name = N'idx_question_client_topic')
    CREATE NONCLUSTERED INDEX [idx_question_client_topic] ON dbo.[question] ([client_id], [topic_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[question]') AND name = N'idx_question_status')
    CREATE NONCLUSTERED INDEX [idx_question_status] ON dbo.[question] ([status], [in_bank]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[recommendation]') AND name = N'idx_recommendation_user')
    CREATE NONCLUSTERED INDEX [idx_recommendation_user] ON dbo.[recommendation] ([user_id], [status]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[report]') AND name = N'UQ_report_labeling_current')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_report_labeling_current] ON dbo.[report] ([session_id]) WHERE ([is_current]=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[report]') AND name = N'UQ_report_labeling_identity')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_report_labeling_identity] ON dbo.[report] ([id], [session_id], [analysis_job_id], [rubric_version_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[report]') AND name = N'UQ_report_labeling_version')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_report_labeling_version] ON dbo.[report] ([session_id], [version_no]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[retention_policy]') AND name = N'idx_retention_policy_client')
    CREATE NONCLUSTERED INDEX [idx_retention_policy_client] ON dbo.[retention_policy] ([client_id], [is_current]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[retention_policy]') AND name = N'UX_retention_policy_client_current')
    CREATE UNIQUE NONCLUSTERED INDEX [UX_retention_policy_client_current] ON dbo.[retention_policy] ([client_id]) WHERE ([is_current]=(1));
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[retention_policy]') AND name = N'UX_retention_policy_client_version')
    CREATE UNIQUE NONCLUSTERED INDEX [UX_retention_policy_client_version] ON dbo.[retention_policy] ([client_id], [version_label]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[rubric_descriptor]') AND name = N'idx_rubric_descriptor_area')
    CREATE NONCLUSTERED INDEX [idx_rubric_descriptor_area] ON dbo.[rubric_descriptor] ([rubric_area_id], [level]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[scenario]') AND name = N'UQ_scenario_id_client')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_scenario_id_client] ON dbo.[scenario] ([id], [client_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[scenario_question]') AND name = N'idx_scenario_question_lookup')
    CREATE NONCLUSTERED INDEX [idx_scenario_question_lookup] ON dbo.[scenario_question] ([scenario_id], [sequence_no]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[schedule]') AND name = N'idx_schedule_user_date')
    CREATE NONCLUSTERED INDEX [idx_schedule_user_date] ON dbo.[schedule] ([user_id], [scheduled_date]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[schedule]') AND name = N'IX_schedule_client_user_date')
    CREATE NONCLUSTERED INDEX [IX_schedule_client_user_date] ON dbo.[schedule] ([client_id], [user_id], [scheduled_date], [status]) INCLUDE ([scenario_id], [session_id], [updated_at]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[schedule]') AND name = N'UQ_schedule_session')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_schedule_session] ON dbo.[schedule] ([session_id]) WHERE ([session_id] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session]') AND name = N'IX_session_retention_pending')
    CREATE NONCLUSTERED INDEX [IX_session_retention_pending] ON dbo.[session] ([status], [media_purged_at], [finished_at]) WHERE ([is_deleted]=(0) AND [media_purged_at] IS NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session]') AND name = N'IX_session_status_updated')
    CREATE NONCLUSTERED INDEX [IX_session_status_updated] ON dbo.[session] ([status], [updated_at]) INCLUDE ([client_id], [user_id], [external_session_id], [recording_blob_path], [finished_at]) WHERE ([is_deleted]=(0));
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session]') AND name = N'UQ_session_external_id')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_session_external_id] ON dbo.[session] ([external_session_id]) WHERE ([external_session_id] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session]') AND name = N'UQ_session_idempotency')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_session_idempotency] ON dbo.[session] ([user_id], [idempotency_key]) WHERE ([idempotency_key] IS NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session]') AND name = N'UQ_session_labeling_identity')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_session_labeling_identity] ON dbo.[session] ([id], [client_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session_body_baseline]') AND name = N'IX_session_body_baseline_client_status')
    CREATE NONCLUSTERED INDEX [IX_session_body_baseline_client_status] ON dbo.[session_body_baseline] ([client_id], [status]) INCLUDE ([session_id], [updated_at]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session_body_baseline]') AND name = N'UQ_session_body_baseline_session')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_session_body_baseline_session] ON dbo.[session_body_baseline] ([session_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session_question]') AND name = N'idx_session_question_sess')
    CREATE NONCLUSTERED INDEX [idx_session_question_sess] ON dbo.[session_question] ([session_id], [sequence_no]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session_turn]') AND name = N'IX_session_turn_session_base_seq')
    CREATE NONCLUSTERED INDEX [IX_session_turn_session_base_seq] ON dbo.[session_turn] ([session_id], [base_sequence_no], [followup_depth]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session_turn]') AND name = N'IX_session_turn_session_status')
    CREATE NONCLUSTERED INDEX [IX_session_turn_session_status] ON dbo.[session_turn] ([session_id], [asr_status]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[session_turn]') AND name = N'UX_session_turn_session_index')
    CREATE UNIQUE NONCLUSTERED INDEX [UX_session_turn_session_index] ON dbo.[session_turn] ([session_id], [turn_index]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[topic_red_line]') AND name = N'idx_topic_red_line_topic')
    CREATE NONCLUSTERED INDEX [idx_topic_red_line_topic] ON dbo.[topic_red_line] ([topic_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[user_area_progress]') AND name = N'idx_user_area_progress_user')
    CREATE NONCLUSTERED INDEX [idx_user_area_progress_user] ON dbo.[user_area_progress] ([user_id], [rubric_area_id]);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.[user_area_progress]') AND name = N'UQ_user_area_progress_user_area')
    CREATE UNIQUE NONCLUSTERED INDEX [UQ_user_area_progress_user_area] ON dbo.[user_area_progress] ([user_id], [rubric_area_id]);
GO
