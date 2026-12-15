using './main.bicep'

// Perfil comercial de produccion para Alloxentric
// Alineado con la guia de transicion y costos:
// - Service Bus Standard + Azure AI Speech S0 (Fast Transcription)
// - Azure SQL Standard S1 (20 DTU, sin pausa)
// - Backend y Vision con minReplicas = 1 para eliminar cold starts
// - Worker y Vision con ingress interno solamente
// - Container Apps Job diario de retencion UK GDPR habilitado
// Ajustar antes de ejecutar what-if / create en la suscripcion destino:
param environment = 'prod'
param location = 'uksouth'
param projectPrefix = 'voxready'
param uniqueSuffix = 'prd01'
// Mantener en true durante el primer despliegue (cuando el ACR aun esta vacio).
// Cambiar a false despues de subir las imagenes reales al ACR para re-despliegues posteriores.
param useBootstrapPlaceholderImages = true

param acrSku = 'Basic'
param sqlSkuName = 'S1'
param sqlSkuTier = 'Standard'
param sqlAdminLogin = 'voxreadyadmin'
param sqlAdminPassword = readEnvironmentVariable('VOXREADY_SQL_ADMIN_PASSWORD', '')

param serviceBusSku = 'Standard'
param enableAzureSpeech = true
param azureSpeechLocale = 'es-CL'
param enableRetentionJob = true

param backendMinReplicas = 1
param backendMaxReplicas = 5
param workerMinReplicas = 0
param workerMaxReplicas = 5
param visionMinReplicas = 1
param visionMaxReplicas = 3

param workerExternalIngress = false
param visionExternalIngress = false

param corsAllowedOrigins = [
  'https://vox-ready.vercel.app'
]

// Configurar con el tenant de Entra External ID / CIAM de produccion
param entraTenantId = readEnvironmentVariable('VOXREADY_ENTRA_TENANT_ID', '')
param entraSpaClientId = readEnvironmentVariable('VOXREADY_ENTRA_SPA_CLIENT_ID', '')
param entraApiAudience = readEnvironmentVariable('VOXREADY_ENTRA_API_AUDIENCE', '')
param entraIssuer = readEnvironmentVariable('VOXREADY_ENTRA_ISSUER', '')
param jwksUrl = readEnvironmentVariable('VOXREADY_JWKS_URL', '')

// Secretos inyectados en tiempo de despliegue (Gemini Paid Tier obligatorio en prod)
param geminiApiKey = readEnvironmentVariable('VOXREADY_GEMINI_API_KEY', '')
param nvidiaApiKey = ''
