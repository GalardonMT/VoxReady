# Scripts SQL de Aprovisionamiento — VoxReady (Azure SQL Database)

Scripts autocontenidos e idempotentes para inicializar una base de datos `sqldb-voxready` nueva en producción sin depender del historial de migraciones de desarrollo.

## Orden de ejecución obligatorio

Ejecutar los scripts en orden sobre la base `sqldb-voxready` (colación `SQL_Latin1_General_CP1_CI_AS`) mediante **Azure Data Studio**, **SSMS** o `sqlcmd`:

| Orden | Archivo | Obligatorio | Propósito |
| :---: | :--- | :---: | :--- |
| 1 | `01_schema_completo.sql` | Sí | Crea las 44 tablas activas, claves primarias, restricciones `CHECK`, claves foráneas e índices secundarios/filtrados. |
| 2 | `02_seed_obligatorio.sql` | Sí | Inserta la rúbrica VISUM inicial publicada (`v1.0`: 4 áreas con pesos 30/20/35/15, 12 descriptores) y las 16 métricas + umbrales base. |
| 3 | `03_bootstrap_master.sql` | Sí | Crea y vincula el **primer Configurador Maestro** (`master_config`) con su identidad de Microsoft Entra External ID. *(Editar las 5 variables `<REEMPLAZAR_...>` antes de ejecutar).* |
| 4 | `04_seed_catalogo_visum.sql` | Opcional | Carga 3 temas maestros globales VISUM (`client_id = NULL`), 6 mensajes clave, 6 líneas rojas y 24 preguntas maestras iniciales. |

## Ejemplo de ejecución segura con `sqlcmd`

Usa `-b` para detener inmediatamente la ejecución ante cualquier error y `SQLCMDPASSWORD` para no exponer la contraseña en el historial del terminal:

### PowerShell
```powershell
$env:SQLCMDPASSWORD = "<CONTRASEÑA_SQL>"
$Server = "<servidor>.database.windows.net"

foreach ($file in @("01_schema_completo.sql", "02_seed_obligatorio.sql", "03_bootstrap_master.sql")) {
    # Editar previamente los 5 parametros <REEMPLAZAR_...> en 03_bootstrap_master.sql
    sqlcmd -S $Server -d sqldb-voxready -U voxreadyadmin -N -b -i $file
    if ($LASTEXITCODE -ne 0) { throw "Error ejecutando $file (exit=$LASTEXITCODE)" }
}

# Opcional (catalogo inicial de 3 temas maestros VISUM):
sqlcmd -S $Server -d sqldb-voxready -U voxreadyadmin -N -b -i 04_seed_catalogo_visum.sql
if ($LASTEXITCODE -ne 0) { throw "Error ejecutando 04_seed_catalogo_visum.sql (exit=$LASTEXITCODE)" }

Remove-Item Env:SQLCMDPASSWORD
```

### Bash
```bash
set -euo pipefail
export SQLCMDPASSWORD="<CONTRASEÑA_SQL>"
SERVER="<servidor>.database.windows.net"

sqlcmd -S "$SERVER" -d sqldb-voxready -U voxreadyadmin -N -b -i 01_schema_completo.sql
sqlcmd -S "$SERVER" -d sqldb-voxready -U voxreadyadmin -N -b -i 02_seed_obligatorio.sql
# Editar previamente los 5 parametros <REEMPLAZAR_...> en 03_bootstrap_master.sql
sqlcmd -S "$SERVER" -d sqldb-voxready -U voxreadyadmin -N -b -i 03_bootstrap_master.sql
# Opcional:
sqlcmd -S "$SERVER" -d sqldb-voxready -U voxreadyadmin -N -b -i 04_seed_catalogo_visum.sql
unset SQLCMDPASSWORD
```

## Consulta rápida de verificación

```sql
SELECT
  (SELECT COUNT(*) FROM sys.tables WHERE SCHEMA_NAME(schema_id) = 'dbo') AS tablas_creadas,
  (SELECT COUNT(*) FROM dbo.rubric_version WHERE status = 'published') AS rubricas_publicadas,
  (SELECT COUNT(*) FROM dbo.rubric_metric_definition) AS definiciones_metricas,
  (SELECT COUNT(*) FROM dbo.app_user WHERE role = 'master_config' AND is_deleted = 0) AS usuarios_maestros;
```

Resultado esperado tras ejecutar `01`–`03`: `tablas_creadas = 44`, `rubricas_publicadas = 1`, `definiciones_metricas = 16`, `usuarios_maestros >= 1`.
