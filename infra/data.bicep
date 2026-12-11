// Data foundation: VNet-integrated Postgres (Entra-only auth), Key Vault with
// RBAC authorization, and the checkpoint storage account used by Event Hubs
// consumer groups. No keys or connection strings are stored anywhere.

@description('Azure region for the data resources.')
param location string

@description('Tags applied to every resource.')
param tags object

@description('Prefix for resource names (project-environment).')
param namePrefix string

@description('Resource id of the Log Analytics workspace for diagnostic settings.')
param logAnalyticsWorkspaceId string

@description('Resource id of the Postgres delegated subnet.')
param dataSubnetId string

@description('Resource id of the Postgres private DNS zone.')
param postgresPrivateDnsZoneId string

@description('UPN of the Entra ID user who administers Postgres. Empty means the post-deploy script configures the administrator.')
param postgresAdminPrincipalName string = ''

@description('Object id of the Postgres Entra administrator. Required together with the UPN; empty disables the resource.')
param postgresAdminObjectId string = ''

@description('Entra principal type of the Postgres administrator.')
@allowed([
  'User'
  'Group'
  'ServicePrincipal'
])
param postgresAdminPrincipalType string = 'User' 

@description('Postgres compute SKU name (smallest burstable SKU by default).')
param postgresSkuName string = 'Standard_B1ms'

@description('Postgres compute SKU tier.')
@allowed([
  'Burstable'
  'GeneralPurpose'
  'MemoryOptimized'
])
param postgresSkuTier string = 'Burstable'

@description('Postgres storage size in GB.')
param postgresStorageGb int = 32

@description('Postgres major version.')
param postgresVersion string = '16'

@description('Key Vault soft-delete retention in days.')
@minValue(7)
@maxValue(90)
param keyVaultSoftDeleteRetentionDays int = 7

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: 'pg-${namePrefix}-${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  sku: {
    name: postgresSkuName
    tier: postgresSkuTier
  }
  properties: {
    version: postgresVersion
    authConfig: {
      activeDirectoryAuth: 'Enabled'
      passwordAuth: 'Disabled'
      tenantId: tenant().tenantId
    }
    storage: {
      storageSizeGB: postgresStorageGb
      autoGrow: 'Enabled'
    }
    backup: {
      backupRetentionDays: 7
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: {
      mode: 'Disabled'
    }
    network: {
      delegatedSubnetResourceId: dataSubnetId
      privateDnsZoneArmResourceId: postgresPrivateDnsZoneId
    }
    maintenanceWindow: {
      customWindow: 'Disabled'
    }
  }
}

resource postgresDatabase 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: postgres
  name: 'receipts'
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

// Optional Entra administrator for Postgres. When the UPN is not supplied the
// administrator is created by infra/scripts/postdeploy.py with the operator's
// own identity.
resource postgresAdmin 'Microsoft.DBforPostgreSQL/flexibleServers/administrators@2022-12-01' = if (!empty(postgresAdminPrincipalName) && !empty(postgresAdminObjectId)) {
  parent: postgres
  name: postgresAdminObjectId
  properties: {
    principalType: empty(postgresAdminPrincipalType) ? 'User' : postgresAdminPrincipalType
    principalName: postgresAdminPrincipalName
    tenantId: tenant().tenantId
  }
}

resource postgresDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'diag-postgres'
  scope: postgres
  properties: {
    workspaceId: logAnalyticsWorkspaceId
    logs: [
      {
        category: 'PostgreSQLLogs'
        enabled: true
      }
    ]
    metrics: [
      {
        category: 'AllMetrics'
        enabled: true
      }
    ]
  }
}

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: 'kv-${namePrefix}-${substring(uniqueString(resourceGroup().id), 0, 3)}'
  location: location
  tags: tags
  properties: {
    sku: {
      family: 'A'
      name: 'standard'
    }
    tenantId: tenant().tenantId
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: keyVaultSoftDeleteRetentionDays
    purgeProtectionEnabled: false
    publicNetworkAccess: 'Enabled'
    networkAcls: {
      defaultAction: 'Allow'
      bypass: 'AzureServices'
    }
  }
}

resource keyVaultDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'diag-keyvault'
  scope: keyVault
  properties: {
    workspaceId: logAnalyticsWorkspaceId
    logs: [
      {
        category: 'AuditEvent'
        enabled: true
      }
    ]
    metrics: [
      {
        category: 'AllMetrics'
        enabled: true
      }
    ]
  }
}

// Checkpoint storage for Event Hubs consumer groups. Shared key access is
// disabled; services authenticate with their managed identity.
resource checkpointStorage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'st${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    publicNetworkAccess: 'Enabled'
    supportsHttpsTrafficOnly: true
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: checkpointStorage
  name: 'default'
}

resource checkpointContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'checkpoints'
  properties: {
    publicAccess: 'None'
  }
}

@description('Fully qualified Postgres server name.')
output postgresHost string = postgres.properties.fullyQualifiedDomainName

@description('Postgres database name.')
output postgresDatabaseName string = postgresDatabase.name

@description('Resource id of the Postgres server.')
output postgresId string = postgres.id

@description('Resource id of Key Vault.')
output keyVaultId string = keyVault.id

@description('Name of Key Vault.')
output keyVaultName string = keyVault.name

@description('URI of Key Vault.')
output keyVaultUri string = keyVault.properties.vaultUri

@description('Resource id of the checkpoint storage account.')
output storageAccountId string = checkpointStorage.id

@description('Blob endpoint of the checkpoint storage account.')
output storageAccountUrl string = checkpointStorage.properties.primaryEndpoints.blob

@description('Name of the checkpoint storage account.')
output storageAccountName string = checkpointStorage.name
