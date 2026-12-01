SET XACT_ABORT ON;
BEGIN TRY
 BEGIN TRANSACTION;
 IF COL_LENGTH('dbo.client','description') IS NULL ALTER TABLE dbo.client ADD description NVARCHAR(2000) NULL;
 IF EXISTS (SELECT 1 FROM dbo.client WHERE is_deleted=0 GROUP BY LTRIM(RTRIM(name)) COLLATE Latin1_General_100_CI_AI HAVING COUNT(*)>1)
  THROW 51000, 'Hay clientes con nombres duplicados; resolverlos antes de aplicar la migracion.', 1;
 IF COL_LENGTH('dbo.client','normalized_name') IS NULL EXEC('ALTER TABLE dbo.client ADD normalized_name AS (LTRIM(RTRIM(name)) COLLATE Latin1_General_100_CI_AI) PERSISTED');
 IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.client') AND name='UQ_client_normalized_name')
  EXEC('CREATE UNIQUE INDEX UQ_client_normalized_name ON dbo.client(normalized_name) WHERE is_deleted=0');
 IF EXISTS (SELECT 1 FROM dbo.app_user WHERE role='spokesperson' AND is_deleted=0 AND client_id IS NOT NULL GROUP BY client_id,LTRIM(RTRIM(display_name)) COLLATE Latin1_General_100_CI_AI HAVING COUNT(*)>1)
  THROW 51000, 'Hay voceros con nombres duplicados en una empresa.', 1;
 IF COL_LENGTH('dbo.app_user','normalized_spokesperson_name') IS NULL EXEC('ALTER TABLE dbo.app_user ADD normalized_spokesperson_name AS (LTRIM(RTRIM(display_name)) COLLATE Latin1_General_100_CI_AI) PERSISTED');
 IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.app_user') AND name='UQ_spokesperson_client_name')
  EXEC('CREATE UNIQUE INDEX UQ_spokesperson_client_name ON dbo.app_user(client_id,normalized_spokesperson_name) WHERE role=''spokesperson'' AND is_deleted=0 AND client_id IS NOT NULL');
 IF OBJECT_ID('dbo.pending_access','U') IS NOT NULL
 BEGIN
  IF EXISTS (SELECT 1 FROM dbo.pending_access WHERE role='spokesperson' GROUP BY client_id,LTRIM(RTRIM(display_name)) COLLATE Latin1_General_100_CI_AI HAVING COUNT(*)>1)
   THROW 51000, 'Hay accesos de vocero duplicados.', 1;
  IF COL_LENGTH('dbo.pending_access','normalized_spokesperson_name') IS NULL EXEC('ALTER TABLE dbo.pending_access ADD normalized_spokesperson_name AS (LTRIM(RTRIM(display_name)) COLLATE Latin1_General_100_CI_AI) PERSISTED');
  IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.pending_access') AND name='UQ_pending_spokesperson_client_name')
   EXEC('CREATE UNIQUE INDEX UQ_pending_spokesperson_client_name ON dbo.pending_access(client_id,normalized_spokesperson_name) WHERE role=''spokesperson''');
 END;
 COMMIT;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
