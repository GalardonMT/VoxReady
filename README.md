# 🎙️ VoxReady - Plataforma Multimodal de Entrenamiento y Vocería de Crisis

**VoxReady** es una plataforma integral de simulación y entrenamiento de voceros de crisis corporativa, impulsada por inteligencia artificial multimodal. Permite a líderes y portavoces entrenar en escenarios de alta presión, evaluando su desempeño en tres dimensiones clave: **comunicación no verbal (visión)**, **comunicación verbal y prosodia (voz)** y **apego estratégico al mensaje de crisis (LLM Juez)**.

---

## 🏗️ Arquitectura del Repositorio

El proyecto está organizado en una arquitectura de microservicios desacoplada y modular:

```text
voxready/
├── frontend/             # Aplicación Web para el Vocero (Next.js 16 + React 19 + TypeScript)
├── backend/              # API REST Orquestadora (FastAPI en Azure Container Apps: ca-backend-api)
├── worker/               # Procesador Asíncrono de IA (Azure Container Apps: ca-analysis-worker)
├── voxready-vision/      # Microservicio de Visión Computacional (MediaPipe en ca-vision-service)
├── dev-tools.ps1         # Script PowerShell de utilidades (Arranque local y logs en vivo de Azure)
├── .env                  # Conexiones locales; archivo ignorado por Git
├── .env.example          # Plantilla de referencia de variables globales
├── .gitignore            # Exclusión de dependencias y artefactos locales
└── README.md             # Documentación maestra del proyecto
```

---

## 🧩 Componentes del Ecosistema

### 1. `frontend/` (Next.js 16, React 19, TypeScript)
* **Onboarding & Selección:** Catálogo dinámico de escenarios de crisis corporativa.
* **Consentimiento Técnico (`TechConsentView`):** Validación en tiempo real de permisos de cámara y micrófono.
* **Sala de Simulación en Vivo (`LiveSessionView`):** 
  - Grabación en flujo continuo y sincronizado (sin saltos temporales ni desincronización).
  - Audio calibrado profesionalmente (sin saturación ni distorsión digital).
  - Cronómetro de sesión y preguntas interactivas del entrevistador de IA.
* **Subida Zero-Proxy:** Envío binario directo desde el navegador hacia Azure Blob Storage mediante SAS Token prefirmado.
* **Reporte y Coaching (`CoachReportView`):** Visualización interactiva con radar de competencias, métricas de contacto visual, WPM, muletillas y resumen ejecutivo.

### 2. `backend/` (FastAPI - `ca-backend-api`)
* **Gestión de Sesiones:** Creación de sesiones y catálogo de crisis.
* **Generación de SAS Tokens:** Endpoint `/api/sessions/{id}/upload-url` para subida directa a Blob Storage sin sobrecargar el backend.
* **Despacho de análisis:** Llama por HTTP a `/analyze` del worker; si esa llamada no se confirma, publica `SESSION_RECORDING_COMPLETED` en Azure Service Bus como contingencia. El despliegue del consumidor de la cola requiere verificación aparte.
* **Consulta de Reportes:** Endpoint `/api/sessions/{id}/report` para entregar el reporte consolidado al frontend.

### 3. `worker/` (Python Serverless - `ca-analysis-worker`)
* **Entradas de análisis en el código:** `worker/main.py` ofrece `/analyze` por HTTP; `worker/worker.py` y `worker/function_app.py` contienen consumidores de `analysis-queue`. Su despliegue efectivo no se verifica desde Compose.
* **Procesamiento Multimedia (FFmpeg):** Descarga el video a `/tmp`, extrae el audio en PCM 16-bit 16kHz mono y genera fotogramas clave muestreados a 0.5 FPS.
* **Análisis de Voz y Acústica:** Evaluación de velocidad (WPM), pausas, silencios y dicción con NVIDIA Riva / Parakeet.
* **Análisis de Visión:** Integración vía HTTP con `ca-vision-service` para calcular estabilidad postural, contacto visual y expresiones.
* **LLM Juez de Crisis:** Evaluación cualitativa de apego a mensajes clave institucionales y técnica de *bridging* utilizando **NVIDIA Llama 3.2 90B**.
* **Persistencia:** Almacenamiento en Azure SQL Serverless y respaldo en Azure Blob Storage (`reports/`).

### 4. `voxready-vision/` (FastAPI + MediaPipe - `ca-vision-service`)
* Microservicio dedicado a la visión artificial.
* Procesa los fotogramas extraídos utilizando modelos de MediaPipe (Face Mesh, Pose Landmark Detection) para calificar la presencia y control del vocero.

## 🛠️ Herramientas de Desarrollo (`dev-tools.ps1`)

Para facilitar el desarrollo local y el monitoreo de la infraestructura en Azure, se incluye un menú interactivo en PowerShell:

```powershell
.\dev-tools.ps1
```

Opciones disponibles:
1. **Iniciar Docker + Azure SQL:** Construye y levanta backend y frontend sin ejecutar migraciones ni `init`.
2. **Ver Logs del Worker:** Conecta con `az containerapp logs` para ver en tiempo real el procesamiento multimedia y de IA.
3. **Ver Logs del Backend API:** Muestra las peticiones HTTP entrantes, creación de sesiones y firmas SAS.
4. **Ver Logs de Visión:** Monitorea el análisis de fotogramas en `ca-vision-service`.
5. **Verificar Azure SQL:** Comprueba conexión y esquema desde la imagen del backend.
6. **Ejecutar pruebas:** Corre los tests de API y frontend dentro de Docker.

### Arranque con Docker Compose
El flujo habitual usa Docker conectado a Azure SQL, Blob Storage y Service Bus.
Configura el archivo privado `.env` siguiendo `.env.example`.
```bash
docker compose up --build --no-deps -d --wait --wait-timeout 240 api client
```
- **Frontend:** [http://localhost:3000/login/](http://localhost:3000/login/)
- **Backend (API REST Docs):** [http://localhost:8000/docs](http://localhost:8000/docs)

En PowerShell: `./docker.ps1 up` y `./docker.ps1 verify`.
No requiere entornos virtuales ni una base de datos local.
El arranque exige Microsoft Entra y desactiva Dev Auth. Para apagar y volver a
encender sin reconstruir: `./docker.ps1 stop` y `./docker.ps1 start`.
`init` queda reservado al perfil manual de mantenimiento y no se inicia con la aplicación.

---

## 🚀 Puesta en Marcha Rápida

### Prerrequisitos
- **Docker Desktop** con motor Linux y Compose 2.20 o posterior.
- **`.env` local configurado** con las conexiones Azure y autenticación Microsoft Entra; no se incluye en Git.
- **Azure CLI (`az`)** solo para consultar logs de Container Apps.

### 1. Iniciar la aplicación con Azure SQL
```bash
docker compose up --build --no-deps -d --wait --wait-timeout 240 api client
```
Abre en tu navegador: [http://localhost:3000](http://localhost:3000).
El flujo de clientes y voceros usa exclusivamente Microsoft Entra. Una identidad
sin perfil autorizado no obtiene acceso por iniciar sesión.

### 2. Verificar conexión y ejecutar pruebas
```powershell
.\docker.ps1 verify
```
`verify` consulta configuración y metadatos, sin escribir ni crear contenedores
auxiliares. Las pruebas de persistencia (`test`) y las cargas (`seed`) son
operaciones separadas que pueden escribir: no forman parte del arranque habitual.
El worker mantiene su despliegue actual en Azure.

---

## 🔐 Configuración de Variables de Entorno

### Variables públicas en `.env` de la raíz (Docker)
```env
NEXT_PUBLIC_API_URL=https://ca-backend-api.wittywater-6601cc91.westus.azurecontainerapps.io/v1
NEXT_PUBLIC_BACKEND_API_URL=https://ca-backend-api.wittywater-6601cc91.westus.azurecontainerapps.io/v1
NEXT_PUBLIC_DEV_AUTH=false
VOXREADY_DOCKER_API_URL=http://localhost:8000/v1
VOXREADY_DOCKER_REDIRECT_URI=http://localhost:3000
```

### Conexiones del backend en el mismo `.env`
```env
STORAGE_CONNECTION_STRING="DefaultEndpointsProtocol=https;AccountName=stavoxreadydev;..."
SERVICE_BUS_CONNECTION_STRING="Endpoint=sb://sb-voxready-dev.servicebus.windows.net/;..."
BLOB_CONTAINER_NAME="recordings"
SERVICE_BUS_QUEUE_NAME="analysis-queue"
DEV_AUTH="false"
CORS_ORIGINS="http://localhost:3000,https://jolly-stone-0ead4710f.5.azurestaticapps.net"
```

---

## 🧪 Ejecución de Pruebas

Las pruebas de persistencia dentro de Docker pueden escribir en Azure SQL.
No ejecutarlas como verificación habitual de la base real. La comprobación de
configuración y metadatos, sin crear usuarios ni ejecutar migraciones, es:
```powershell
.\docker.ps1 verify
```

## Preparación para producción

Definir las URL HTTPS de frontend y API antes de publicar. Configurar
`VOXREADY_DOCKER_API_URL`, `VOXREADY_DOCKER_REDIRECT_URI` y `CORS_ORIGINS` para
ese destino; registrar la redirección exacta en Entra y reconstruir el frontend,
porque sus variables públicas se fijan durante la compilación.

Verificar en la base efectiva las migraciones definitivas
`backend/migrations/001_access_identity.sql` y
`backend/migrations/002_spokesperson_account_choice.sql`, sin repetirlas si ya
están aplicadas. Los archivos `.down.sql` contienen sus reversiones condicionadas.
Las migraciones requieren revisar recuperación y destino antes de ejecutarlas;
no se aplican al encender Docker. El perfil `maintenance` y las operaciones
`seed`/`test` deben mantenerse fuera del arranque habitual.

Las cuentas existentes conservan su mecanismo de compatibilidad. Su vinculación
individual con Entra requiere revisión segura; no se reasignan perfiles por correo.
La suspensión bloquea las solicitudes protegidas; los enlaces SAS de grabaciones
ya emitidos pueden seguir funcionando hasta su vencimiento.

---

## Invitaciones y dominio de la empresa

El destino de las invitaciones se configura en el **frontend** mediante:

```env
NEXT_PUBLIC_INVITATION_BASE_URL=https://vox-ready.vercel.app
```

Este es también el valor predeterminado si la variable está vacía o no existe.
El enlace apunta a ese dominio aunque el maestro abra el panel desde localhost
u otro dominio. La API entrega `/activate/#<token>`; el token permanece en el
fragmento del enlace. El enlace vence a las 48 horas y generar otro invalida el anterior.

Al entregar el código a la empresa:

1. Publicar el frontend en su dominio, por ejemplo `https://entrenamiento.empresa.cl`.
2. Establecer `NEXT_PUBLIC_INVITATION_BASE_URL=https://entrenamiento.empresa.cl`
   en las variables del proyecto de Vercel o en el proveedor que compile el frontend.
   Usar solo el origen HTTPS, sin `/activate`, otras rutas, parámetros ni fragmentos.
3. Configurar `NEXT_PUBLIC_API_URL` con la API del ambiente de destino, incluyendo
   `/v1` si se utiliza ese prefijo. El sitio que recibe la invitación debe utilizar
   una API con acceso a la base donde se generó el enlace y al mismo tenant de Entra.
4. Configurar `NEXT_PUBLIC_AZURE_REDIRECT_URI` con la URL de retorno del nuevo
   sitio y registrar esa URL exacta como redirección SPA en Microsoft Entra.
   Si también existe `NEXT_PUBLIC_REDIRECT_URI`, tiene prioridad y debe apuntar
   al mismo sitio. Incorporar el nuevo origen en `CORS_ORIGINS` del backend.
5. Volver a compilar y desplegar el frontend. Las variables `NEXT_PUBLIC_*`
   se incorporan durante la compilación: cambiar solo el entorno de ejecución
   o reiniciar el contenedor no actualiza los enlaces ya compilados.

En Docker Compose, definir la variable en el `.env` de la raíz y ejecutar
`./docker.ps1 up` para reconstruir. El Dockerfile también admite el argumento
`--build-arg NEXT_PUBLIC_INVITATION_BASE_URL=https://entrenamiento.empresa.cl`.
Para ejecutar Next.js sin Docker, definirla en `frontend/.env.local` y reiniciar
el servidor de desarrollo, o volver a ejecutar `npm run build` si es producción.
Para una prueba completamente local se permite `http://localhost:3000`,
configurando también la API, el retorno y Entra para ese ambiente.

### Registro desde invitaciones en Vercel

El proyecto de Vercel debe usar `frontend` como **Root Directory**, Next.js como
framework y `npm run build` como comando de compilación. La configuración existente
`output: "export"` genera las páginas estáticas en `out`, incluida `/activate/`.

Para el dominio publicado actual, configurar estas variables en el ambiente de
Vercel que se vaya a desplegar:

```env
NEXT_PUBLIC_INVITATION_BASE_URL=https://vox-ready.vercel.app
NEXT_PUBLIC_AZURE_REDIRECT_URI=https://vox-ready.vercel.app/
```

Si existe `NEXT_PUBLIC_REDIRECT_URI`, también debe valer
`https://vox-ready.vercel.app/`, porque tiene prioridad. Conservar las variables
`NEXT_PUBLIC_AZURE_TENANT_ID`, `NEXT_PUBLIC_AZURE_CLIENT_ID`,
`NEXT_PUBLIC_AZURE_AUTHORITY` y `NEXT_PUBLIC_AZURE_API_SCOPE` del tenant autorizado,
y la URL HTTPS de la API del ambiente. La URL de retorno debe estar registrada
como redirección SPA en Microsoft Entra. No subir archivos `.env`.

La acción principal de la invitación es **Crear mi cuenta en Microsoft** y usa
`prompt=create` para abrir primero **Crear cuenta** en Microsoft. La alternativa
**Ya tengo una cuenta de Microsoft** conserva el inicio de sesión con selección
de cuenta. MSAL conserva el enlace completo de invitación al regresar; el token
no se añade a los parámetros de Microsoft y el acceso solo se activa al confirmar
en VoxReady. No es necesario cambiar el backend ni regenerar invitaciones vigentes.

Las variables públicas se incorporan al compilar: se requiere un nuevo despliegue
para ver el cambio. Una URL Preview distinta necesita una redirección SPA propia
registrada en Entra y las variables correspondientes; no basta con cambiar el
dominio en el navegador.

En el panel maestro, **Ver voceros** y **Gestionar voceros** se habilitan cuando
la API confirma que la empresa tiene un administrador cliente no eliminado con
identidad vinculada en `entra_identity` o incluido en `legacy_access_profile`.
Una empresa nueva o una invitación pendiente no habilita esas acciones.
Después de activar al administrador, volver desde Accesos pendientes o pulsar
**Actualizar** en Empresas para consultar el estado. Desplegar primero el backend
que entrega `hasActiveAdmin` y después el frontend; si falta ese campo, los botones
permanecen deshabilitados. Este ajuste no requiere una migración adicional.

## Gestión de usuarios y nuevos maestros

En el panel maestro, **Usuarios** reúne Clientes, Voceros y Maestros. Clientes
conserva la gestión de empresas y sus administradores; Voceros permite seleccionar
una empresa y consultar o preparar sus invitaciones. **Invitar vocero** abre los
accesos de esa empresa con las opciones Vocero y Administrador cliente, incluso
si todavía no tiene un administrador activo. **Ver voceros** requiere que el
administrador cliente haya activado su acceso. Maestros lista las cuentas
globales existentes y permite crear invitaciones sin empresa asignada.

Solo un `master_config` autorizado puede crear o reemplazar invitaciones de
maestros. La persona invitada elige su cuenta con Entra y recibe acceso global
al activar. El flujo exige confirmar el alcance antes de crear el acceso,
generar/reemplazar el enlace, copiarlo y activarlo. El envío es manual; no se
envían correos automáticamente. El rol de perfiles existentes no se modifica.

La función requiere la migración aditiva `backend/migrations/004_master_access.sql`,
que crea únicamente `dbo.master_access`, con claves, restricciones e índice único
para hashes de tokens. No crea usuarios, no cambia roles ni modifica las tablas
de invitaciones de clientes. No se ejecuta al arrancar la aplicación.

Después de revisar el destino y la recuperación de la base, ejecutar en la
consola del contenedor del backend actualizado, reemplazando el nombre de la base:

```sh
python scripts/prepare_master_access.py --apply --expected-database NOMBRE_DE_LA_BASE
python scripts/prepare_master_access.py --verify-only
```

`--verify-only` consulta metadatos sin escribir. `--apply` exige que `DB_NAME()`
coincida con el destino indicado y rechaza reemplazar una tabla ya existente.
Para una tabla ya creada, usar solo `--verify-only`.

Publicar primero el backend y después el frontend, manteniendo el alta de maestros
deshabilitada durante el despliegue. Tras obtener `MASTER_ACCESS_SCHEMA_OK` y tener
ambos componentes actualizados, configurar en el backend:

```env
VOXREADY_MASTER_ACCESS_ENABLED=true
```

También deben estar habilitadas las invitaciones y la identidad Entra existentes.
El valor predeterminado es `false`: con la función deshabilitada o sin su esquema,
se pueden consultar los maestros existentes, pero no crear nuevos accesos.
La activación exige también la confirmación explícita del acceso global en la API;
un frontend antiguo no puede activar maestros sin esa confirmación. Los enlaces usan
el mismo `NEXT_PUBLIC_INVITATION_BASE_URL` y duran 48 horas, son de un solo uso y
se invalidan al reemplazarlos. Probar con una identidad nueva autorizada y verificar
que llega al panel maestro; una cuenta con perfil previo recibe un conflicto y
conserva su rol.

## 📄 Licencia

Este proyecto es propiedad confidencial de desarrollo para la plataforma **VoxReady**.
