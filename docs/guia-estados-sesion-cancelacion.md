# Guía de compatibilidad: Ciclo de vida de sesiones y cancelación (`cancelled`)

Este documento define las reglas técnicas que deben respetar **ambas ramas** —la implementación del ciclo de vida/rescate de sesiones (`feat/session-lifecycle-states`) y la implementación de cancelación manual/cierre de ventana— para que se integren sin conflictos de base de datos, contratos API ni métricas.

---

## 1. Principio rector

- **`dbo.session.status` es la única fuente de verdad** para determinar la validez y etapa de una entrevista.
- **`dbo.session.finished_at` NO se usa como criterio de validez.** Solo registra la marca temporal UTC en la que una sesión alcanzó un **estado terminal** (`completed`, `failed` o `cancelled`).

---

## 2. Estados canónicos de `dbo.session.status`

La migración [session_lifecycle_migration.py](../backend/session_lifecycle_migration.py) (ejecutada mediante [prepare_azure_database.py](../backend/scripts/prepare_azure_database.py)) impone la restricción confiable `CK_session_status` en Azure SQL con exactamente estos **5 valores**:

| Estado (`status`) | Tipo | Cuándo aplica | `finished_at` |
| :--- | :--- | :--- | :--- |
| `created` | Activo | Valor inicial al crear la sesión (`POST /sessions`). | `NULL` |
| `analyzing` | Activo | La grabación terminó, el blob existe en Storage y se envió al worker. | `NULL` *(se limpia/no se escribe al entrar en análisis)* |
| `cancelled` | Terminal | El vocero canceló manualmente, cerró la ventana durante la grabación, descartó la subida o la sesión venció sin grabación en Blob. | `SYSUTCDATETIME()` |
| `failed` | Terminal *(rescatable)* | Falló el análisis multimodal (o falló `/finish` teniendo el blob ya subido). Existe grabación candidata a re-evaluación en el Panel Maestro. | `SYSUTCDATETIME()` |
| `completed` | Terminal | Análisis finalizado con reporte vigente (`dbo.report.is_current = 1`). | `SYSUTCDATETIME()` |

> ### Regla crítica de ortografía (`cancelled` con doble `l`)
> - Usar **siempre `'cancelled'`** (doble `l`), **nunca `'canceled'`**.
> - Todo el backend existente ([client_usage.py](../backend/client_usage.py), [schedule_store.py](../backend/schedule_store.py)) y el frontend ([progressService.ts](../frontend/src/services/progressService.ts)) ya usan `'cancelled'`.
> - Azure SQL rechazará cualquier `INSERT`/`UPDATE` con `'canceled'` o `'processing'` por `CK_session_status`.
> - Si necesitas validar estados en Python, importa las constantes desde `session_lifecycle_migration`:
>   `SESSION_STATUSES`, `ACTIVE_SESSION_STATUSES`, `TERMINAL_SESSION_STATUSES`.
> - **No confundir tablas:** `'processing'` sigue siendo válido únicamente en `dbo.session_turn.asr_status`, nunca en `dbo.session.status`.

---

## 3. Nuevas columnas ya contempladas en el esquema (Paso 1)

Para evitar colisiones de migraciones, ya quedaron definidas de forma aditiva e idempotente en [session_lifecycle_migration.py](../backend/session_lifecycle_migration.py):

- **`dbo.session`:**
  - `recording_blob_path NVARCHAR(500) NULL`
  - `recording_uploaded_at DATETIME2(3) NULL`
  - Restricción `CK_session_status`
  - Índice filtrado `IX_session_status_updated` sobre `(status, updated_at)` con `WHERE is_deleted = 0`
- **`dbo.analysis_job`:**
  - `failure_code NVARCHAR(64) NULL`
  - `is_retryable BIT NOT NULL DEFAULT (1)`
  - `attempt_no INT NOT NULL DEFAULT (1)` con `CK_analysis_job_attempt_no CHECK (attempt_no >= 1)`

**No crees otra migración sobre `dbo.session.status`**; si necesitas columnas adicionales exclusivas de cancelación (por ejemplo `cancel_reason`), agrégalas en una migración aditiva aparte con `IF COL_LENGTH(...) IS NULL`.

---

## 4. Matriz de transiciones permitidas para la cancelación

Tu implementación de cancelación debe respetar estrictamente estas reglas:

| Estado actual en `dbo.session` | Resultado esperado de cancelar | Código HTTP |
| :--- | :--- | :---: |
| `created` *(y `consented` cuando entre UK GDPR)* | Transiciona a `status = 'cancelled'`, `finished_at = SYSUTCDATETIME()`, `updated_at = SYSUTCDATETIME()`. | `200 OK` |
| `cancelled` | **Idempotente**: no modifica fechas ni falla (cubre doble clic o disparo simultáneo de botón + cierre de pestaña). | `200 OK` |
| `analyzing` | **Prohibido cancelar**: la grabación ya está siendo procesada por el worker. | `409 Conflict` |
| `failed` | **Prohibido cancelar**: la grabación está resguardada para rescate en Master. | `409 Conflict` |
| `completed` | **Prohibido cancelar**: la entrevista ya cuenta con informe. | `409 Conflict` |

### Reglas obligatorias de datos al cancelar
1. **Nunca borrar físicamente ni marcar `is_deleted = 1`:** la cancelación es un estado de negocio (`status = 'cancelled'`), no una baja de registro (regla de `indicaciones/AGENTS.md`).
2. **No escribir `recording_blob_path` ni crear `analysis_job`** en una cancelación.
3. **Respetar `dbo.session_turn` existentes:** si el vocero alcanzó a responder 1 o 2 turnos antes de cancelar, déjalos intactos en `dbo.session_turn` (no los borres); al estar `dbo.session.status = 'cancelled'`, nunca serán procesados ni contados como entrevista válida.

---

## 5. Contrato recomendado del endpoint de cancelación (Backend)

### Rutas y seguridad
- Exponer las variantes consistentes con el resto de `backend/main.py`:
  - `POST /sessions/{session_id}/cancel`
  - `POST /v1/sessions/{session_id}/cancel`
  - `POST /api/sessions/{session_id}/cancel`
  - `POST /v1/api/sessions/{session_id}/cancel`
- Proteger con `user: dict = Depends(verify_token)` y resolver propiedad/tenant **exclusivamente desde Azure SQL** usando `spokesperson_store.require_session_access(SQL_CONN_STR, user, session_id)` (sin confiar en `user_id` o `client_id` enviados por el navegador).
- En la transacción SQL, bloquear la fila de sesión con `WITH (UPDLOCK, HOLDLOCK)` filtrando por `id = ? AND user_id = ? AND client_id = ? AND is_deleted = 0`.

### Caso borde obligatorio: sesiones iniciadas desde una cita agendada (`dbo.schedule`)
En [schedule_store.py](../backend/schedule_store.py#L388-L416), cuando una sesión nace desde el calendario:
- `dbo.schedule.session_id` apunta al `id` de la sesión, y
- `dbo.session.idempotency_key` vale `'schedule:' + schedule_id`.

Si una sesión iniciada desde una cita se cancela y **no** se desvincula la cita, la próxima vez que el vocero intente iniciar esa cita pendiente, `start_schedule` le devolverá la sesión ya cancelada y el flujo quedará bloqueado con `409`.

**Acción requerida dentro de la misma transacción de cancelación:**
```sql
-- 1. Cancelar la sesión (liberando idempotency_key si nació de una agenda)
UPDATE dbo.session
SET status = N'cancelled',
    finished_at = SYSUTCDATETIME(),
    updated_at = SYSUTCDATETIME(),
    idempotency_key = CASE
        WHEN idempotency_key LIKE N'schedule:%' THEN NULL
        ELSE idempotency_key
    END
WHERE id = ? AND user_id = ? AND client_id = ? AND is_deleted = 0
  AND status = N'created';

-- 2. Si estaba vinculada a una cita aún en estado 'scheduled', dejarla libre para reintentar
UPDATE dbo.schedule
SET session_id = NULL,
    updated_at = SYSUTCDATETIME()
WHERE session_id = ? AND user_id = ? AND client_id = ?
  AND status = N'scheduled';
```

### Respuesta JSON sugerida
```json
{
  "sessionId": "<session_id>",
  "status": "cancelled",
  "cancelledAt": "2026-12-07T16:30:00Z"
}
```

---

## 6. Reglas para el Frontend (`TechConsentView` y `LiveSessionView`)

1. **Cancelación manual explícita** (botón cancelar, confirmación del modal `CancelExerciseModal` por cambio de pestaña, o `handleDiscard` tras fallo de subida en [LiveSessionView.tsx](../frontend/src/components/spokesperson/LiveSessionView.tsx#L525-L623)):
   - Llamar a `POST /v1/sessions/{sessionId}/cancel` antes de redirigir a `'u2'`.
   - **Nunca** llamar a cancelar si el flujo ya terminó de subir y ya se envió `POST /sessions/{id}/finish` (o si ya se navegó a `u5` / `AnalyzingView`).
2. **Cierre de pestaña o ventana (`pagehide` / `beforeunload`):**
   - **No usar `navigator.sendBeacon`** para este endpoint porque no permite enviar el header `Authorization: Bearer <token>` requerido por `verify_token`.
   - Usar `fetch(url, { method: 'POST', headers: { Authorization: 'Bearer ...', 'Content-Type': 'application/json' }, body: JSON.stringify({ reason: 'window_closed' }), keepalive: true })`.
   - Tratar este envío al cerrar ventana como **best-effort**: si el navegador mata la pestaña antes de completar la solicitud (o hay corte de red/luz), **no necesitas implementar reintentos offline ni jobs propios**.

---

## 7. Cómo convive con el futuro apartado de rescate del Panel Maestro (reconciliación on-demand)

No habrá cron ni job en segundo plano para cerrar sesiones huérfanas. En su lugar, cuando un usuario `master_config` ingrese al futuro apartado de rescate de grabaciones, el backend ejecutará automáticamente una **reconciliación on-demand** con esta lógica:

- **`created` con > 2 horas sin actividad:**
  - Verifica si existe `recordings/{session_id}.webm` con tamaño > 0 en Azure Blob Storage.
  - Si **no existe blob** (p. ej. el `keepalive` al cerrar la pestaña no alcanzó a llegar) → se marca automáticamente como **`cancelled`** (`finished_at = SYSUTCDATETIME()`).
  - Si **sí existe blob válido** (la subida a Blob completó pero falló `POST /finish`) → se marca como **`failed`** con `recording_blob_path` y `is_retryable = 1` para poder re-evaluarla.
- **`analyzing` con > 25 minutos sin reporte:**
  - Si no existe reporte vigente → se marca como **`failed`** (`failure_code = 'worker_timeout'`, `is_retryable = 1`) para rescate.

De este modo, la cancelación desde el frontend resuelve en tiempo real el 95%+ de los casos, y la reconciliación on-demand cubre limpiamente los cierres abruptos sin perder grabaciones reales.

---

## 8. Puntos de integración que no debes romper

- **`GET /sessions/{id}/report`:** devolverá `410` (o error terminal) si `status == 'cancelled'`, `422` si `status == 'failed'` y `409` si está en `created`/`analyzing`.
- **`client_usage.py`:** actualmente agrupa `failed` y `cancelled` juntos; en los pasos siguientes se separará `cancelled` (abandono del vocero) de `failed` (fallo técnico del análisis). Evita cambiar los nombres de estados en SQL para que las métricas sigan consistentes.
- **Contrato congelado hacia el worker:** no modificar `WorkerTriggerPayload` ni `POST /analyze`.

---

## 9. Checklist antes de abrir PR

- [ ] Todos los `UPDATE` a `dbo.session.status` usan exactamente `'cancelled'` (doble `l`).
- [ ] Al cancelar se actualiza `finished_at = SYSUTCDATETIME()` y `updated_at = SYSUTCDATETIME()`.
- [ ] Cancelar una sesión en `analyzing`, `completed` o `failed` devuelve `409 Conflict`.
- [ ] Cancelar dos veces la misma sesión en `cancelled` es idempotente (`200 OK`).
- [ ] Si la sesión estaba ligada a un `dbo.schedule` en `status = 'scheduled'`, se desvincula `session_id = NULL`.
- [ ] No se realiza `DELETE` físico ni `is_deleted = 1`.
- [ ] Pruebas unitarias en `backend/tests/` validan autorización multi-tenant, transiciones válidas/inválidas e idempotencia.
