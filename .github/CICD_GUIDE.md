# Guía de Uso · Pipelines CI/CD de VoxReady (GitHub Actions)

Este repositorio cuenta con dos workflows automatizados en `.github/workflows/`:

1. **`ci.yml` (`CI · Validación de VoxReady`)** — Integración Continua: valida código, tests y compilación en cada Pull Request y `push` a `main`. **No requiere credenciales de Azure.**
2. **`cd-azure.yml` (`CD · Despliegue Manual a Azure Container Apps`)** — Despliegue Continuo controlado por disparo manual (`workflow_dispatch`) para `backend`, `worker` y `vision`. *(El frontend se despliega automáticamente vía Vercel al hacer merge a `main`.)*

---

## 1. Uso diario para el equipo (CI en Pull Requests)

### Qué pasa al abrir o actualizar un PR hacia `main`
GitHub Actions ejecuta automáticamente **4 checks en paralelo**:

| Check | Qué valida | Fallos típicos que detecta |
|---|---|---|
| **Backend (Docker + pytest)** | Compila `backend/Dockerfile` (`target: test`) y corre 18 suites unitarias/contratos (incluidos guardrails de UUIDs y `HRD-1`). | Olvidar agregar un archivo nuevo al `COPY` de `backend/Dockerfile`, llamar a `pyodbc.connect()` directo fuera de `sql_ids.py`, romper UK GDPR o etiquetado. |
| **Worker (Python 3.11 + pytest)** | Verifica sintaxis (`py_compile`) y corre `worker/tests`. | Errores en scoring, narrativa, extracción de tiempos o `labeling_runtime`. |
| **Vision (sintaxis y tests)** | Verifica sintaxis de `voxready-vision/` y corre `tests/test_*.py` si existen. | Errores de sintaxis o imports rotos en visión. |
| **Frontend (TypeScript + tests + Next.js build)** | Corre `npm ci`, `npx tsc --noEmit`, las suites `node --test` y `npm run build`. | Errores de tipos TypeScript, pruebas de UI/servicios rotas o fallos de compilación que romperían Vercel. |

### Cómo revisar un fallo
1. En el Pull Request, baja hasta la caja de **Checks** y haz clic en **Details** junto al check en rojo.
2. Si subes un nuevo commit a tu rama para corregirlo, GitHub cancela automáticamente la corrida anterior y ejecuta una nueva.
3. Antes de subir un commit, puedes correr los mismos comandos en tu PC (ver sección 4).

### Recomendado: activar Branch Protection en `main`
En GitHub → **Settings → Branches → Add branch protection rule** para `main`:
1. Marca **Require a pull request before merging**.
2. Marca **Require status checks to pass before merging** y selecciona:
   - `Backend (Docker + pytest)`
   - `Worker (Python 3.11 + pytest)`
   - `Vision (sintaxis y tests)`
   - `Frontend (TypeScript + tests + Next.js build)`

---

## 2. Despliegue manual a Azure (`cd-azure.yml`)

> Requiere haber configurado previamente los 3 secretos OIDC de Azure (ver sección 3).

### Paso a paso desde GitHub
1. Ir a la pestaña **Actions** del repositorio.
2. Seleccionar **CD · Despliegue Manual a Azure Container Apps** en el menú izquierdo.
3. Hacer clic en **Run workflow**:
   - **Use workflow from:** elegir `main` (recomendado).
   - **Servicio a construir y desplegar:** elegir `backend`, `worker`, `vision` o `all`.
   - **Etiqueta opcional:** dejar **vacío** para generar automáticamente una etiqueta inmutable `sha-<7chars>` (recomendado para evitar problemas de caché en Azure Container Apps Express).
4. Al terminar de actualizar `backend` o `vision`, el workflow ejecuta automáticamente un *smoke check* contra `/health`.

> **Migraciones SQL:** El despliegue de contenedores **no** ejecuta migraciones destructivas ni automáticas. Si un cambio incluye cambios de esquema SQL, ejecutar primero `docker compose --profile maintenance run --rm init` (o `prepare_azure_database.py`).

---

## 3. Configuración única de Azure OIDC (para el equipo o traspaso a Alloxentric)

El workflow `cd-azure.yml` está 100% parametrizado: para usarlo en el entorno actual (`rg-voxready-dev`) o en el tenant productivo de **Alloxentric**, no hace falta editar el YAML — basta cargar **3 Secrets** y (si cambian los nombres) **5 Variables** en GitHub.

### A. Crear identidad federada (OIDC) en Azure (sin contraseñas que expiren)
```bash
# Reemplazar <ORG>/<REPO>, <SUBSCRIPTION_ID>, <RESOURCE_GROUP> y <ACR_NAME>
APP_ID=$(az ad app create --display-name "github-voxready-cd" --query appId -o tsv)
SP_ID=$(az ad sp create --id "$APP_ID" --query id -o tsv)

# Credencial federada para la rama main
az ad app federated-credential create --id "$APP_ID" --parameters '{
  "name": "github-main",
  "issuer": "https://token.actions.githubusercontent.com",
  "subject": "repo:<ORG>/<REPO>:ref:refs/heads/main",
  "audiences": ["api://AzureADTokenExchange"]
}'

# Permisos mínimos: AcrPush en el ACR + Contributor en el Resource Group
az role assignment create --assignee-object-id "$SP_ID" --assignee-principal-type ServicePrincipal \
  --role AcrPush \
  --scope "/subscriptions/<SUBSCRIPTION_ID>/resourceGroups/<RESOURCE_GROUP>/providers/Microsoft.ContainerRegistry/registries/<ACR_NAME>"

az role assignment create --assignee-object-id "$SP_ID" --assignee-principal-type ServicePrincipal \
  --role Contributor \
  --scope "/subscriptions/<SUBSCRIPTION_ID>/resourceGroups/<RESOURCE_GROUP>"
```

### B. Cargar Secrets y Variables en GitHub
Ir a **Settings → Secrets and variables → Actions**:

**Secrets (obligatorios para CD):**
- `AZURE_CLIENT_ID`: el `APP_ID` generado arriba.
- `AZURE_TENANT_ID`: ID del tenant de Azure (`az account show --query tenantId -o tsv`).
- `AZURE_SUBSCRIPTION_ID`: ID de la suscripción (`az account show --query id -o tsv`).

**Variables (opcionales; si se omiten, usa los valores del entorno actual):**
| Variable | Valor por defecto actual |
|---|---|
| `ACR_NAME` | `crvoxreadyst` |
| `AZURE_RESOURCE_GROUP` | `rg-voxready-dev` |
| `ACA_BACKEND_NAME` | `ca-backend-api` |
| `ACA_WORKER_NAME` | `ca-analysis-worker` |
| `ACA_VISION_NAME` | `ca-vision-service` |

### C. Cómo activar despliegue automático en `main` (opcional para producción)
Por seguridad, `cd-azure.yml` viene solo con disparo manual (`workflow_dispatch`). Cuando Alloxentric quiera desplegar automáticamente en cada merge a `main`, solo debe agregar `push: { branches: [main] }` en el bloque `on:` del archivo `.github/workflows/cd-azure.yml`.

---

## 4. Comandos equivalentes para probar en local antes de subir un PR

```powershell
# 1. Backend (en Docker, igual que en GitHub Actions)
docker compose --profile test run --rm -T --build -e SQL_CONNECTION_STRING="" test-api python -m pytest tests/test_uuid_canonicalization.py tests/test_http_hardening.py tests/test_session_consent.py -q

# 2. Worker
$env:PYTHONPATH="worker"; python -m pytest worker/tests -q

# 3. Frontend (tipos + pruebas + build Next.js)
cd frontend
npx tsc --noEmit
npm run test:routes
npm run test:rubric
npm run test:client-admin
npm run test:client-scenarios
npm run test:labeling
npm run build
```
