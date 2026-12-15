-- =============================================================================
-- VoxReady — 03_bootstrap_master.sql
-- Crea y vincula el PRIMER Configurador Maestro (master_config) en produccion.
--
-- INSTRUCCIONES:
--   1. Reemplaza los 5 valores <REEMPLAZAR_...> con la cuenta real de Microsoft
--      Entra External ID de Alloxentric que administrara la plataforma.
--   2. El Object ID (@EntraObjectId) corresponde al atributo "Object ID" (oid)
--      del usuario en el portal de Microsoft Entra ID.
--   3. Ejecuta el script una vez en sqldb-voxready. Luego podras invitar mas
--      maestros, empresas y administradores directamente desde la interfaz web.
-- =============================================================================
SET XACT_ABORT ON;

DECLARE @MasterEmail       NVARCHAR(255)    = N'<REEMPLAZAR_CORREO_MAESTRO>';
DECLARE @MasterDisplayName NVARCHAR(150)    = N'<REEMPLAZAR_NOMBRE_MAESTRO>';
DECLARE @EntraTenantIdText NVARCHAR(64)     = N'<REEMPLAZAR_ENTRA_TENANT_ID_UUID>';
DECLARE @EntraObjectIdText NVARCHAR(64)     = N'<REEMPLAZAR_ENTRA_USER_OBJECT_ID_UUID>';
DECLARE @EntraIssuer       NVARCHAR(512)    = N'https://<REEMPLAZAR_SUBDOMINIO>.ciamlogin.com/<REEMPLAZAR_ENTRA_TENANT_ID_UUID>/v2.0';

IF @MasterEmail LIKE N'%<REEMPLAZAR%'
   OR @MasterDisplayName LIKE N'%<REEMPLAZAR%'
   OR @EntraTenantIdText LIKE N'%<REEMPLAZAR%'
   OR @EntraObjectIdText LIKE N'%<REEMPLAZAR%'
   OR @EntraIssuer LIKE N'%<REEMPLAZAR%'
BEGIN
    THROW 51000, 'Debes reemplazar todos los valores <REEMPLAZAR_...> antes de ejecutar 03_bootstrap_master.sql.', 1;
END;

DECLARE @TenantId UNIQUEIDENTIFIER = TRY_CONVERT(UNIQUEIDENTIFIER, @EntraTenantIdText);
DECLARE @ObjectId UNIQUEIDENTIFIER = TRY_CONVERT(UNIQUEIDENTIFIER, @EntraObjectIdText);

IF @TenantId IS NULL OR @ObjectId IS NULL
BEGIN
    THROW 51001, '@EntraTenantIdText y @EntraObjectIdText deben ser UUID validos.', 1;
END;

BEGIN TRANSACTION;

DECLARE @UserId UNIQUEIDENTIFIER;
SELECT @UserId = user_id
FROM dbo.entra_identity
WHERE tenant_id = @TenantId AND object_id = @ObjectId;

IF @UserId IS NULL
BEGIN
    SELECT @UserId = id
    FROM dbo.app_user
    WHERE LOWER(email) = LOWER(@MasterEmail) AND is_deleted = 0;
END;

IF @UserId IS NULL
BEGIN
    SET @UserId = NEWID();
    INSERT INTO dbo.app_user (
        id, client_id, email, display_name, role, preferred_language,
        account_status, is_deleted, created_at, updated_at
    )
    VALUES (
        @UserId, NULL, LOWER(LTRIM(RTRIM(@MasterEmail))), LTRIM(RTRIM(@MasterDisplayName)),
        N'master_config', 'es', N'active', 0, SYSUTCDATETIME(), SYSUTCDATETIME()
    );
END
ELSE
BEGIN
    UPDATE dbo.app_user
    SET client_id = NULL,
        role = N'master_config',
        account_status = N'active',
        is_deleted = 0,
        updated_at = SYSUTCDATETIME()
    WHERE id = @UserId;
END;

IF NOT EXISTS (SELECT 1 FROM dbo.entra_identity WHERE tenant_id = @TenantId AND object_id = @ObjectId)
BEGIN
    INSERT INTO dbo.entra_identity (tenant_id, object_id, user_id, issuer, created_at)
    VALUES (@TenantId, @ObjectId, @UserId, @EntraIssuer, SYSUTCDATETIME());
END;

COMMIT TRANSACTION;

SELECT u.id AS user_id, u.email, u.display_name, u.role, u.account_status, ei.tenant_id, ei.object_id
FROM dbo.app_user u
JOIN dbo.entra_identity ei ON ei.user_id = u.id
WHERE u.id = @UserId;
GO
