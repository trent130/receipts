// Receipts Azure deployment (spec 07). Deploy with `azd up` from this directory
// or `az deployment group create` after confirming access (task 1).
//
// Composition: monitoring -> network -> data -> messaging -> ai -> apps.
// Every resource is tagged project=receipts; every service authenticates with a
// managed identity; no keys or connection strings are stored in app settings.

targetScope = 'resourceGroup'

@description('Azure region for all resources.')
param location string = resourceGroup().location

@description('Short environment name used in resource names.')
@minLength(2)
@maxLength(8)
param environmentName string = 'dev'

@description('Project name used in resource names and the required project tag.')
param projectName string = 'receipts'

@description('Deploy only the API and web apps and the events hub to prove the deployment path early.')
param helloWorld bool = false

@description('Deployment name for the Analyst model.')
param modelAnalystDeployment string = 'analyst'

@description('Deployment name for the Narrator model.')
param modelNarratorDeployment string = 'narrator'

@description('Deployment name for the Judge model.')
param modelJudgeDeployment string = 'judge'

@description('Deployment name for the Translator model.')
param modelTranslatorDeployment string = 'translator'

@description('Foundry model deployments to create: { deploymentName, modelName, modelVersion, format, skuName, capacity }.')
param modelDeployments array = []

@description('Monthly budget in USD for the cost alert.')
@minValue(1)
param budgetAmountUsd int = 100

@description('Email addresses notified by the budget alert. Empty disables notifications (the budget still exists).')
param budgetContactEmails array = []

@description('First day of the budget period (yyyy-MM-dd). The default is the first day of the current month.')
param budgetStartDate string = utcNow('yyyy-MM-01')

@description('UPN of the Entra ID user who administers Postgres. Empty means the post-deploy script configures the administrator.')
param postgresAdminPrincipalName string = ''

@description('Object id of the Postgres Entra administrator. Required together with the UPN.')
param postgresAdminObjectId string = ''

@description('Entra principal type of the Postgres administrator.')
@allowed([
  'User'
  'Group'
  'ServicePrincipal'
])
param postgresAdminPrincipalType string = 'User' 

@description('Extra tags merged with the required project tag.')
param tags object = {}

var suffix = '${projectName}-${environmentName}'
var resourceTags = union(tags, {
  project: projectName
  environment: environmentName
})

module monitoring './monitoring.bicep' = {
  name: 'monitoring'
  params: {
    location: location
    tags: resourceTags
    namePrefix: suffix
  }
}

module network './network.bicep' = {
  name: 'network'
  params: {
    location: location
    tags: resourceTags
    namePrefix: suffix
  }
}

module data './data.bicep' = {
  name: 'data'
  params: {
    location: location
    tags: resourceTags
    namePrefix: suffix
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    dataSubnetId: network.outputs.dataSubnetId
    postgresPrivateDnsZoneId: network.outputs.postgresPrivateDnsZoneId
    postgresAdminPrincipalName: postgresAdminPrincipalName
    postgresAdminObjectId: postgresAdminObjectId
    postgresAdminPrincipalType: postgresAdminPrincipalType
  }
}

module messaging './messaging.bicep' = {
  name: 'messaging'
  params: {
    location: location
    tags: resourceTags
    namePrefix: suffix
    helloWorld: helloWorld
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
  }
}

module ai './ai.bicep' = {
  name: 'ai'
  params: {
    location: location
    tags: resourceTags
    namePrefix: suffix
    modelDeployments: modelDeployments
  }
}

module apps './apps.bicep' = {
  name: 'apps'
  params: {
    location: location
    tags: resourceTags
    namePrefix: suffix
    helloWorld: helloWorld
    containerAppsSubnetId: network.outputs.containerAppsSubnetId
    logAnalyticsWorkspaceName: monitoring.outputs.workspaceName
    logAnalyticsCustomerId: monitoring.outputs.workspaceCustomerId
    appInsightsResourceId: monitoring.outputs.appInsightsId
    appInsightsName: monitoring.outputs.appInsightsName
    eventHubNamespace: messaging.outputs.namespaceHostName
    eventHubNamespaceName: messaging.outputs.namespaceName
    keyVaultName: data.outputs.keyVaultName
    keyVaultUri: data.outputs.keyVaultUri
    postgresHost: data.outputs.postgresHost
    postgresDatabaseName: data.outputs.postgresDatabaseName
    checkpointStorageAccountName: data.outputs.storageAccountName
    checkpointStorageAccountUrl: data.outputs.storageAccountUrl
    foundryAccountName: ai.outputs.accountName
    foundryProjectEndpoint: ai.outputs.projectEndpoint
    modelAnalystDeployment: modelAnalystDeployment
    modelNarratorDeployment: modelNarratorDeployment
    modelJudgeDeployment: modelJudgeDeployment
    modelTranslatorDeployment: modelTranslatorDeployment
  }
}

// Cost control: a monthly budget with an 80% actual-spend alert. Budgets accept
// contact emails; empty means the alert is created without notifications.
resource budget 'Microsoft.Consumption/budgets@2024-08-01' = {
  name: 'budget-${suffix}'
  properties: {
    category: 'Cost'
    amount: budgetAmountUsd
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: budgetStartDate
    }
    notifications: empty(budgetContactEmails) ? {} : {
      Actual_GreaterThan_80_Percent: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 80
        thresholdType: 'Actual'
        contactEmails: budgetContactEmails
        contactRoles: [
          'Owner'
        ]
      }
    }
  }
}

@description('Public base URL of the API.')
output apiBaseUrl string = apps.outputs.apiBaseUrl

@description('Public URL of the web app (empty in the hello-world slice).')
output webUrl string = apps.outputs.webUrl

@description('Container registry login server used by azd.')
output acrLoginServer string = apps.outputs.acrLoginServer

@description('Resource id of the Container Apps environment.')
output containerAppsEnvironmentId string = apps.outputs.environmentId

@description('Event Hubs namespace host name.')
output eventHubNamespace string = messaging.outputs.namespaceHostName

@description('Foundry project endpoint.')
output foundryProjectEndpoint string = ai.outputs.projectEndpoint

@description('Postgres host name.')
output postgresHost string = data.outputs.postgresHost

@description('Key Vault URI.')
output keyVaultUri string = data.outputs.keyVaultUri

@description('Client id of the shared app identity.')
output appIdentityClientId string = apps.outputs.appIdentityClientId

@description('Object id of the shared app identity, used to register the Postgres role.')
output appIdentityPrincipalId string = apps.outputs.appIdentityPrincipalId
