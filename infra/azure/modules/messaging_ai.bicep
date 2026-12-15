@description('Azure region for messaging and AI services.')
param location string

@description('Resource tags applied to all resources.')
param tags object = {}

@description('Azure Service Bus namespace name (globally unique).')
param serviceBusNamespaceName string

@description('Azure Service Bus SKU (Basic for dev/cost-0 idle, Standard for production).')
@allowed(['Basic', 'Standard', 'Premium'])
param serviceBusSku string = 'Basic'

@description('Queue name for asynchronous multimodal session analysis.')
param analysisQueueName string = 'analysis-queue'

@description('Maximum delivery attempts before moving messages to Dead-Letter Queue.')
@minValue(1)
@maxValue(100)
param maxDeliveryCount int = 3

@description('Message lock duration ISO-8601 (up to PT5M).')
param lockDuration string = 'PT5M'

@description('Enable Azure AI Speech (S0 Fast Transcription) for commercial production.')
param enableAzureSpeech bool = false

@description('Azure AI Speech account name (globally unique when enabled).')
param speechAccountName string = ''

@description('Azure AI Speech SKU (S0 Standard pay-per-use).')
@allowed(['F0', 'S0'])
param speechSku string = 'S0'

resource serviceBus 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = {
  name: serviceBusNamespaceName
  location: location
  tags: tags
  sku: {
    name: serviceBusSku
    tier: serviceBusSku
  }
  properties: {
    minimumTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
  }
}

resource analysisQueue 'Microsoft.ServiceBus/namespaces/queues@2022-10-01-preview' = {
  parent: serviceBus
  name: analysisQueueName
  properties: {
    lockDuration: lockDuration
    maxDeliveryCount: maxDeliveryCount
    defaultMessageTimeToLive: 'P14D'
    deadLetteringOnMessageExpiration: true
  }
}

resource appAuthRule 'Microsoft.ServiceBus/namespaces/authorizationRules@2022-10-01-preview' = {
  parent: serviceBus
  name: 'VoxReadyAppPolicy'
  properties: {
    rights: ['Send', 'Listen']
  }
}

resource speechAccount 'Microsoft.CognitiveServices/accounts@2024-10-01' = if (enableAzureSpeech) {
  name: speechAccountName
  location: location
  tags: tags
  kind: 'SpeechServices'
  sku: {
    name: speechSku
  }
  properties: {
    customSubDomainName: speechAccountName
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: false
  }
}

output serviceBusNamespaceName string = serviceBus.name
output serviceBusAuthRuleName string = appAuthRule.name
output analysisQueueName string = analysisQueue.name
output speechAccountName string = enableAzureSpeech ? speechAccount!.name : ''
output speechEndpoint string = enableAzureSpeech ? speechAccount!.properties.endpoint : ''
