-- Aditiva: solo crea invitaciones globales. No crea usuarios ni modifica roles.
SET XACT_ABORT ON;
SET LOCK_TIMEOUT 5000;
IF SESSION_CONTEXT(N'voxready_expected_database') IS NULL
 OR DB_NAME()<>CONVERT(nvarchar(128),SESSION_CONTEXT(N'voxready_expected_database'))
 THROW 51000,'Destino no confirmado.',1;
BEGIN TRY
 BEGIN TRANSACTION;
 IF OBJECT_ID('dbo.master_access','U') IS NOT NULL
  THROW 51000,'La tabla ya existe; verificarla sin reemplazarla.',1;
 IF COL_LENGTH('dbo.entra_identity','user_id') IS NULL
  OR COL_LENGTH('dbo.pending_access','account_choice') IS NULL
  OR NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id=OBJECT_ID('dbo.app_user')
                 AND name='client_id' AND is_nullable=1)
  THROW 51000,'Falta el esquema previo de accesos o el soporte de maestros globales.',1;
 CREATE TABLE dbo.master_access (
  id UNIQUEIDENTIFIER NOT NULL CONSTRAINT PK_master_access PRIMARY KEY,
  display_name NVARCHAR(150) NOT NULL,
  created_by UNIQUEIDENTIFIER NOT NULL,
  created_at DATETIME2 NOT NULL CONSTRAINT DF_master_access_created DEFAULT SYSUTCDATETIME(),
  updated_at DATETIME2 NOT NULL CONSTRAINT DF_master_access_updated DEFAULT SYSUTCDATETIME(),
  token_hash CHAR(64) COLLATE Latin1_General_100_BIN2 NULL,
  expires_at DATETIME2 NULL,
  generation INT NOT NULL CONSTRAINT DF_master_access_generation DEFAULT 0,
  used_at DATETIME2 NULL,
  completed_user_id UNIQUEIDENTIFIER NULL,
  CONSTRAINT FK_master_access_creator FOREIGN KEY(created_by) REFERENCES dbo.app_user(id),
  CONSTRAINT FK_master_access_completed FOREIGN KEY(completed_user_id) REFERENCES dbo.app_user(id),
  CONSTRAINT CK_master_access_name CHECK(LEN(LTRIM(RTRIM(display_name))) BETWEEN 1 AND 150),
  CONSTRAINT CK_master_access_token CHECK(
   (token_hash IS NULL AND expires_at IS NULL AND generation=0) OR
   (token_hash IS NOT NULL AND expires_at IS NOT NULL AND generation>0)),
  CONSTRAINT CK_master_access_completion CHECK(
   (used_at IS NULL AND completed_user_id IS NULL) OR
   (used_at IS NOT NULL AND completed_user_id IS NOT NULL AND token_hash IS NOT NULL))
 );
 CREATE UNIQUE INDEX UQ_master_access_token ON dbo.master_access(token_hash) WHERE token_hash IS NOT NULL;
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF XACT_STATE()<>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
