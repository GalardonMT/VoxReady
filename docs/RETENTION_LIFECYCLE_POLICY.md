# Retención UK GDPR, Purga de Videos y Ciclo de Vida en Azure Blob Storage (`GDPR-09` / `GDPR-10`)

Este documento describe cómo opera la purga automática de grabaciones biométricas en VoxReady y cómo interactúa con Azure Blob Storage Lifecycle Management y la Cola de Etiquetado (`labeling-evidence/`).

---

## 1. Mapa real de contenedores y prefijos en Azure Blob Storage

| Contenedor | Prefijo | Contenido | Política de purga |
| :--- | :--- | :--- | :--- |
| `recordings` | `recordings/recordings/` | Grabaciones biométricas de sesiones de voceros (`recordings/{session_id}.webm`). | **Purga primaria** por `retention_job.py` (según `dbo.retention_policy` + snapshot `dbo.consent`) + **Red de seguridad** en Azure Lifecycle Management a los **370 días** (`365` máx. + `5` de margen). |
| `recordings` | `recordings/labeling-evidence/` | Copias inmutables selladas para QA en `dbo.labeling_case`. | **Excluida** de la regla ciega de Lifecycle. Purgada únicamente por `retention_job.py` cuando la sesión ya expiró o es `metrics_only` **y** el caso está resuelto (`status = 'reviewed'`) o excede `LABELING_EVIDENCE_MAX_DAYS` (default `90` días). `labeling_api.py` responde `410 RECORDING_RETAINED_OR_DELETED` con elegancia. |
| `recordings` | `recordings/microlessons/` | Videos formativos del catálogo de Microlecciones (contenido institucional, sin datos biométricos). | **Protegida permanentemente.** Nunca incluida en `retention_job.py` ni en `prefixMatch` de Azure Lifecycle Management. |
| `reports` | `(raíz)` | Reportes JSON (`{session_id}_report.json`) con métricas agregadas y transcripciones. | **Conservada en Paquete 3** (purga solo de video). El borrado/anonimización de datos personales y transcripciones bajo solicitud del titular se aborda en **Paquete 4** (`deletion_request`). |

> **Regla crítica de seguridad:** nunca configure `prefixMatch: ["recordings/"]` en Azure Storage Management Policy porque eliminaría `recordings/microlessons/` y `recordings/labeling-evidence/`. Utilice siempre **`recordings/recordings/`**.

---

## 2. Reglas de negocio del job idempotente (`backend/retention_job.py`)

1. **Solo sesiones terminales:** jamás purga sesiones en `'created'`, `'consented'` o `'analyzing'`. Solo evalúa sesiones en `'completed'`, `'failed'` o `'cancelled'` con `is_deleted = 0` y `media_purged_at IS NULL`.
2. **Principio de minimización UK GDPR:** delega en `retention_store.evaluate_recording_access`, aplicando la regla más restrictiva entre la política vigente de la empresa (`dbo.retention_policy`) y el snapshot consentido (`dbo.consent`):
   - `metrics_only`: elegible de inmediato al finalizar la sesión.
   - `full_recording`: elegible cuando `UTC_NOW > COALESCE(finished_at, recording_uploaded_at, created_at) + min(term_days vigente, term_days consentido)`.
3. **Purga exclusivamente de video (Paquete 3):**
   - Elimina los blobs bajo `recordings/` en Azure Blob Storage (ignorando `404` / `ResourceNotFoundError` para garantizar idempotencia).
   - Marca `dbo.session.media_purged_at` y `media_purge_reason` (`'metrics_only'` o `'expired'`) **solo después** de confirmar la eliminación en Storage.
   - Conserva intactos `dbo.report`, `dbo.area_score`, `dbo.user_area_progress`, `dbo.session_turn` y `reports/{id}_report.json`.
4. **Evidencia sellada (`labeling-evidence/`):**
   - Si la sesión asociada no es elegible aún → se conserva.
   - Si la sesión es elegible (`metrics_only` o `expired`) y el caso está `reviewed` → se purga el blob sellado (incluyendo `version_id` si existe) y se marca `dbo.labeling_case.evidence_purged_at` sin borrar `recording_evidence_path` para preservar la trazabilidad histórica.
   - Si el caso sigue `pending` dentro de `LABELING_EVIDENCE_MAX_DAYS` (default `90` días) → se protege para permitir la revisión humana QA.
5. **Concurrencia y auditoría:**
   - Usa `sys.sp_getapplock` (`@Resource='voxready-retention-job-v1'`, `@LockOwner='Session'`) para impedir barridos superpuestos entre múltiples réplicas.
   - Registra eventos inmutables en `dbo.audit_event`: `retention_media_purged`, `retention_evidence_purged` y `retention_job_completed`.

---

## 3. Operación en Docker local y Azure

### A. Simulación segura (`--dry-run`) y ejecución manual vía Docker
```powershell
# Simulación sin borrados ni escrituras SQL
docker compose --profile maintenance run --rm --build retention-job --dry-run

# Simulación filtrada a una empresa específica en formato JSON
docker compose --profile maintenance run --rm retention-job --dry-run --client-id <CLIENT_UUID> --json

# Ejecución real (borra blobs elegibles y audita en SQL)
docker compose --profile maintenance run --rm retention-job --batch-size 50
```

### B. Programación automática en `ca-backend-api` (o Container Apps Job)
- **Opción integrada (por defecto en `.env.example`):** definir `ENABLE_RETENTION_JOB=true` y `RETENTION_JOB_INTERVAL_SECONDS=86400` en las variables de entorno de `ca-backend-api`.
- **Opción desacoplada recomendada para producción (Azure Container Apps Job cron diario):**
  - Mantener `ENABLE_RETENTION_JOB=false` en `ca-backend-api` y programar un **Azure Container Apps Job** (`--trigger-type Schedule --cron-expression "0 3 * * *"`) usando la misma imagen `backend-api` con comando `["python", "scripts/run_retention_job.py", "--batch-size", "200"]`.

### C. Aplicar regla de Lifecycle Management en Azure Storage (`GDPR-10`)
```powershell
# 1. Revisar cambios sin aplicar (-WhatIf)
.\scripts\apply-storage-lifecycle.ps1 `
    -StorageAccountName <TU_STORAGE_ACCOUNT> `
    -ResourceGroupName rg-voxready-dev `
    -WhatIf

# 2. Aplicar política oficialmente
.\scripts\apply-storage-lifecycle.ps1 `
    -StorageAccountName <TU_STORAGE_ACCOUNT> `
    -ResourceGroupName rg-voxready-dev
```
La política aplicada se encuentra versionada en [infra/azure/storage-lifecycle-policy.json](../infra/azure/storage-lifecycle-policy.json).
