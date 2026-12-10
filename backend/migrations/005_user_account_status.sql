-- Run before deploying the user directory backend. Existing accounts stay active.
SET XACT_ABORT ON;
IF CONVERT(nvarchar(128),SESSION_CONTEXT(N'voxready_expected_database')) IS NULL
 OR DB_NAME()<>CONVERT(nvarchar(128),SESSION_CONTEXT(N'voxready_expected_database'))
    THROW 51000,'La base no coincide con el destino confirmado.',1;
BEGIN TRY
 BEGIN TRANSACTION;
 IF COL_LENGTH('dbo.app_user','account_status') IS NULL
    ALTER TABLE dbo.app_user ADD account_status NVARCHAR(20) NOT NULL
        CONSTRAINT DF_app_user_account_status DEFAULT 'active' WITH VALUES;
 IF NOT EXISTS (SELECT 1 FROM sys.check_constraints
                WHERE parent_object_id=OBJECT_ID('dbo.app_user') AND name='CK_app_user_account_status')
    EXEC(N'ALTER TABLE dbo.app_user WITH CHECK ADD CONSTRAINT CK_app_user_account_status
        CHECK (account_status IN (''active'',''suspended'') AND (role<>''master_config'' OR account_status=''active''))');
 COMMIT;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
