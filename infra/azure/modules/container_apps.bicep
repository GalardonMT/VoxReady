@description('Azure region for Container Apps resources.')
param location string

@description('Resource tags applied to all resources.')
param tags object = {}

@description('Runtime environment name passed to backend (development | production).')
@allowed(['development', 'production'])
param environmentName string = 'development'

@description('Container Apps Managed Environment name.')
param containerAppsEnvName string

@description('Existing Log Analytics workspace name in the same resource group.')
param logAnalyticsName string

@description('Existing Azure Container Registry name in the same resource group.')
param acrName string

@description('Existing Storage Account name in the same resource group.')
param storageAccountName string

@description('Recordings blob container name.')
param recordingsContainerName string = 'recordings'

@description('Existing Azure SQL Server name in the same resource group.')
param sqlServerName string

@description('Azure SQL Database name.')
param sqlDatabaseName string = 'sqldb-voxready'

@description('Azure SQL administrator login.')
param sqlAdminLogin string

@description('Azure SQL administrator password.')
@secure()
param sqlAdminPassword string

@description('Existing Service Bus namespace name in the same resource group.')
param serviceBusNamespaceName string

@description('Service Bus authorization rule name created in messaging_ai.bicep.')
param serviceBusAuthRuleName string = 'VoxReadyAppPolicy'

@description('Service Bus queue name.')
param analysisQueueName string = 'analysis-queue'

@description('Whether Azure AI Speech is enabled in this deployment.')
param enableAzureSpeech bool = false

@description('Existing Azure AI Speech account name (required when enableAzureSpeech is true).')
param speechAccountName string = ''

@description('Azure AI Speech regional endpoint URL (when enabled).')
param speechEndpoint string = ''

@description('Default ASR locale for Azure AI Speech Fast Transcription.')
param azureSpeechLocale string = 'es-CL'

@description('Container App names.')
param backendAppName string = 'ca-backend-api'
param workerAppName string = 'ca-analysis-worker'
param visionAppName string = 'ca-vision-service'

@description('Container image tags for initial deployment (bootstrap images or latest pushed to ACR).')
param backendImageTag string = 'latest'
param workerImageTag string = 'latest'
param visionImageTag string = 'latest'

@description('Set true during greenfield bootstrap when ACR is still empty to deploy placeholder images before CI/CD pushes real builds.')
param useBootstrapPlaceholderImages bool = false

@description('Replica scaling configuration.')
@minValue(0)
param backendMinReplicas int = 0
@minValue(1)
param backendMaxReplicas int = 2
@minValue(0)
param workerMinReplicas int = 0
@minValue(1)
param workerMaxReplicas int = 2
@minValue(0)
param visionMinReplicas int = 0
@minValue(1)
param visionMaxReplicas int = 2

@description('Expose worker/vision ingress externally (false recommended in production for internal-only communication).')
param workerExternalIngress bool = false
param visionExternalIngress bool = false

@description('Allowed CORS origins (comma-separated string for backend CORS_ORIGINS).')
param corsOriginsCsv string = 'https://vox-ready.vercel.app'

@description('Entra External ID / CIAM configuration for JWT validation.')
param entraTenantId string = ''
param entraSpaClientId string = ''
param entraApiAudience string = ''
param entraIssuer string = ''
param jwksUrl string = ''

@description('Gemini model identifiers.')
param geminiFastModel string = 'gemini-2.5-flash'
param geminiJudgeModel string = 'gemini-2.5-flash'
param geminiFollowupModel string = 'gemini-2.5-flash'

@description('Google Gemini API Key (Paid Tier required for production).')
@secure()
param geminiApiKey string

@description('Optional NVIDIA API key (dev/pilot only when Azure AI Speech is disabled).')
@secure()
param nvidiaApiKey string = ''

@description('Deploy scheduled UK GDPR retention cleanup Container Apps Job (runs retention_job.py daily).')
param enableRetentionJob bool = false

@description('Cron expression (UTC) for UK GDPR retention cleanup job.')
param retentionJobCron string = '0 3 * * *'

// Existing resources referenced to retrieve secrets securely inside this module without exposing them as outputs.
resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: logAnalyticsName
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: acrName
}

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageAccountName
}

resource serviceBus 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' existing = {
  name: serviceBusNamespaceName
}

resource serviceBusAuthRule 'Microsoft.ServiceBus/namespaces/authorizationRules@2022-10-01-preview' existing = {
  parent: serviceBus
  name: serviceBusAuthRuleName
}

resource speechAccount 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = if (enableAzureSpeech) {
  name: speechAccountName
}

var acrLoginServer = acr.properties.loginServer
var storageSuffix = environment().suffixes.storage
var sqlHost = '${sqlServerName}${environment().suffixes.sqlServerHostname}'
var placeholderImage = 'mcr.microsoft.com/k8se/quickstart:latest'

var backendImage = useBootstrapPlaceholderImages ? placeholderImage : '${acrLoginServer}/voxready-backend:${backendImageTag}'
var workerImage = useBootstrapPlaceholderImages ? placeholderImage : '${acrLoginServer}/voxready-worker:${workerImageTag}'
var visionImage = useBootstrapPlaceholderImages ? placeholderImage : '${acrLoginServer}/voxready-vision:${visionImageTag}'

var speechEnv = enableAzureSpeech
  ? [
      { name: 'ASR_PROVIDER', value: 'azure_speech_fast' }
      { name: 'AZURE_SPEECH_ENDPOINT', value: speechEndpoint }
      { name: 'AZURE_SPEECH_KEY', secretRef: 'azure-speech-key' }
      { name: 'AZURE_SPEECH_LOCALE', value: azureSpeechLocale }
      { name: 'AZURE_SPEECH_API_VERSION', value: '2025-10-15' }
      { name: 'AZURE_SPEECH_TIMEOUT_SEC', value: '25.0' }
    ]
  : [
      { name: 'ASR_PROVIDER', value: 'nvidia_riva' }
      { name: 'NVIDIA_RIVA_SERVER', value: 'grpc.nvcf.nvidia.com:443' }
      { name: 'NVIDIA_FUNCTION_ID', value: '1598d209-5e27-4d3c-8079-4751568b1081' }
      { name: 'NVIDIA_LANGUAGE_CODE', value: 'es' }
    ]

var nvidiaKeyEnv = !empty(nvidiaApiKey)
  ? [
      { name: 'NVIDIA_API_KEY', secretRef: 'nvidia-key' }
    ]
  : []

// Standard Consumption Managed Environment (supports KEDA & Container Apps Jobs, unlike Express).
resource containerAppsEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: containerAppsEnvName
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
    workloadProfiles: [
      {
        name: 'Consumption'
        workloadProfileType: 'Consumption'
      }
    ]
  }
}

resource visionApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: visionAppName
  location: location
  tags: tags
  properties: {
    managedEnvironmentId: containerAppsEnv.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: visionExternalIngress
        targetPort: 8000
        transport: 'http'
      }
      registries: [
        {
          server: acrLoginServer
          username: acr.listCredentials().username
          passwordSecretRef: 'acr-pwd'
        }
      ]
      secrets: [
        {
          name: 'acr-pwd'
          value: acr.listCredentials().passwords[0].value
        }
      ]
    }
    template: {
      containers: [
        {
          name: visionAppName
          image: visionImage
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
        }
      ]
      scale: {
        minReplicas: visionMinReplicas
        maxReplicas: visionMaxReplicas
        rules: [
          {
            name: 'http-scaler'
            http: {
              metadata: {
                concurrentRequests: '10'
              }
            }
          }
        ]
      }
    }
  }
}

resource workerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: workerAppName
  location: location
  tags: tags
  properties: {
    managedEnvironmentId: containerAppsEnv.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: workerExternalIngress
        targetPort: 8000
        transport: 'http'
      }
      registries: [
        {
          server: acrLoginServer
          username: acr.listCredentials().username
          passwordSecretRef: 'acr-pwd'
        }
      ]
      secrets: concat(
        [
          { name: 'acr-pwd', value: acr.listCredentials().passwords[0].value }
          { name: 'sql-conn', value: 'Driver={ODBC Driver 18 for SQL Server};Server=tcp:${sqlHost},1433;Database=${sqlDatabaseName};Uid=${sqlAdminLogin};Pwd=${sqlAdminPassword};Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;' }
          { name: 'storage-conn', value: 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};AccountKey=${storageAccount.listKeys().keys[0].value};EndpointSuffix=${storageSuffix}' }
          { name: 'sb-conn', value: serviceBusAuthRule.listKeys().primaryConnectionString }
          { name: 'gemini-key', value: geminiApiKey }
        ],
        enableAzureSpeech
          ? [
              {
                name: 'azure-speech-key'
                value: speechAccount!.listKeys().key1
              }
            ]
          : [],
        !empty(nvidiaApiKey)
          ? [
              {
                name: 'nvidia-key'
                value: nvidiaApiKey
              }
            ]
          : []
      )
    }
    template: {
      containers: [
        {
          name: workerAppName
          image: workerImage
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: concat(
            [
              { name: 'SQL_CONNECTION_STRING', secretRef: 'sql-conn' }
              { name: 'STORAGE_CONNECTION_STRING', secretRef: 'storage-conn' }
              { name: 'SERVICE_BUS_CONNECTION_STRING', secretRef: 'sb-conn' }
              { name: 'SERVICE_BUS_QUEUE_NAME', value: analysisQueueName }
              { name: 'STORAGE_CONTAINER_NAME', value: recordingsContainerName }
              { name: 'VISION_SERVICE_URL', value: 'https://${visionApp.properties.configuration.ingress.fqdn}' }
              { name: 'GEMINI_API_KEY', secretRef: 'gemini-key' }
              { name: 'GEMINI_OPENAI_BASE_URL', value: 'https://generativelanguage.googleapis.com/v1beta/openai/' }
              { name: 'GEMINI_JUDGE_MODEL', value: geminiJudgeModel }
              { name: 'GEMINI_FAST_MODEL', value: geminiFastModel }
              { name: 'LLM_TIMEOUT', value: '60' }
            ],
            speechEnv,
            nvidiaKeyEnv
          )
        }
      ]
      scale: {
        minReplicas: workerMinReplicas
        maxReplicas: workerMaxReplicas
        rules: [
          {
            name: 'http-scaler'
            http: {
              metadata: {
                concurrentRequests: '10'
              }
            }
          }
        ]
      }
    }
  }
}

resource backendApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: backendAppName
  location: location
  tags: tags
  properties: {
    managedEnvironmentId: containerAppsEnv.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
      }
      registries: [
        {
          server: acrLoginServer
          username: acr.listCredentials().username
          passwordSecretRef: 'acr-pwd'
        }
      ]
      secrets: concat(
        [
          { name: 'acr-pwd', value: acr.listCredentials().passwords[0].value }
          { name: 'sql-conn', value: 'Driver={ODBC Driver 18 for SQL Server};Server=tcp:${sqlHost},1433;Database=${sqlDatabaseName};Uid=${sqlAdminLogin};Pwd=${sqlAdminPassword};Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;' }
          { name: 'storage-conn', value: 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};AccountKey=${storageAccount.listKeys().keys[0].value};EndpointSuffix=${storageSuffix}' }
          { name: 'sb-conn', value: serviceBusAuthRule.listKeys().primaryConnectionString }
          { name: 'gemini-key', value: geminiApiKey }
        ],
        enableAzureSpeech
          ? [
              {
                name: 'azure-speech-key'
                value: speechAccount!.listKeys().key1
              }
            ]
          : [],
        !empty(nvidiaApiKey)
          ? [
              {
                name: 'nvidia-key'
                value: nvidiaApiKey
              }
            ]
          : []
      )
    }
    template: {
      containers: [
        {
          name: backendAppName
          image: backendImage
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: concat(
            [
              { name: 'ENVIRONMENT', value: environmentName }
              { name: 'DEV_AUTH', value: 'false' }
              { name: 'RATE_LIMIT_ENABLED', value: 'true' }
              { name: 'SQL_CONNECTION_STRING', secretRef: 'sql-conn' }
              { name: 'STORAGE_CONNECTION_STRING', secretRef: 'storage-conn' }
              { name: 'SERVICE_BUS_CONNECTION_STRING', secretRef: 'sb-conn' }
              { name: 'SERVICE_BUS_QUEUE_NAME', value: analysisQueueName }
              { name: 'STORAGE_CONTAINER_NAME', value: recordingsContainerName }
              { name: 'WORKER_INTERNAL_URL', value: 'https://${workerApp.properties.configuration.ingress.fqdn}' }
              { name: 'CORS_ORIGINS', value: corsOriginsCsv }
              { name: 'GEMINI_API_KEY', secretRef: 'gemini-key' }
              { name: 'GEMINI_OPENAI_BASE_URL', value: 'https://generativelanguage.googleapis.com/v1beta/openai/' }
              { name: 'GEMINI_FAST_MODEL', value: geminiFastModel }
              { name: 'GEMINI_FOLLOWUP_MODEL', value: geminiFollowupModel }
              { name: 'GEMINI_FOLLOWUP_TIMEOUT_SEC', value: '12' }
              { name: 'LLM_TIMEOUT', value: '45' }
              { name: 'INTERVIEW_LIVE_BG_CONCURRENCY', value: '3' }
              { name: 'VOXREADY_PENDING_ACCESS_ENABLED', value: 'true' }
              { name: 'VOXREADY_ENTRA_IDENTITY_ENABLED', value: 'true' }
              { name: 'VOXREADY_MASTER_ACCESS_ENABLED', value: 'true' }
              { name: 'ENTRA_TENANT_ID', value: entraTenantId }
              { name: 'ENTRA_SPA_CLIENT_ID', value: entraSpaClientId }
              { name: 'ENTRA_API_AUDIENCE', value: entraApiAudience }
              { name: 'ENTRA_ISSUER', value: entraIssuer }
              { name: 'JWT_AUDIENCE', value: entraApiAudience }
              { name: 'JWT_ISSUER', value: entraIssuer }
              { name: 'JWKS_URL', value: jwksUrl }
            ],
            speechEnv,
            nvidiaKeyEnv
          )
        }
      ]
      scale: {
        minReplicas: backendMinReplicas
        maxReplicas: backendMaxReplicas
        rules: [
          {
            name: 'http-scaler'
            http: {
              metadata: {
                concurrentRequests: '10'
              }
            }
          }
        ]
      }
    }
  }
}

// Optional scheduled job for daily UK GDPR retention & orphan baseline clip cleanup.
resource retentionJob 'Microsoft.App/jobs@2024-03-01' = if (enableRetentionJob) {
  name: 'job-voxready-retention'
  location: location
  tags: tags
  properties: {
    environmentId: containerAppsEnv.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 1800
      replicaRetryLimit: 1
      scheduleTriggerConfig: {
        cronExpression: retentionJobCron
        parallelism: 1
        replicaCompletionCount: 1
      }
      registries: [
        {
          server: acrLoginServer
          username: acr.listCredentials().username
          passwordSecretRef: 'acr-pwd'
        }
      ]
      secrets: [
        { name: 'acr-pwd', value: acr.listCredentials().passwords[0].value }
        #disable-next-line use-secure-value-for-secure-inputs // Interpolates @secure() sqlAdminPassword directly into job secret.
        { name: 'sql-conn', value: 'Driver={ODBC Driver 18 for SQL Server};Server=tcp:${sqlHost},1433;Database=${sqlDatabaseName};Uid=${sqlAdminLogin};Pwd=${sqlAdminPassword};Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;' }
        { name: 'storage-conn', value: 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};AccountKey=${storageAccount.listKeys().keys[0].value};EndpointSuffix=${storageSuffix}' }
      ]
    }
    template: {
      containers: [
        {
          name: 'retention-cleanup'
          image: backendImage
          command: ['python', 'retention_job.py']
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            { name: 'ENVIRONMENT', value: environmentName }
            { name: 'SQL_CONNECTION_STRING', secretRef: 'sql-conn' }
            { name: 'STORAGE_CONNECTION_STRING', secretRef: 'storage-conn' }
            { name: 'STORAGE_CONTAINER_NAME', value: recordingsContainerName }
          ]
        }
      ]
    }
  }
}

output containerAppsEnvId string = containerAppsEnv.id
output backendUrl string = 'https://${backendApp.properties.configuration.ingress.fqdn}'
output workerUrl string = 'https://${workerApp.properties.configuration.ingress.fqdn}'
output visionUrl string = 'https://${visionApp.properties.configuration.ingress.fqdn}'
output retentionJobName string = enableRetentionJob ? retentionJob.name : ''
