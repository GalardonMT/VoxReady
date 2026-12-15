targetScope = 'resourceGroup'

@description('Deployment environment profile.')
@allowed(['dev', 'prod'])
param environment string = 'dev'

@description('Azure region (e.g., uksouth or westeurope for UK GDPR / EU residency, westus for dev).')
param location string = resourceGroup().location

@description('Short project prefix used in resource names.')
@minLength(3)
@maxLength(12)
param projectPrefix string = 'voxready'

@description('Short alphanumeric suffix to guarantee globally unique Azure resource names.')
@minLength(2)
@maxLength(8)
param uniqueSuffix string = take(uniqueString(resourceGroup().id), 5)

@description('Azure Container Registry SKU (Basic saves ~$15/mo and holds 10 GiB).')
@allowed(['Basic', 'Standard', 'Premium'])
param acrSku string = 'Basic'

@description('Azure SQL Database SKU (S0 for dev/pilot, S1 recommended for concurrent workshops in prod).')
@allowed(['Basic', 'S0', 'S1', 'S2', 'S3'])
param sqlSkuName string = environment == 'prod' ? 'S1' : 'S0'

@description('Azure SQL Database SKU tier.')
@allowed(['Basic', 'Standard'])
param sqlSkuTier string = 'Standard'

@description('Azure SQL administrator login.')
param sqlAdminLogin string = 'voxreadyadmin'

@description('Azure SQL administrator password (supply via CLI or Key Vault reference, never commit).')
@secure()
param sqlAdminPassword string

@description('Azure Service Bus SKU (Basic for dev, Standard for prod).')
@allowed(['Basic', 'Standard', 'Premium'])
param serviceBusSku string = environment == 'prod' ? 'Standard' : 'Basic'

@description('Enable Azure AI Speech S0 (Fast Transcription) — required for commercial production.')
param enableAzureSpeech bool = environment == 'prod'

@description('Default Azure AI Speech locale.')
param azureSpeechLocale string = 'es-CL'

@description('Enable daily scheduled UK GDPR retention cleanup Container Apps Job.')
param enableRetentionJob bool = environment == 'prod'

@description('Use quickstart placeholder images for initial greenfield bootstrap before CI/CD pushes ACR images.')
param useBootstrapPlaceholderImages bool = false

@description('Replica minimums and maximums for Container Apps.')
@minValue(0)
param backendMinReplicas int = environment == 'prod' ? 1 : 0
@minValue(1)
param backendMaxReplicas int = environment == 'prod' ? 5 : 2
@minValue(0)
param workerMinReplicas int = 0
@minValue(1)
param workerMaxReplicas int = environment == 'prod' ? 5 : 1
@minValue(0)
param visionMinReplicas int = environment == 'prod' ? 1 : 0
@minValue(1)
param visionMaxReplicas int = environment == 'prod' ? 3 : 1

@description('Expose worker/vision ingress externally (false recommended in prod).')
param workerExternalIngress bool = environment == 'dev'
param visionExternalIngress bool = environment == 'dev'

@description('Allowed frontend origins (used for both Storage CORS and Backend CORS_ORIGINS).')
param corsAllowedOrigins array = ['https://vox-ready.vercel.app']

@description('Microsoft Entra External ID / CIAM authentication configuration.')
param entraTenantId string = ''
param entraSpaClientId string = ''
param entraApiAudience string = ''
param entraIssuer string = ''
param jwksUrl string = ''

@description('Google Gemini API Key (Paid Tier required for production privacy).')
@secure()
param geminiApiKey string

@description('Optional NVIDIA API key (dev/pilot only when enableAzureSpeech is false).')
@secure()
param nvidiaApiKey string = ''

var commonTags = {
  project: 'VoxReady'
  environment: environment
  managedBy: 'bicep'
  compliance: 'uk-gdpr'
}

var suffixLower = toLower(uniqueSuffix)
var prefixLower = toLower(projectPrefix)

var logAnalyticsName = 'log-${prefixLower}-${environment}-${suffixLower}'
var acrName = take('cr${prefixLower}${environment}${suffixLower}', 50)
var keyVaultName = take('kv-${prefixLower}-${environment}-${suffixLower}', 24)
var storageAccountName = take('st${prefixLower}${environment}${suffixLower}', 24)
var sqlServerName = 'sql-${prefixLower}-${environment}-${suffixLower}'
var serviceBusName = 'sb-${prefixLower}-${environment}-${suffixLower}'
var speechAccountName = 'sp-${prefixLower}-${environment}-${suffixLower}'
var containerAppsEnvName = 'cae-${prefixLower}-${environment}'

module core 'modules/core.bicep' = {
  name: 'voxready-core-${environment}'
  params: {
    location: location
    tags: commonTags
    logAnalyticsName: logAnalyticsName
    acrName: acrName
    acrSku: acrSku
    keyVaultName: keyVaultName
    storageAccountName: storageAccountName
    corsAllowedOrigins: corsAllowedOrigins
  }
}

module data 'modules/data.bicep' = {
  name: 'voxready-data-${environment}'
  params: {
    location: location
    tags: commonTags
    sqlServerName: sqlServerName
    sqlAdminLogin: sqlAdminLogin
    sqlAdminPassword: sqlAdminPassword
    sqlSkuName: sqlSkuName
    sqlSkuTier: sqlSkuTier
  }
}

module messagingAi 'modules/messaging_ai.bicep' = {
  name: 'voxready-messaging-ai-${environment}'
  params: {
    location: location
    tags: commonTags
    serviceBusNamespaceName: serviceBusName
    serviceBusSku: serviceBusSku
    maxDeliveryCount: environment == 'prod' ? 3 : 10
    enableAzureSpeech: enableAzureSpeech
    speechAccountName: speechAccountName
  }
}

module containerApps 'modules/container_apps.bicep' = {
  name: 'voxready-container-apps-${environment}'
  params: {
    location: location
    tags: commonTags
    environmentName: environment == 'prod' ? 'production' : 'development'
    containerAppsEnvName: containerAppsEnvName
    logAnalyticsName: core.outputs.logAnalyticsName
    acrName: core.outputs.acrName
    storageAccountName: core.outputs.storageAccountName
    recordingsContainerName: core.outputs.recordingsContainerName
    sqlServerName: data.outputs.sqlServerName
    sqlDatabaseName: data.outputs.sqlDatabaseName
    sqlAdminLogin: sqlAdminLogin
    sqlAdminPassword: sqlAdminPassword
    serviceBusNamespaceName: messagingAi.outputs.serviceBusNamespaceName
    serviceBusAuthRuleName: messagingAi.outputs.serviceBusAuthRuleName
    analysisQueueName: messagingAi.outputs.analysisQueueName
    enableAzureSpeech: enableAzureSpeech
    speechAccountName: messagingAi.outputs.speechAccountName
    speechEndpoint: messagingAi.outputs.speechEndpoint
    azureSpeechLocale: azureSpeechLocale
    useBootstrapPlaceholderImages: useBootstrapPlaceholderImages
    backendMinReplicas: backendMinReplicas
    backendMaxReplicas: backendMaxReplicas
    workerMinReplicas: workerMinReplicas
    workerMaxReplicas: workerMaxReplicas
    visionMinReplicas: visionMinReplicas
    visionMaxReplicas: visionMaxReplicas
    workerExternalIngress: workerExternalIngress
    visionExternalIngress: visionExternalIngress
    corsOriginsCsv: join(corsAllowedOrigins, ',')
    entraTenantId: entraTenantId
    entraSpaClientId: entraSpaClientId
    entraApiAudience: entraApiAudience
    entraIssuer: entraIssuer
    jwksUrl: jwksUrl
    geminiApiKey: geminiApiKey
    nvidiaApiKey: nvidiaApiKey
    enableRetentionJob: enableRetentionJob
  }
}

output backendUrl string = containerApps.outputs.backendUrl
output workerUrl string = containerApps.outputs.workerUrl
output visionUrl string = containerApps.outputs.visionUrl
output acrLoginServer string = core.outputs.acrLoginServer
output keyVaultUri string = core.outputs.keyVaultUri
output storageAccountName string = core.outputs.storageAccountName
output sqlServerFqdn string = data.outputs.sqlServerFqdn
output sqlDatabaseName string = data.outputs.sqlDatabaseName
output serviceBusNamespace string = messagingAi.outputs.serviceBusNamespaceName
output analysisQueueName string = messagingAi.outputs.analysisQueueName
output speechEndpoint string = messagingAi.outputs.speechEndpoint
output retentionJobName string = containerApps.outputs.retentionJobName
