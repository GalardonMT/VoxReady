# Infraestructura como Código (IaC) — VoxReady en Azure (Bicep)

Esta carpeta contiene las plantillas **Azure Bicep** para aprovisionar desde cero toda la infraestructura cloud de **VoxReady** de forma reproducible, idempotente y sin credenciales en texto plano en el repositorio.

> **Importante:** Las plantillas están pensadas para desplegar un entorno limpio (por ejemplo, en el tenant productivo de **Alloxentric** o un ambiente de *staging*) sin modificar ni sobreescribir el grupo de recursos de desarrollo actual (`rg-voxready-dev`).

---

## Estructura de archivos

```text
infra/azure/
├── main.bicep                     # Orquestador principal (perfiles dev / prod + outputs)
├── modules/
│   ├── core.bicep                 # Log Analytics, ACR, Key Vault (RBAC + Soft Delete 90d), Storage (recordings/reports + CORS + Lifecycle UK GDPR)
│   ├── data.bicep                 # Azure SQL Server (TLS 1.2) + sqldb-voxready + firewall servicios Azure
│   ├── messaging_ai.bicep         # Service Bus (cola analysis-queue + política Send/Listen) + Azure AI Speech S0 (opcional)
│   └── container_apps.bicep       # Container Apps Environment (Consumption/KEDA) + ca-backend-api, ca-analysis-worker, ca-vision-service + job diario UK GDPR
├── parameters.dev.bicepparam      # Perfil desarrollo/piloto (minReplicas=0, SQL S0, SB Basic, Speech desactivado)
├── parameters.prod.bicepparam     # Perfil producción Alloxentric (minReplicas=1 en backend/vision, SQL S1, SB Standard, Speech S0, Job retención UK GDPR)
├── storage-lifecycle-policy.json  # Referencia JSON de las reglas de ciclo de vida UK GDPR (integradas también en core.bicep)
└── README.md                      # Esta guía
```

---

## Diferencias clave entre perfiles (`dev` vs. `prod`)

| Recurso / Parámetro | `parameters.dev.bicepparam` | `parameters.prod.bicepparam` |
| :--- | :--- | :--- |
| **Región sugerida** | `westus` | `uksouth` *(residencia de datos UK GDPR)* |
| **Container Apps Environment** | Standard Consumption *(soporta KEDA)* | Standard Consumption *(soporta KEDA y Jobs)* |
| **Réplicas `ca-backend-api`** | `0` – `2` *(costo mínimo en reposo)* | `1` – `5` *(sin cold starts)* |
| **Réplicas `ca-vision-service`** | `0` – `1` *(ingress externo)* | `1` – `3` *(ingress interno solamente)* |
| **Réplicas `ca-analysis-worker`** | `0` – `1` *(ingress externo)* | `0` – `5` *(ingress interno solamente)* |
| **Azure SQL Database** | `Standard S0` (`10 DTU`) | `Standard S1` (`20 DTU`, sin pausa) |
| **Azure Container Registry** | `Basic` (`10 GiB`) | `Basic` (`10 GiB`) |
| **Azure Service Bus** | `Basic` (`analysis-queue`) | `Standard` (`analysis-queue`, `maxDeliveryCount: 3`) |
| **Azure AI Speech (Fast Transcription)** | Desactivado (`enableAzureSpeech = false`) | **Activado (`S0` Standard)** + variables `ASR_PROVIDER=azure_speech_fast` |
| **Job diario retención UK GDPR** | Desactivado | **Activado (`0 3 * * *` UTC)** ejecutando `python retention_job.py` |

---

## Prerrequisitos

1. [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) con extensión Bicep:
   ```bash
   az bicep install
   az bicep version
   ```
2. Sesión iniciada en la suscripción de destino:
   ```bash
   az login
   az account set --subscription "<SUBSCRIPTION_ID>"
   ```

---

## 1. Validación local (sin tocar Azure)

Compila la plantilla y valida las reglas de linter de Bicep:

```bash
az bicep build --file infra/azure/main.bicep --stdout > /dev/null
az bicep lint --file infra/azure/main.bicep
```

---

## 2. Despliegue en un entorno limpio (*Greenfield*)

### Paso 1: Crear el grupo de recursos y exportar secretos en tu sesión

Nunca escribas contraseñas ni claves dentro de `.bicepparam`. Exponlas como variables de entorno temporales (o inyéctalas desde un pipeline seguro / Key Vault):

```bash
# PowerShell
$env:VOXREADY_SQL_ADMIN_PASSWORD = "<PASSWORD_FUERTE_SQL>"
$env:VOXREADY_GEMINI_API_KEY     = "<GEMINI_PAID_TIER_API_KEY>"
$env:VOXREADY_ENTRA_TENANT_ID    = "<TENANT_ID>"
$env:VOXREADY_ENTRA_SPA_CLIENT_ID = "<SPA_CLIENT_ID>"
$env:VOXREADY_ENTRA_API_AUDIENCE = "<API_AUDIENCE>"
$env:VOXREADY_ENTRA_ISSUER       = "https://<tenant>.ciamlogin.com/<TENANT_ID>/v2.0"
$env:VOXREADY_JWKS_URL           = "https://<tenant>.ciamlogin.com/<TENANT_ID>/discovery/v2.0/keys"

az group create --name rg-voxready-prod --location uksouth
```

### Paso 2: Ajustar parámetros y previsualizar cambios con `what-if`

Antes de ejecutar `what-if`, edita `infra/azure/parameters.prod.bicepparam` con los valores definitivos de tu entorno (`location`, `uniqueSuffix`, `corsAllowedOrigins` y `useBootstrapPlaceholderImages = true` para el primer despliegue con ACR vacío).

> **Importante sobre Azure CLI y `.bicepparam`:** No combines `--template-file` con un archivo `.bicepparam` (ya incluye `using './main.bicep'`), ni pases `--parameters` más de una vez.

```bash
az deployment group what-if \
  --resource-group rg-voxready-prod \
  --parameters infra/azure/parameters.prod.bicepparam
```

> **Nota sobre `uniqueSuffix`:** Ajusta `uniqueSuffix` (2–8 caracteres alfanuméricos) dentro de `parameters.prod.bicepparam` para garantizar nombres globalmente únicos en ACR, Key Vault, Storage, SQL, Service Bus y Speech.  
> **Nota sobre `useBootstrapPlaceholderImages`:** En un despliegue completamente nuevo, el ACR recién creado todavía no contiene imágenes. Con `useBootstrapPlaceholderImages = true` en `parameters.prod.bicepparam`, los 3 Container Apps arrancan inicialmente con `mcr.microsoft.com/k8se/quickstart:latest`; luego se compilan y suben las imágenes reales al ACR (y para despliegues Bicep posteriores se cambia a `false`).

### Paso 3: Ejecutar el despliegue

```bash
az deployment group create \
  --name voxready-prod-init \
  --resource-group rg-voxready-prod \
  --parameters infra/azure/parameters.prod.bicepparam
```

Al terminar, Azure entregará en `outputs` las URLs (`backendUrl`, `workerUrl`, `visionUrl`), el `acrLoginServer`, el `sqlServerFqdn`, el `keyVaultUri` y el `speechEndpoint`.

---

## 3. Pasos posteriores al aprovisionamiento

1. **Subir las imágenes reales al ACR:** configurar los secretos/variables de GitHub Actions (ver [`.github/CICD_GUIDE.md`](../../.github/CICD_GUIDE.md)) apuntando al nuevo `acrLoginServer` y grupo de recursos, y ejecutar `.github/workflows/cd-azure.yml` (`workflow_dispatch`).
2. **Ejecutar migraciones de Azure SQL:** aplicar el esquema inicial y las migraciones idempotentes (`backend/migrations/`, `rubric_migration.py`, `consent_migration.py`, `retention_migration.py`, `deletion_migration.py`, `baseline_migration.py`, `labeling_migration.py`).
3. **Configurar variables del frontend (Vercel / Azure SWA):** actualizar `NEXT_PUBLIC_API_URL` con `<backendUrl>/v1` y las variables `NEXT_PUBLIC_AZURE_*` del tenant productivo.
4. **Habilitar adaptador Azure AI Speech y Job de Service Bus en código:** seguir la guía de transición a producción entregada a Alloxentric para activar `ASR_PROVIDER=azure_speech_fast` y el consumidor Event-Driven de `analysis-queue`.
