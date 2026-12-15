# VoxReady — Plataforma Multimodal de Entrenamiento en Vocería de Crisis

**VoxReady** es una plataforma B2B multiempresa de simulación y entrenamiento para voceros de crisis basada en la metodología **VISUM**. Evalúa el desempeño del vocero en cuatro ejes ponderables (**Expresión No Verbal**, **Tono y Prosodia**, **Coherencia / Mensajes** y **Empatía y Crisis**), combinando visión computacional con calibración de línea base corporal, análisis acústico/prosódico y evaluación estratégica con IA generativa (Google Gemini).

> **Despliegue en producción:** Consulta la guía paso a paso en [docs/entrega-alloxentric/GUIA_DESPLIEGUE_Y_TRANSICION_PRODUCCION.md](docs/entrega-alloxentric/GUIA_DESPLIEGUE_Y_TRANSICION_PRODUCCION.md).

---

## Arquitectura del Repositorio

```text
voxready/
├── frontend/                  # Aplicación Web SPA (Next.js 16 + React 19 + TypeScript)
├── backend/                   # API REST FastAPI (Auth Entra ID, sesiones en vivo, reportes, UK GDPR)
├── worker/                    # Procesador multimodal asíncrono (FFmpeg, audio, visión, Juez LLM y síntesis)
├── voxready-vision/           # Microservicio de visión computacional (MediaPipe Pose/Face/Hands a 2 FPS)
├── infra/
│   ├── azure/                 # Infraestructura como Código en Azure Bicep (perfiles dev y prod)
│   └── sql/                   # Scripts SQL autocontenidos e idempotentes (01 esquema -> 04 catálogo)
├── docs/
│   └── entrega-alloxentric/   # Guía completa de despliegue y transición a producción
├── .github/workflows/         # Pipelines CI (tests + build + Bicep lint) y CD (Azure ACR/ACA)
├── docker-compose.yml         # Entorno local Docker Compose
├── .env.example               # Plantilla de variables de entorno (sin secretos reales)
└── README.md                  # Este documento
```

---

## Roles y Funcionalidades Principales

1. **Vocero (`/spokesperson`):**
   - Catálogo de escenarios de crisis asignados a su empresa y agenda de prácticas.
   - Verificación técnica de cámara/micrófono, consentimiento informado UK GDPR y **calibración de línea base corporal** (con exclusión opcional por zona: cabeza, hombros/torso o manos).
   - Entrevista interactiva en vivo con contrapreguntas dinámicas generadas por IA (Gemini) y subida directa a Blob Storage vía SAS prefirmado.
   - Informe final VISUM con **Síntesis Ejecutiva**, **`Desglose de la Rúbrica`** (fórmula y aportes exactos por área), **Métricas de Laboratorio**, **Criterios del Juez**, **Transcripción por turno**, reproducción de grabación y **descarga en PDF**.
   - Vista de **Privacidad** para consultar la política de retención y solicitar borrado de grabaciones/cuenta.
2. **Administrador de Cliente (`/admin`):**
   - Gestión de voceros (invitaciones Entra ID, estado de cuenta) y escenarios de su empresa.
   - Panel de actividad/uso y detalle individual por vocero (`/admin/voceros/detalle`) con historial paginado y descarga de informes PDF.
   - Configuración de política de retención de grabaciones para su organización.
3. **Configurador Maestro (`/master`):**
   - Gestión global de empresas, usuarios e invitaciones de administradores/maestros.
   - Catálogo global de temas maestros, mensajes clave, líneas rojas, preguntas y microlecciones.
   - **Editor de Rúbrica y 16 Métricas** con versionado y publicación transaccional.
   - **Cola de Etiquetado y Calibración** (acuerdo IA–humano) y **bandeja de solicitudes de borrado UK GDPR**.

---

## Componentes Técnicos

| Servicio | Carpeta | Puerto | Responsabilidad |
| :--- | :--- | :---: | :--- |
| **Frontend** | `frontend/` | `3000` | Interfaz web Next.js 16 con autenticación Microsoft Entra External ID (MSAL). |
| **Backend API** | `backend/` | `8000` | Validación JWT Entra (`RS256`), aislamiento multiempresa, entrevistas en vivo, generación de SAS, rate limiting/endurecimiento HTTP y `retention_job.py` (UK GDPR). |
| **Worker** | `worker/` | `8000` | Análisis acústico (WPM, fluidez, muletillas, pausas, dicción), comparación contra línea base corporal, Juez LLM de 7 dimensiones y síntesis VISUM. |
| **Vision** | `voxready-vision/` | `8000` | Procesamiento de fotogramas a 2 FPS con MediaPipe (`FaceLandmarker` + `PoseLandmarker` + `HandLandmarker`). |

---

## Inicio Rápido Local (Desarrollo)

1. Copiar `.env.example` a `.env` en la raíz y completar las credenciales de desarrollo.
2. Levantar servicios con Docker:
   ```powershell
   docker compose up --build
   ```
   O en Windows con el helper del proyecto:
   ```powershell
   .\docker.ps1 up
   ```
3. Para ejecutar pruebas unitarias:
   - **Frontend:** `cd frontend && npm ci && npx tsc --noEmit && npm run build`
   - **Backend:** `docker build --target test -t voxready-backend:test ./backend && docker run --rm -e ENVIRONMENT=development -e DEV_AUTH=true -e SQL_CONNECTION_STRING="" voxready-backend:test python -m pytest tests/test_uuid_canonicalization.py tests/test_http_hardening.py tests/test_client_usage.py tests/test_report_pdf.py -q`
   - **Worker:** `PYTHONPATH=worker python -m pytest worker/tests -q`
   - **IaC Bicep:** `az bicep build --file infra/azure/main.bicep --stdout > /dev/null && az bicep lint --file infra/azure/main.bicep`

---

## Infraestructura, Base de Datos y Paso a Producción

* **Infraestructura Azure (Bicep):** ver [infra/azure/README.md](infra/azure/README.md) (`main.bicep` + `parameters.prod.bicepparam`).
* **Scripts SQL autocontenidos:** ver [infra/sql/README.md](infra/sql/README.md) (`01_schema_completo.sql` → `02_seed_obligatorio.sql` → `03_bootstrap_master.sql`).
* **Guía integral de despliegue y transición comercial (Entra ID, Azure AI Speech S0, Service Bus, costos y UK GDPR):** ver [docs/entrega-alloxentric/GUIA_DESPLIEGUE_Y_TRANSICION_PRODUCCION.md](docs/entrega-alloxentric/GUIA_DESPLIEGUE_Y_TRANSICION_PRODUCCION.md).
* **CI/CD en GitHub Actions:** ver [.github/CICD_GUIDE.md](.github/CICD_GUIDE.md).
