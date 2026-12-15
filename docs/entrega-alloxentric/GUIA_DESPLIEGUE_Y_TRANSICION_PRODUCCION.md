# Guía Completa de Despliegue y Transición a Producción — VoxReady

> **Destinatario:** Equipo de Ingeniería / DevOps de **Alloxentric**  
> **Versión de entrega:** `v1.0`  
> **Objetivo:** Entregar el procedimiento completo de extremo a extremo para levantar **VoxReady** desde cero en la suscripción de producción de Alloxentric (Entra External ID, Azure Bicep, Azure SQL, Contenedores Docker, Frontend) y ejecutar las dos transiciones técnicas requeridas para operación comercial (**Azure AI Speech S0** y **Azure Service Bus + ACA Job**).

---

## 1. Arquitectura de Producción

VoxReady se compone de **4 servicios** y **5 recursos Azure principales**:

| Componente | Carpeta | Tecnología | Rol en producción |
| :--- | :--- | :--- | :--- |
| **Frontend Web** | `frontend/` | Next.js 16 (App Router) + React 19 + TS | Portal único para los 3 roles (`Vocero`, `Admin Cliente`, `Configurador Maestro`). Hosting en **Vercel Pro** o **Azure Static Web Apps Standard**. |
| **Backend API** | `backend/` | FastAPI + Python 3.11 + ODBC 18 | Autenticación JWT Entra ID, multi-tenancy, entrevistas en vivo, contrapreguntas IA, generación SAS, reportes y cumplimiento UK GDPR (`ca-backend-api`, puerto `8000`). |
| **Worker Multimodal** | `worker/` | Python 3.11 + FFmpeg + Gemini + ASR | Pipeline asíncrono de análisis acústico, visual (línea base corporal VISUM), Juez LLM de 7 dimensiones y síntesis ejecutiva (`ca-analysis-worker`, puerto `8000`). |
| **Servicio de Visión** | `voxready-vision/` | FastAPI + MediaPipe + OpenCV | Extracción de landmarks faciales/posturales y manos a 2 FPS (`ca-vision-service`, puerto `8000`, ingress interno). |
| **Datos y Mensajería** | `infra/azure/` + `infra/sql/` | Azure SQL, Blob Storage, Key Vault, ACR, Service Bus, AI Speech | Persistencia relacional (`44` tablas), videos/reportes cifrados con ciclo de vida UK GDPR, secretos, imágenes Docker, cola `analysis-queue` y ASR comercial. |

---

## 2. Paso 1 — Configurar Microsoft Entra External ID (CIAM)

VoxReady delega completamente la autenticación a **Microsoft Entra External ID**. En producción `DEV_AUTH` debe permanecer siempre en `false`.

### 2.1 App Registration del Backend API (`api-voxready-backend`)
1. Crear registro de aplicación en el tenant Entra External ID de producción.
2. En **Expose an API**:
   * Configurar Application ID URI: `api://<BACKEND_API_CLIENT_ID>`.
   * Agregar el scope delegado **`access_as_user`** (habilitado para admins y usuarios).
3. En **Token configuration**: asegurar que los tokens de acceso incluyan el claim **`email`** y estén en versión **`2.0`** (`requestedAccessTokenVersion: 2` en el manifest).
4. Anotar:
   * `ENTRA_TENANT_ID` = Directory (tenant) ID (UUID).
   * `ENTRA_API_AUDIENCE` = Application (client) ID de esta API (UUID).
   * `ENTRA_ISSUER` = `https://<subdominio-tenant>.ciamlogin.com/<ENTRA_TENANT_ID>/v2.0` *(verificar el valor exacto en `/.well-known/openid-configuration`)*.
   * `JWKS_URL` = `https://<subdominio-tenant>.ciamlogin.com/<ENTRA_TENANT_ID>/discovery/v2.0/keys`.

### 2.2 App Registration del Frontend SPA (`spa-voxready-frontend`)
1. Crear un segundo registro de aplicación con plataforma **Single-page application (SPA)**.
2. Configurar **Redirect URIs**:
   * `https://<dominio-produccion-frontend>`
   * `https://<dominio-produccion-frontend>/login`
   * `https://<dominio-produccion-frontend>/activate`
3. En **API permissions** → **Add a permission** → **My APIs** → seleccionar `api-voxready-backend` → marcar el scope **`access_as_user`** y otorgar **Admin consent**.
4. Anotar:
   * `ENTRA_SPA_CLIENT_ID` = Application (client) ID de la SPA (UUID).

> **Validación estricta en código (`backend/entra_access.py`):** La API exige RS256, `ver=2.0`, `azp == ENTRA_SPA_CLIENT_ID`, `aud == ENTRA_API_AUDIENCE`, `tid == ENTRA_TENANT_ID`, `scp` conteniendo `access_as_user` y claims `oid`, `sub`, `email`.

---

## 3. Paso 2 — Aprovisionar Infraestructura en Azure con Bicep

Las plantillas en `infra/azure/` despliegan toda la infraestructura productiva en un solo comando (incluyendo **Container Apps Environment Estándar con soporte KEDA**, **Azure SQL S1**, **Service Bus Standard**, **Azure AI Speech S0**, **Storage con CORS + ciclo de vida UK GDPR** y **Job diario de retención**).

### 3.1 Prerrequisitos y variables seguras
```powershell
az login
az account set --subscription "<SUBSCRIPTION_ID_PRODUCCION>"
az bicep install

# Exportar secretos solo en la sesión actual (nunca versionar en .bicepparam)
$env:VOXREADY_SQL_ADMIN_PASSWORD  = "<CONTRASEÑA_FUERTE_SQL>"
$env:VOXREADY_GEMINI_API_KEY      = "<API_KEY_GEMINI_PAID_TIER>"
$env:VOXREADY_ENTRA_TENANT_ID     = "<ENTRA_TENANT_ID>"
$env:VOXREADY_ENTRA_SPA_CLIENT_ID = "<ENTRA_SPA_CLIENT_ID>"
$env:VOXREADY_ENTRA_API_AUDIENCE  = "<ENTRA_API_AUDIENCE>"
$env:VOXREADY_ENTRA_ISSUER        = "https://<subdominio>.ciamlogin.com/<ENTRA_TENANT_ID>/v2.0"
$env:VOXREADY_JWKS_URL            = "https://<subdominio>.ciamlogin.com/<ENTRA_TENANT_ID>/discovery/v2.0/keys"
```

### 3.2 Ajustar `parameters.prod.bicepparam`, validar con `what-if` y desplegar

Antes de ejecutar `what-if`, edita `infra/azure/parameters.prod.bicepparam` y define los valores reales de tu entorno destino:
* `location`: región de destino (`uksouth` o `westeurope` para residencia de datos UK GDPR/UE).
* `uniqueSuffix`: sufijo alfanumérico de 2–8 caracteres para garantizar nombres globalmente únicos en Azure.
* `corsAllowedOrigins`: URL definitiva del frontend (ej. `['https://voxready.alloxentric.com']`).
* `useBootstrapPlaceholderImages`: dejar en `true` en el primer despliegue (mientras el ACR nuevo aún está vacío) y cambiar a `false` después de subir las imágenes reales del Paso 4.

> **Nota Azure CLI:** Cuando se utiliza un archivo `.bicepparam` (que ya declara `using './main.bicep'`), Azure CLI **no acepta** combinar `--template-file` ni repetir `--parameters`.

```powershell
az group create --name rg-voxready-prod --location uksouth

# Validación previa en Azure ARM y previsualización sin aplicar cambios
az deployment group validate `
  --resource-group rg-voxready-prod `
  --parameters infra/azure/parameters.prod.bicepparam

az deployment group what-if `
  --resource-group rg-voxready-prod `
  --parameters infra/azure/parameters.prod.bicepparam

# Ejecución real
az deployment group create `
  --name voxready-prod-init `
  --resource-group rg-voxready-prod `
  --parameters infra/azure/parameters.prod.bicepparam
```

Al finalizar, guarda los `outputs` devueltos por Azure: `backendUrl`, `acrLoginServer`, `sqlServerFqdn`, `storageAccountName`, `keyVaultUri`, `serviceBusNamespace` y `speechEndpoint`.  
*(Verificación previa realizada sobre plantillas: `az bicep build`/`lint` sin advertencias y `az deployment group validate` con estado `Succeeded` contra Azure ARM en ambos perfiles).*

---

## 4. Paso 3 — Inicializar Azure SQL Database (`infra/sql/`)

Ejecutar los scripts autocontenidos e idempotentes en el orden exacto sobre `sqldb-voxready` (habilitar temporalmente la IP de tu estación en el firewall del servidor SQL si ejecutas desde local). Se utiliza `-b` para detener el proceso ante cualquier error y `SQLCMDPASSWORD` para no exponer la contraseña en el historial de consola:

```powershell
$env:SQLCMDPASSWORD = "<CONTRASEÑA_SQL>"
$SqlServer = "<sqlServerFqdn>"

# 1. Crear las 44 tablas activas, PKs, FKs, CHECK e índices
sqlcmd -S $SqlServer -d sqldb-voxready -U voxreadyadmin -N -b -i infra/sql/01_schema_completo.sql
if ($LASTEXITCODE -ne 0) { throw "Error en 01_schema_completo.sql (exit=$LASTEXITCODE)" }

# 2. Poblar rúbrica VISUM inicial (v1.0), 12 descriptores y 16 métricas/umbrales
sqlcmd -S $SqlServer -d sqldb-voxready -U voxreadyadmin -N -b -i infra/sql/02_seed_obligatorio.sql
if ($LASTEXITCODE -ne 0) { throw "Error en 02_seed_obligatorio.sql (exit=$LASTEXITCODE)" }

# 3. Editar primero los 5 valores <REEMPLAZAR_...> en 03_bootstrap_master.sql con el primer Master de Alloxentric
sqlcmd -S $SqlServer -d sqldb-voxready -U voxreadyadmin -N -b -i infra/sql/03_bootstrap_master.sql
if ($LASTEXITCODE -ne 0) { throw "Error en 03_bootstrap_master.sql (exit=$LASTEXITCODE)" }

# 4. (Opcional) Cargar 3 temas maestros globales VISUM (24 preguntas)
sqlcmd -S $SqlServer -d sqldb-voxready -U voxreadyadmin -N -b -i infra/sql/04_seed_catalogo_visum.sql
if ($LASTEXITCODE -ne 0) { throw "Error en 04_seed_catalogo_visum.sql (exit=$LASTEXITCODE)" }

Remove-Item Env:SQLCMDPASSWORD
```

*(Validación previa de sintaxis ejecutada con `SET PARSEONLY ON` contra Azure SQL: `258` lotes T-SQL aprobados sin errores).*

**Verificación obligatoria:**
```sql
SELECT
  (SELECT COUNT(*) FROM sys.tables WHERE SCHEMA_NAME(schema_id) = 'dbo') AS tablas,
  (SELECT COUNT(*) FROM dbo.rubric_version WHERE status = 'published') AS rubricas_publicadas,
  (SELECT COUNT(*) FROM dbo.rubric_metric_definition) AS metricas,
  (SELECT COUNT(*) FROM dbo.app_user WHERE role = 'master_config' AND is_deleted = 0) AS maestros;
-- Esperado: tablas = 44, rubricas_publicadas = 1, metricas = 16, maestros >= 1
```

---

## 5. Paso 4 — Compilar y Desplegar Imágenes Docker al ACR

Desde la raíz de la carpeta `codigo/`:

```powershell
$ACR = "<nombre-acr-sin-azurecr.io>"
$RG  = "rg-voxready-prod"
$TAG = "v1.0.0"

# Compilar las 3 imágenes directamente en Azure Container Registry
az acr build --registry $ACR --image "voxready-backend:$TAG" --image "voxready-backend:latest" ./backend
az acr build --registry $ACR --image "voxready-worker:$TAG"  --image "voxready-worker:latest"  ./worker
az acr build --registry $ACR --image "voxready-vision:$TAG"  --image "voxready-vision:latest"  ./voxready-vision

# Actualizar los 3 Container Apps y el Job diario de retención UK GDPR
az containerapp update -n ca-vision-service  -g $RG --image "$ACR.azurecr.io/voxready-vision:$TAG"
az containerapp update -n ca-analysis-worker -g $RG --image "$ACR.azurecr.io/voxready-worker:$TAG"
az containerapp update -n ca-backend-api     -g $RG --image "$ACR.azurecr.io/voxready-backend:$TAG"
az containerapp job update -n job-voxready-retention -g $RG --image "$ACR.azurecr.io/voxready-backend:$TAG"
```

*(Si Alloxentric importa el código a su propio GitHub, los workflows `.github/workflows/ci.yml` y `cd-azure.yml` automatizan build, tests y despliegue usando OIDC; ver `.github/CICD_GUIDE.md`.)*

---

## 6. Paso 5 — Desplegar el Frontend (`frontend/`)

1. Importar la carpeta `frontend/` en **Vercel Pro** (uso comercial obligatorio; Hobby prohíbe uso comercial) o **Azure Static Web Apps Standard**.
2. Configurar las variables de entorno de **build-time** (cualquier cambio requiere un nuevo build):

| Variable Frontend | Valor en producción |
| :--- | :--- |
| `NEXT_PUBLIC_API_URL` | `https://<fqdn-ca-backend-api>/v1` |
| `NEXT_PUBLIC_AUTH_MODE` | `azure` |
| `NEXT_PUBLIC_DEV_AUTH` | `false` |
| `NEXT_PUBLIC_AZURE_TENANT_ID` | `<ENTRA_TENANT_ID>` |
| `NEXT_PUBLIC_AZURE_CLIENT_ID` | `<ENTRA_SPA_CLIENT_ID>` |
| `NEXT_PUBLIC_AZURE_AUTHORITY` | `https://<subdominio>.ciamlogin.com/<ENTRA_TENANT_ID>` |
| `NEXT_PUBLIC_AZURE_REDIRECT_URI` | `https://<dominio-produccion-frontend>` |
| `NEXT_PUBLIC_AZURE_API_SCOPE` | `api://<ENTRA_API_AUDIENCE>/access_as_user` |
| `NEXT_PUBLIC_INVITATION_BASE_URL` | `https://<dominio-produccion-frontend>` |
| `NEXT_PUBLIC_LABELING_UI_ENABLED` | `true` |

3. Verificar que `https://<dominio-produccion-frontend>` coincida exactamente con:
   * `CORS_ORIGINS` en `ca-backend-api`.
   * Las reglas CORS del Blob Service en la Storage Account (configuradas por `core.bicep`).
   * Las *Redirect URIs* en Entra External ID.

---

## 7. Paso 6 — Matriz de Variables de Entorno Críticas (Backend & Worker)

> **Regla de seguridad:** Nunca compartir claves de desarrollo. Emitir claves propias en la suscripción de Alloxentric y contratar **Google Gemini Paid Tier** (el nivel gratuito no garantiza privacidad empresarial de datos).

| Variable | Servicio(s) | Valor / Secreto en Producción |
| :--- | :--- | :--- |
| `ENVIRONMENT` | Backend, Job Retención | `production` |
| `DEV_AUTH` | Backend | **`false`** *(obligatorio)* |
| `RATE_LIMIT_ENABLED` | Backend | **`true`** *(20/min IA, 30/min escritura, 120/min lectura)* |
| `SQL_CONNECTION_STRING` | Backend, Worker, Job | Secreto `sql-conn` (`ODBC Driver 18`, `Encrypt=yes`) |
| `STORAGE_CONNECTION_STRING` | Backend, Worker, Job | Secreto `storage-conn` |
| `STORAGE_CONTAINER_NAME` | Backend, Worker, Job | `recordings` |
| `SERVICE_BUS_CONNECTION_STRING` | Backend, Worker | Secreto `sb-conn` (`VoxReadyAppPolicy`, Send/Listen) |
| `SERVICE_BUS_QUEUE_NAME` | Backend, Worker | `analysis-queue` |
| `WORKER_INTERNAL_URL` | Backend | `https://<fqdn-ca-analysis-worker>` *(solo mientras opere por HTTP)* |
| `VISION_SERVICE_URL` | Worker | `https://<fqdn-ca-vision-service>` |
| `CORS_ORIGINS` | Backend | `https://<dominio-produccion-frontend>` |
| `GEMINI_API_KEY` | Backend, Worker | Secreto `gemini-key` (**Paid Tier obligatorio**) |
| `GEMINI_OPENAI_BASE_URL` | Backend, Worker | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| `GEMINI_FAST_MODEL` / `GEMINI_JUDGE_MODEL` / `GEMINI_FOLLOWUP_MODEL` | Backend, Worker | `gemini-2.5-flash` *(o `gemini-3.5-flash-lite` según tier contratado)* |
| `VOXREADY_ENTRA_IDENTITY_ENABLED` | Backend | `true` |
| `VOXREADY_PENDING_ACCESS_ENABLED` | Backend | `true` |
| `VOXREADY_MASTER_ACCESS_ENABLED` | Backend | `true` |
| `ENTRA_TENANT_ID` / `ENTRA_SPA_CLIENT_ID` / `ENTRA_API_AUDIENCE` / `ENTRA_ISSUER` / `JWKS_URL` | Backend | Valores del Paso 1 (`JWT_ISSUER` y `JWT_AUDIENCE` con los mismos valores) |
| `ASR_PROVIDER` | Backend, Worker | `azure_speech_fast` *(tras aplicar Paso 7A)* |
| `AZURE_SPEECH_ENDPOINT` / `AZURE_SPEECH_KEY` / `AZURE_SPEECH_LOCALE` | Backend, Worker | Endpoint y secreto `azure-speech-key` de `sp-voxready-prod-*` (`es-CL` / locale destino) |

---

## 8. Paso 7 — Transición Obligatoria para Operación Comercial (Código Acotado)

Durante la fase MVP se operó a costo \$0 en reposo usando el endpoint trial de NVIDIA Parakeet (`build.nvidia.com`) y despacho HTTP interno hacia el worker. **Antes de habilitar clientes comerciales reales**, completar estos **dos ajustes acotados en Python** *(el recurso de Azure AI Speech `S0` y el entorno KEDA + cola `analysis-queue` ya quedan aprovisionados por `infra/azure/main.bicep`)*:

### 8.1 Parte A — Migrar ASR de NVIDIA Parakeet a Azure AI Speech `S0` (Fast Transcription)

* **Por qué es obligatorio:** Los términos de prueba de `build.nvidia.com` prohíben uso comercial, envío de datos biométricos/personales (UK GDPR) y tienen *rate limits* sin SLA.
* **Endpoint y solicitud HTTP (`httpx` ya está en `backend/requirements.txt` y `worker/requirements.txt`):**
  * **URL:** `POST {AZURE_SPEECH_ENDPOINT}/speechtotext/transcriptions:transcribe?api-version=2025-10-15`
  * **Header:** `Ocp-Apim-Subscription-Key: {AZURE_SPEECH_KEY}`
  * **Cuerpo `multipart/form-data`:**
    * `audio`: archivo WAV PCM 16 kHz mono (generado por `ffmpeg`, que **debe conservarse** para el cálculo local de energía RMS / `phonation_ratio` y pausas > 1.5 s).
    * `definition` (JSON):
      ```json
      {
        "locales": ["es-CL"],
        "profanityFilterMode": "None"
      }
      ```
* **Reglas críticas del mapeo de respuesta (no omitir):**
  1. **NO activar `enhancedMode`:** devuelve `confidence = 0` por palabra, degradando `score_diccion` y disparando falsas alertas `low_confidence` en `worker/services/labeling_runtime.py` (`_word_confidence`).
  2. Mantener `"profanityFilterMode": "None"` para evitar enmascarar términos con `***` y alterar la detección de líneas rojas.
  3. Recorrer `response.json().get("phrases", [])`:
     * **Texto completo:** concatenar `phrase.get("text", "")` (o `combinedPhrases[0]["text"]`). Si `phrases` llega vacío (turno mudo), retornar texto vacío `""` y `words = []` sin lanzar excepción.
     * **Confianza por frase:** `phrase_conf = max(0.0, min(1.0, float(phrase.get("confidence", 0.9))))` *(siempre acotada en `[0.0, 1.0]`, nunca `None` ni `0.0` artificial)*.
     * **Palabras normalizadas (`words[]`):** para cada `w` en `phrase.get("words", [])`:
       * `cleaned = w["text"].strip(string.punctuation).lower()` *(obligatorio para preservar el conteo de `MULETILLAS_TARGET` en `worker/core/audio_analyzer.py`)*. Descartar si queda vacío.
       * `start = round(w["offsetMilliseconds"] / 1000.0, 3)`
       * `end = round((w["offsetMilliseconds"] + w["durationMilliseconds"]) / 1000.0, 3)`
       * `confidence = phrase_conf`
  4. **Reintentos:** aplicar *exponential backoff* (máximo 2 reintentos) solo ante `HTTP 429`, `5xx` o timeouts de red (`AZURE_SPEECH_TIMEOUT_SEC = 25.0`).
* **Puntos exactos de código a modificar:**
  1. **`backend/interview_live/config.py` (`InterviewLiveSettings` + `get_settings`)**: agregar los campos `asr_provider` (`ASR_PROVIDER`), `azure_speech_endpoint` (`AZURE_SPEECH_ENDPOINT`), `azure_speech_key` (`AZURE_SPEECH_KEY`), `azure_speech_locale` (`AZURE_SPEECH_LOCALE`, default `es-CL`), `azure_speech_api_version` (`2025-10-15`) y `azure_speech_timeout_sec` (`25.0`).
  2. **`backend/interview_live/audio_background.py` (`transcribe_wav_with_parakeet`, líneas ~145–206)**: extraer una función enrutadora `transcribe_turn_wav(wav_path, settings)` que invoque a `AzureFastTranscriptionProvider` cuando `settings.asr_provider == "azure_speech_fast"` y conserve exactamente la tupla de retorno `(transcript: str, words: list[dict], elapsed_ms: int)`.
  3. **`worker/core/audio_analyzer.py` (`AudioAnalyzer.__init__` y `_transcribir_con_riva`, líneas ~100–270)**: leer `ASR_PROVIDER` y las credenciales `AZURE_SPEECH_*`, agregar método `is_configured() -> bool` y método `_transcribir_con_azure_speech(audio_path) -> {"transcript": str, "words": list[dict]}` con la misma normalización por palabra.
  4. **`worker/core/pipeline_orchestrator.py` (líneas ~744–758 y ~840–845)**: reemplazar las validaciones explícitas `if not riva_key:` (tanto en fallback por turnos como en modo legacy monolítico) por `if not audio_analyzer.is_configured():`.
* **Validación y limpieza posterior:**
  * Probar con 3–5 audios reales en español con muletillas (*"eh"*, *"em"*, *"o sea"*, *"este"*) y pausas > 1.5 s verificando `score_diccion > 0`, ausencia de falsos `low_confidence` en `labeling_runtime.py` y conteo consistente de muletillas/pausas.
  * Una vez validado, eliminar `nvidia-riva-client` de `backend/requirements.txt` y `worker/requirements.txt` y retirar las variables `NVIDIA_*` *(confirmando que `GEMINI_API_KEY` esté siempre activa para evitar el fallback LLM heredado en `worker/worker.py`)*.

### 8.2 Parte B — Activar Azure Service Bus (`analysis-queue`) + ACA Job Event-Driven

* **Por qué es obligatorio:** En el entorno actual el worker corre con HTTP + `BackgroundTasks`, lo que expone a cortes por *cooldown* en entrevistas largas (10–15 min) y pérdida de trabajos ante reinicios o talleres simultáneos.
* **Lo que ya existe listo en el código y Bicep:**
  * `azure-servicebus==7.12.3` ya está instalado en `backend/requirements.txt` y `worker/requirements.txt`.
  * `infra/azure/modules/container_apps.bicep` ya despliega un **Container Apps Environment Estándar (Consumption)** compatible con **KEDA** y la cola `analysis-queue` (`maxDeliveryCount: 3`, Dead-Letter Queue).
  * `worker/worker.py` **ya contiene** `process_message(body)` (líneas 482–504) conectado al pipeline canónico `process_session_pipeline(...)` y `AutoLockRenewer`.
* **Esquema JSON exacto del mensaje (`SESSION_RECORDING_COMPLETED`, ya generado en `backend/main.py` líneas 1484–1500):**
  ```json
  {
    "event_type": "SESSION_RECORDING_COMPLETED",
    "timestamp": "2026-12-15T12:00:00+00:00",
    "payload": {
      "session_id": "<uuid-sesion>",
      "job_id": "<uuid-job>",
      "rubric_version_id": "<uuid-rubrica>",
      "user_id": "<uuid-vocero>",
      "scenario_id": "<uuid-escenario>",
      "tenant_id": "<uuid-empresa>",
      "media": {
        "video_blob_name": "recordings/<id>.webm",
        "storage_container": "recordings"
      },
      "turns": []
    }
  }
  ```
* **4 cambios exactos a realizar:**
  1. **`backend/main.py` (`finalize_session`, líneas ~1469–1508):** cuando `ANALYSIS_DISPATCH_MODE=service_bus`, publicar el evento `SESSION_RECORDING_COMPLETED` directamente en `analysis-queue` como camino principal (sin depender primero del HTTP al worker) y lanzar `HTTPException(503)` si el envío a Service Bus falla *(no devolver `202` silenciosamente)*.
  2. **`worker/worker.py` (líneas ~507–533):** agregar un modo `run_once()` (ej. activado con `WORKER_RUN_MODE=job`) que reciba **1 mensaje** (`max_message_count=1, max_wait_time=15`) con `AutoLockRenewer(max_lock_renewal_duration=900)`:
     * En éxito: `receiver.complete_message(msg)` y terminar proceso con `exit 0`.
     * En error permanente (`ValueError`, blob inexistente `404`, audio vacío sin voz): `receiver.dead_letter_message(msg, reason=...)` para evitar 3 reintentos inútiles y marcar sesión en `failed`.
     * En error transitorio (SQL timeout, HTTP 429/5xx): `receiver.abandon_message(msg)` para que Service Bus reintente hasta `maxDeliveryCount = 3`.
  3. **Definir el Container Apps Job por eventos (`job-analysis-worker`) en Bicep (`infra/azure/modules/container_apps.bicep`):**
     ```bicep
     resource analysisWorkerJob 'Microsoft.App/jobs@2024-03-01' = {
       name: 'job-analysis-worker'
       location: location
       properties: {
         environmentId: containerAppsEnv.id
         workloadProfileName: 'Consumption'
         configuration: {
           triggerType: 'Event'
           replicaTimeout: 900
           replicaRetryLimit: 1
           eventTriggerConfig: {
             parallelism: 1
             replicaCompletionCount: 1
             scale: {
               minExecutions: 0
               maxExecutions: 10
               pollingInterval: 10
               rules: [
                 {
                   name: 'sb-analysis-queue'
                   type: 'azure-servicebus'
                   metadata: {
                     queueName: analysisQueueName
                     messageCount: '1'
                   }
                   auth: [{ secretRef: 'sb-conn', triggerParameter: 'connection' }]
                 }
               ]
             }
           }
           secrets: [/* acr-pwd, sql-conn, storage-conn, sb-conn, gemini-key, azure-speech-key */]
         }
         template: {
           containers: [{
             name: 'analysis-worker-job'
             image: workerImage
             command: ['python', 'worker.py']
             env: [/* mismas variables que ca-analysis-worker + WORKER_RUN_MODE=job */]
             resources: { cpu: json('1.0'), memory: '2Gi' }
           }]
         }
       }
     }
     ```
  4. **Atención crítica — preservar `POST /analyze-baseline` (calibración corporal de 20 s):** la calibración de línea base corporal invoca `POST {WORKER_INTERNAL_URL}/analyze-baseline` de forma síncrona por HTTP desde el backend. Al migrar el análisis de entrevistas completas al ACA Job `job-analysis-worker`, **mantener `ca-analysis-worker` (HTTP interno, `minReplicas: 0`)** únicamente para atender `/analyze-baseline` (o mover ese endpoint al servicio HTTP de visión).

---

## 9. Paso 8 — Verificación Post-Despliegue (Smoke Test)

Antes de abrir acceso a usuarios finales, confirmar estos 8 puntos:

1. `GET https://<backendUrl>/health` responde `200 OK` (y `GET /docs` deshabilitado si `ENABLE_API_DOCS=false`).
2. Ingreso del primer **Configurador Maestro** por Microsoft Entra ID → carga `/master` sin errores.
3. En `/master`: crear una empresa piloto, verificar que aparece la rúbrica `v1.0` publicada y las 16 métricas, y emitir invitación para un **Admin Cliente**.
4. Activar la invitación del **Admin Cliente** → crear/asignar un escenario y un **Vocero**.
5. Ingreso como **Vocero**: abrir un escenario → aceptar consentimiento técnico → completar **Calibración de Línea Base** (verificando exclusión opcional de zonas) → completar 1 entrevista corta.
6. Confirmar que el informe final se genera en `< 2 min`, muestra la pestaña **`Desglose de la Rúbrica`** con los pesos reales y permite **Descargar PDF** y reproducir el video.
7. Probar botón **Atrás** del navegador en los 3 roles: retrocede dentro de la app sin volver al login expirado de Microsoft.
8. Confirmar aislamiento: crear una segunda empresa y verificar que un usuario de Empresa A recibe `403/404` al consultar recursos de Empresa B.

---

## Apéndice Imprescindible: Costos, Rúbrica/IA y Cumplimiento UK GDPR

### A. Referencia Rápida de Costos Cloud en Producción (Pay-As-You-Go, USD sin IVA)

| Concepto | Configuración sugerida | Costo fijo mensual | Costo variable (entrevista 10 min) |
| :--- | :--- | :---: | :---: |
| **Azure AI Speech (`S0`)** | Fast Transcription (`\$0.36/h`) | \$0.00 | ~\$0.060 |
| **Google Gemini Paid Tier** | `gemini-3.5-flash-lite` / `2.5-flash` | \$0.00 | ~\$0.021 |
| **Container Apps** | Backend (`minReplicas: 1`), Vision (`1`), Worker Job (`0`) | ~\$18 – \$35 *(o \$0 si `minReplicas: 0`)* | ~\$0.005 |
| **Azure SQL Database** | `Standard S0` (10 DTU) / `S1` (20 DTU) | \$14.72 (`S0`) / \$29.43 (`S1`) | \$0.00 |
| **ACR + Service Bus + Storage + KV** | ACR `Basic` (\$5) + SB `Basic` (\$0) / `Standard` (\$10) + Blob Hot | \$5.10 – \$15.10 | ~\$0.001 |
| **Hosting Frontend** | Vercel Pro (\$20/asiento) o Azure SWA Standard (\$9) | \$9.00 – \$20.00 | \$0.00 |
| **Estimación total orientativa** | **50 entrevistas/mes → 300 entrevistas/mes** | **~\$44–\$105/mes (50)** · **~\$68–\$130/mes (300)** | **~\$0.087 / entrevista** |

*(En `uksouth`/`westeurope` considerar +5% a +15% sobre cómputo/SQL. A mayor concurrencia en talleres masivos, escalar primero Azure SQL a `S1`/`S2` y `maxReplicas` del worker).*

### B. Fórmula Oficial de Evaluación VISUM y Mapa de Prompts IA

El puntaje global (`0–100`) pondera las 4 áreas configurables en el Editor de Rúbrica (base `v1.0`: **30% Expresión No Verbal · 20% Tono y Prosodia · 35% Coherencia/Mensajes · 15% Empatía y Crisis**):
* **Expresión No Verbal:** `40%` contacto visual + `35%` postura personal vs. línea base (cabeza 35%, hombros 30%, torso 20%, estabilidad 15%, renormalizados ante zonas excluidas) + `25%` manos/gestos (`50` neutro si manos se excluyó). *(En modo estándar sin calibración: `40%` mirada + `30%` postura estándar + `30%` gestos).*
* **Tono y Prosodia:** `40%` ritmo WPM + `35%` fluidez neta (muletillas y pausas vs. franquicias de la rúbrica) + `25%` dicción fonética ASR.
* **Coherencia / Mensajes:** promedio ponderado de 7 dimensiones del Juez LLM (escala VISUM 1–5 → 0–100: pertinencia 25%, mensajes clave 25%, técnicas de control 15%, consistencia 15%, asertividad 10%, síntesis 5%, claridad 5%), con tope determinista (`content.red_line_cap`) si existe infracción de línea roja.
* **Empatía y Crisis:** `60%` reconocimiento verbal de afectados (Juez LLM) + `40%` expresión no verbal.

**Ubicación exacta de los prompts en el código:**
* Contrapreguntas en vivo: `backend/interview_live/followup_engine.py`
* Generación de preguntas IA por tema: `backend/main.py` (`generate_ai_questions`)
* Juez de Crisis (7 dimensiones + línea roja + impacto por turno): `worker/core/llm_judge.py`
* Síntesis ejecutiva y recomendaciones pedagógicas VISUM: `worker/core/report_builder.py`

### C. Controles Implementados de Cumplimiento UK GDPR y Multi-Tenancy
* **Aislamiento multiempresa (Multi-Tenant):** Toda consulta SQL en `backend/` resuelve `client_id` y `role` exclusivamente desde `dbo.app_user` vía el token Entra verificado en servidor (nunca desde el frontend), aplicando filtros estrictos `client_id = ?` y `user_id = ?` en sesiones, informes, SAS de video y analítica.
* **Consentimiento versionado:** Registro obligatorio en `dbo.consent` antes de habilitar cámara/micrófono y grabación.
* **Biometría efímera en Línea Base Corporal:** El video corto de calibración (`baseline-clips/`) se analiza en el worker y se **elimina inmediatamente de Blob Storage** conservando solo métricas numéricas de postura; el job diario barre cualquier clip huérfano > 24 h.
* **Retención automática y ciclo de vida:** Políticas configurables por empresa (`dbo.retention_policy`), job diario `backend/retention_job.py` (`job-voxready-retention`) que purga grabaciones vencidas conservando informes anonimizados/métricas, más red de seguridad nativa en Azure Storage (`370` días blobs / `30` días versiones).
* **Derecho al olvido / Solicitud de borrado:** Flujo auditable en `dbo.deletion_request` y `dbo.audit_event`: el vocero solicita eliminación desde **Privacidad** y el **Configurador Maestro** aprueba o rechaza desde su panel.
* **Endurecimiento HTTP y UUIDs:** Rate limiting por categoría, límite de cuerpo JSON (`1 MiB`), cabeceras de seguridad (`HSTS`, `nosniff`, `X-Frame-Options`) y normalización global de UUIDs en minúsculas (`backend/sql_ids.py`).
