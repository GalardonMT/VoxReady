# Scripts de Administración y Migración — Backend VoxReady

## Despliegue en una base de datos nueva (Producción)

Para aprovisionar una instancia limpia de **Azure SQL Database (`sqldb-voxready`)**, utiliza directamente los scripts SQL autocontenidos e idempotentes ubicados en la carpeta **`infra/sql/`** (o `sql/` en el paquete de entrega):

1. `01_schema_completo.sql` — Esquema completo (44 tablas activas, claves primarias/foráneas, restricciones `CHECK` e índices).
2. `02_seed_obligatorio.sql` — Rúbrica VISUM publicada inicial (`v1.0`), 12 descriptores y 16 métricas/umbrales.
3. `03_bootstrap_master.sql` — Creación y vinculación del primer usuario `master_config` con Microsoft Entra External ID.
4. `04_seed_catalogo_visum.sql` *(opcional)* — 3 temas maestros globales VISUM (`client_id = NULL`) y 24 preguntas maestras.

Consulta `infra/sql/README.md` y `docs/entrega-alloxentric/GUIA_DESPLIEGUE_Y_TRANSICION_PRODUCCION.md` para los comandos exactos con `sqlcmd -b`.

---

## Utilidades Python en `backend/scripts/`

Los scripts de esta carpeta se conservan como utilidades operativas y de verificación sobre instancias ya desplegadas:

* `prepare_azure_database.py`: verifica estructura e índices requeridos sobre una base existente (`--verify-only` no realiza escrituras).
* `prepare_user_directory.py`: aplica/verifica la migración aditiva de estado de cuenta (`migrations/005_user_account_status.sql`).
* `seed_master_topics.py` y `master_topics_seed.json`: fuente canónica de los 3 temas maestros globales VISUM (utilizada para generar `infra/sql/04_seed_catalogo_visum.sql`).
* `seed_dev_users.py`: utilidad exclusiva de entorno local de desarrollo (no ejecutar en producción).
