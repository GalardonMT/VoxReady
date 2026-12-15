# VoxReady — Frontend Web

Aplicación web de **VoxReady**, desarrollada con **Next.js 16 (App Router)**, **React 19** y **TypeScript**.

## Roles y Rutas

- **`/` y `/login`:** Inicio de sesión con **Microsoft Entra External ID (MSAL)** y redirección automática al espacio de trabajo del rol.
- **`/activate`:** Activación de invitaciones para voceros, administradores de cliente y configuradores maestros.
- **`/spokesperson`:** Espacio del Vocero (inicio, catálogo, consentimiento UK GDPR, calibración de línea base corporal con exclusión por zona, simulación en vivo con contrapreguntas IA, informe VISUM con pestaña **Desglose de la Rúbrica** + descarga PDF, progreso, microlecciones y privacidad).
- **`/admin` y `/admin/voceros/detalle`:** Espacio del Administrador de Cliente (resumen de actividad, voceros, detalle individual con historial paginado y PDFs, escenarios y retención).
- **`/master`:** Espacio del Configurador Maestro (empresas, usuarios, temas maestros, editor de rúbrica y 16 métricas, microlecciones, cola de etiquetado IA–humano y solicitudes de borrado UK GDPR).

## Requisitos

- Node.js 22.x (o 20.x+) y npm 10.x+

## Variables de Entorno (`build-time`)

Configurar en `.env.local` (local) o en el proveedor de hosting (Vercel Pro / Azure Static Web Apps):

```env
NEXT_PUBLIC_API_URL=https://<backend-fqdn>/v1
NEXT_PUBLIC_AUTH_MODE=azure
NEXT_PUBLIC_DEV_AUTH=false
NEXT_PUBLIC_AZURE_TENANT_ID=<entra-tenant-id>
NEXT_PUBLIC_AZURE_CLIENT_ID=<entra-spa-client-id>
NEXT_PUBLIC_AZURE_AUTHORITY=https://<subdominio>.ciamlogin.com/<entra-tenant-id>
NEXT_PUBLIC_AZURE_REDIRECT_URI=https://<dominio-frontend>
NEXT_PUBLIC_AZURE_API_SCOPE=api://<entra-api-audience>/access_as_user
NEXT_PUBLIC_INVITATION_BASE_URL=https://<dominio-frontend>
NEXT_PUBLIC_LABELING_UI_ENABLED=true
```

> Las variables `NEXT_PUBLIC_*` se inyectan durante `npm run build`; tras modificarlas es obligatorio recompilar.

## Comandos

```bash
npm ci
npm run dev       # Desarrollo local en http://localhost:3000
npx next typegen && npx tsc --noEmit
npm run build     # Compilación de producción
npm run start     # Servidor de producción
```

### Pruebas unitarias
```bash
npm run test:routes
npm run test:rubric
npm run test:client-admin
npm run test:client-scenarios
npm run test:labeling
node --experimental-strip-types --test \
  tests/deletionRequestFlow.test.mjs \
  tests/retentionPolicyFlow.test.mjs \
  tests/techConsentFlow.test.mjs \
  tests/bodyBaselineModel.test.mjs \
  tests/scoreBreakdownModel.test.mjs \
  tests/workspaceHistory.test.mjs
```
