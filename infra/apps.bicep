// Application foundation: container registry, Container Apps environment and
// one app per service, each with its own managed identity. Role assignments are
// data-plane only (Event Hubs, Key Vault, storage, registry, monitoring, AI).

@description('Azure region.')
param location string

@description('Tags applied to every resource.')
param tags object

@description('Prefix for resource names (project-environment).')
param namePrefix string

@description('Deploy only the API and web apps, for the hello-world deployment slice.')
param helloWorld bool = false

@description('Resource id of the Container Apps infrastructure subnet.')
param containerAppsSubnetId string

@description('Name of the Log Analytics workspace (for the shared-key lookup used by the environment).')
param logAnalyticsWorkspaceName string

@description('Workspace customer id for Container Apps log configuration.')
param logAnalyticsCustomerId string

@description('Resource id of Application Insights (telemetry endpoint for apps).')
param appInsightsResourceId string

@description('Name of Application Insights (scope of the metrics publisher role).')
param appInsightsName string

@description('Fully qualified Event Hubs namespace host name.')
param eventHubNamespace string

@description('Name of the Event Hubs namespace.')
param eventHubNamespaceName string

@description('Name of Key Vault.')
param keyVaultName string

@description('URI of Key Vault.')
param keyVaultUri string

@description('Fully qualified Postgres host name.')
param postgresHost string

@description('Postgres database name.')
param postgresDatabaseName string

@description('Name of the checkpoint storage account.')
param checkpointStorageAccountName string

@description('Blob endpoint of the checkpoint storage account.')
param checkpointStorageAccountUrl string

@description('Name of the Foundry account.')
param foundryAccountName string

@description('Endpoint of the Foundry project.')
param foundryProjectEndpoint string

@description('Placeholder image used until azd deploys the real service images.')
param placeholderImage string = 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest'

@description('Deployment name for the Analyst model.')
param modelAnalystDeployment string

@description('Deployment name for the Narrator model.')
param modelNarratorDeployment string

@description('Deployment name for the Judge model.')
param modelJudgeDeployment string

@description('Deployment name for the Translator model.')
param modelTranslatorDeployment string

@description('Minimum replicas for the API (kept warm).')
@minValue(1)
param apiMinReplicas int = 1

@description('Maximum replicas for worker services.')
@minValue(1)
param workerMaxReplicas int = 3

@description('LLM client mode in the cloud (live models through Foundry).')
@allowed([
  'live'
  'record'
  'replay'
])
param llmMode string = 'live'

var apiSpec = {
  name: 'api'
  ingress: true
  external: true
  targetPort: 8000
  minReplicas: apiMinReplicas
  maxReplicas: 5
  topic: ''
  consumerGroup: ''
}

var workerSpecs = [
  {
    name: 'web'
    ingress: true
    external: true
    targetPort: 80
    minReplicas: 0
    maxReplicas: 3
    topic: ''
    consumerGroup: ''
  }
  {
    // The generator has no ingress and no Event Hubs lag of its own, so it
    // must stay warm: a zero-replica app with no trigger could never start.
    name: 'generator'
    ingress: false
    external: false
    targetPort: 8000
    minReplicas: 1
    maxReplicas: workerMaxReplicas
    topic: ''
    consumerGroup: ''
  }
  {
    name: 'stats'
    ingress: false
    external: false
    targetPort: 8000
    minReplicas: 0
    maxReplicas: workerMaxReplicas
    topic: 'events'
    consumerGroup: 'stats'
  }
  {
    name: 'verifier'
    ingress: false
    external: false
    targetPort: 8000
    minReplicas: 0
    maxReplicas: workerMaxReplicas
    topic: 'claims'
    consumerGroup: 'verifier'
  }
  {
    name: 'agents'
    ingress: false
    external: false
    targetPort: 8000
    minReplicas: 0
    maxReplicas: workerMaxReplicas
    topic: 'snapshots'
    consumerGroup: 'agents'
  }
  {
    name: 'overlay'
    ingress: false
    external: false
    targetPort: 8000
    minReplicas: 0
    maxReplicas: workerMaxReplicas
    topic: 'claims'
    consumerGroup: 'overlay'
  }
]

// workerSpecs[0] is web; it stays in the hello slice so app[1] always exists.
var services = concat([apiSpec], helloWorld ? [workerSpecs[0]] : workerSpecs)

var commonEnv = [
  {
    name: 'MODE'
    value: 'azure'
  }
  {
    name: 'LLM_MODE'
    value: llmMode
  }
  {
    name: 'TELEMETRY_EXPORTER'
    value: 'azure_monitor'
  }
  {
    name: 'APPLICATIONINSIGHTS_RESOURCE_ID'
    value: appInsightsResourceId
  }
  {
    name: 'EVENTHUB_NAMESPACE'
    value: eventHubNamespace
  }
  {
    name: 'CHECKPOINT_STORAGE_ACCOUNT_URL'
    value: checkpointStorageAccountUrl
  }
  {
    name: 'POSTGRES_HOST'
    value: postgresHost
  }
  {
    name: 'POSTGRES_DATABASE'
    value: postgresDatabaseName
  }
  {
    // The runtime role mapped to this identity's object id by postdeploy.py.
    name: 'POSTGRES_USER'
    value: 'receipts_app'
  }
  {
    name: 'KEYVAULT_URI'
    value: keyVaultUri
  }
  {
    name: 'FOUNDRY_PROJECT_ENDPOINT'
    value: foundryProjectEndpoint
  }
  {
    name: 'MODEL_ANALYST'
    value: modelAnalystDeployment
  }
  {
    name: 'MODEL_NARRATOR'
    value: modelNarratorDeployment
  }
  {
    name: 'MODEL_JUDGE'
    value: modelJudgeDeployment
  }
  {
    name: 'MODEL_TRANSLATOR'
    value: modelTranslatorDeployment
  }
]

// Data-plane role definition ids.
var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var keyVaultSecretsUserRole = '4633458b-17de-408a-b874-0445c86b69e6'
var eventHubsSenderRole = '2b629674-e913-4c01-ae53-ef4638d8f975'
var eventHubsReceiverRole = 'a638d3c7-ab3a-418d-83e6-5f17a39d4fde'
var storageBlobDataContributorRole = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
var monitoringMetricsPublisherRole = '3913510d-42f4-4e42-8a64-420c390055eb'
var azureAiDeveloperRole = '64702f94-c441-49e6-a78b-ef80e0188fee'
var cognitiveServicesOpenAiUserRole = '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'

resource acr 'Microsoft.ContainerRegistry/registries@2023-11-01-preview' = {
  name: 'acr${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: 'Enabled'
  }
}

resource logWorkspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: logAnalyticsWorkspaceName
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' existing = {
  name: appInsightsName
}

resource eventHubNamespaceResource 'Microsoft.EventHub/namespaces@2024-01-01' existing = {
  name: eventHubNamespaceName
}

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

resource checkpointStorage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: checkpointStorageAccountName
}

resource foundryAccount 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: foundryAccountName
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${namePrefix}'
  location: location
  tags: tags
  properties: {
    vnetConfiguration: {
      infrastructureSubnetId: containerAppsSubnetId
      internal: false
    }
    appLogsConfiguration: {
      logAnalyticsConfiguration: {
        customerId: logAnalyticsCustomerId
        sharedKey: logWorkspace.listKeys().primarySharedKey
      }
    }
    zoneRedundant: false
  }
}

// One identity for all container apps. The Postgres runtime role
// (receipts_app) is mapped to this identity's object id by the post-deploy
// script with pgaadauth_create_principal_with_oid, and every service connects
// as the same role, matching the grants in 002_grants.sql.
resource appIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-${namePrefix}-app'
  location: location
  tags: tags
}

module app './containerApp.bicep' = [for (svc, i) in services: {
  name: 'app-${svc.name}'
  params: {
    name: 'ca-${svc.name}-${namePrefix}'
    location: location
    tags: union(tags, {
      'azd-service-name': svc.name
    })
    environmentId: environment.id
    acrLoginServer: acr.properties.loginServer
    identityId: appIdentity.id
    image: placeholderImage
    ingressEnabled: svc.ingress
    external: svc.external
    targetPort: svc.targetPort
    minReplicas: svc.minReplicas
    maxReplicas: svc.maxReplicas
    scaleTopic: svc.topic
    consumerGroup: svc.consumerGroup
    eventHubNamespace: eventHubNamespace
    env: concat(commonEnv, [
      {
        name: 'AZURE_CLIENT_ID'
        value: appIdentity.properties.clientId
      }
      {
        name: 'OTEL_SERVICE_NAME'
        value: svc.name
      }
    ])
  }
}]

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, acrPullRole, appIdentity.id)
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource keyVaultSecretsUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(keyVault.id, keyVaultSecretsUserRole, appIdentity.id)
  scope: keyVault
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', keyVaultSecretsUserRole)
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource eventHubsSender 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(eventHubNamespaceResource.id, eventHubsSenderRole, appIdentity.id)
  scope: eventHubNamespaceResource
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', eventHubsSenderRole)
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource eventHubsReceiver 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(eventHubNamespaceResource.id, eventHubsReceiverRole, appIdentity.id)
  scope: eventHubNamespaceResource
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', eventHubsReceiverRole)
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource storageBlobDataContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(checkpointStorage.id, storageBlobDataContributorRole, appIdentity.id)
  scope: checkpointStorage
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', storageBlobDataContributorRole)
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource monitoringMetricsPublisher 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(appInsights.id, monitoringMetricsPublisherRole, appIdentity.id)
  scope: appInsights
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', monitoringMetricsPublisherRole)
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource azureAiDeveloper 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundryAccount.id, azureAiDeveloperRole, appIdentity.id)
  scope: foundryAccount
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', azureAiDeveloperRole)
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource cognitiveServicesOpenAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundryAccount.id, cognitiveServicesOpenAiUserRole, appIdentity.id)
  scope: foundryAccount
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesOpenAiUserRole)
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

@description('Public base URL of the API.')
output apiBaseUrl string = 'https://${app[0].outputs.fqdn}'

// services[1] is web: apiSpec is first and workerSpecs[0] is web. The
// check_bicep web-url rule fails if the service order changes.
@description('Public URL of the web app, empty in the hello-world slice.')
output webUrl string = helloWorld ? '' : 'https://${app[1].outputs.fqdn}'

@description('ACR login server.')
output acrLoginServer string = acr.properties.loginServer

@description('Resource id of the Container Apps environment.')
output environmentId string = environment.id

@description('Client id of the shared app identity (AZURE_CLIENT_ID).')
output appIdentityClientId string = appIdentity.properties.clientId

@description('Object id of the shared app identity (Postgres Entra principal).')
output appIdentityPrincipalId string = appIdentity.properties.principalId
