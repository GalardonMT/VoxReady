@description('Azure region for Azure SQL resources.')
param location string

@description('Resource tags applied to all resources.')
param tags object = {}

@description('Azure SQL logical server name (lowercase alphanumeric and hyphens, globally unique).')
param sqlServerName string

@description('Azure SQL Database name.')
param sqlDatabaseName string = 'sqldb-voxready'

@description('Azure SQL administrator login name.')
param sqlAdminLogin string = 'voxreadyadmin'

@description('Azure SQL administrator password.')
@secure()
param sqlAdminPassword string

@description('Azure SQL Database SKU name (e.g., S0 for dev/pilot, S1 for concurrent production workshops).')
@allowed(['Basic', 'S0', 'S1', 'S2', 'S3'])
param sqlSkuName string = 'S0'

@description('Azure SQL Database SKU tier.')
@allowed(['Basic', 'Standard'])
param sqlSkuTier string = 'Standard'

@description('Azure SQL Database maximum size in bytes (default 250 GiB).')
param sqlMaxSizeBytes int = 268435456000

@description('Enable zone redundancy for the database (requires compatible SKU/region).')
param zoneRedundant bool = false

resource sqlServer 'Microsoft.Sql/servers@2023-08-01-preview' = {
  name: sqlServerName
  location: location
  tags: tags
  properties: {
    administratorLogin: sqlAdminLogin
    administratorLoginPassword: sqlAdminPassword
    version: '12.0'
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
  }
}

resource allowAzureServices 'Microsoft.Sql/servers/firewallRules@2023-08-01-preview' = {
  parent: sqlServer
  name: 'AllowAllWindowsAzureIps'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

resource sqlDatabase 'Microsoft.Sql/servers/databases@2023-08-01-preview' = {
  parent: sqlServer
  name: sqlDatabaseName
  location: location
  tags: tags
  sku: {
    name: sqlSkuName
    tier: sqlSkuTier
  }
  properties: {
    collation: 'SQL_Latin1_General_CP1_CI_AS'
    maxSizeBytes: sqlMaxSizeBytes
    zoneRedundant: zoneRedundant
  }
}

output sqlServerName string = sqlServer.name
output sqlServerFqdn string = sqlServer.properties.fullyQualifiedDomainName
output sqlDatabaseName string = sqlDatabase.name
