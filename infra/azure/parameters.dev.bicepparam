using './main.bicep'

// Perfil de desarrollo / piloto (costo minimo en reposo, minReplicas = 0)
param environment = 'dev'
param location = 'westus'
param projectPrefix = 'voxready'
param uniqueSuffix = 'dev01'

param acrSku = 'Basic'
param sqlSkuName = 'S0'
param sqlSkuTier = 'Standard'
param sqlAdminLogin = 'voxreadyadmin'
param sqlAdminPassword = readEnvironmentVariable('VOXREADY_SQL_ADMIN_PASSWORD', '')

param serviceBusSku = 'Basic'
param enableAzureSpeech = false
param enableRetentionJob = false

param backendMinReplicas = 0
param backendMaxReplicas = 2
param workerMinReplicas = 0
param workerMaxReplicas = 1
param visionMinReplicas = 0
param visionMaxReplicas = 1

param workerExternalIngress = true
param visionExternalIngress = true

param corsAllowedOrigins = [
  'http://localhost:3000'
  'https://vox-ready.vercel.app'
]

// Configurar con el tenant de Entra External ID / CIAM del ambiente
param entraTenantId = readEnvironmentVariable('VOXREADY_ENTRA_TENANT_ID', '')
param entraSpaClientId = readEnvironmentVariable('VOXREADY_ENTRA_SPA_CLIENT_ID', '')
param entraApiAudience = readEnvironmentVariable('VOXREADY_ENTRA_API_AUDIENCE', '')
param entraIssuer = readEnvironmentVariable('VOXREADY_ENTRA_ISSUER', '')
param jwksUrl = readEnvironmentVariable('VOXREADY_JWKS_URL', '')

// Secretos inyectados en tiempo de despliegue (nunca versionar valores reales)
param geminiApiKey = readEnvironmentVariable('VOXREADY_GEMINI_API_KEY', '')
param nvidiaApiKey = readEnvironmentVariable('VOXREADY_NVIDIA_API_KEY', '')
