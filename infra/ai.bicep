// AI foundation: Foundry (Azure AI Services) account, one Foundry project and
// the model deployments named by configuration.

@description('Azure region for the Foundry account.')
param location string

@description('Tags applied to every resource.')
param tags object

@description('Prefix for resource names (project-environment).')
param namePrefix string

@description('Model deployments to create. Names come from configuration; do not assume a model is available in a region.')
param modelDeployments array = []

// Cognitive Services account names and custom subdomains are globally unique.
var accountName = 'ai-${toLower(namePrefix)}-${uniqueString(resourceGroup().id)}'

resource aiAccount 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: accountName
  location: location
  tags: tags
  kind: 'AIServices'
  sku: {
    name: 'S0'
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    customSubDomainName: accountName
    allowProjectManagement: true
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
    networkAcls: {
      defaultAction: 'Allow'
    }
  }
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: aiAccount
  name: 'foundry-${namePrefix}'
  location: location
  tags: tags
  properties: {}
}

resource deployments 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = [for model in modelDeployments: {
  parent: aiAccount
  name: model.deploymentName
  sku: {
    name: model.skuName
    capacity: model.capacity
  }
  properties: {
    model: {
      format: model.format
      name: model.modelName
      version: model.modelVersion
    }
  }
}]

@description('Name of the Foundry account.')
output accountName string = aiAccount.name

@description('Resource id of the Foundry account.')
output accountId string = aiAccount.id

@description('Endpoint of the Foundry project.')
output projectEndpoint string = 'https://${aiAccount.properties.customSubDomainName}.services.ai.azure.com/api/projects/${project.name}'

@description('Deployment names created in the Foundry account.')
output deploymentNames array = [for model in modelDeployments: model.deploymentName]
