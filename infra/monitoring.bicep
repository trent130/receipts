// Observability foundation: Log Analytics workspace, Application Insights and
// the operations workbook.

@description('Azure region for the monitoring resources.')
param location string

@description('Tags applied to every resource.')
param tags object

@description('Prefix for resource names (project-environment).')
param namePrefix string

@description('Log Analytics retention in days.')
@minValue(30)
@maxValue(730)
param logRetentionDays int = 30

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${namePrefix}'
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: logRetentionDays
    features: {
      enableLogAccessUsingOnlyResourcePermissions: true
    }
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-${namePrefix}'
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: workspace.id
    IngestionMode: 'LogAnalytics'
    publicNetworkAccessForIngestion: 'Enabled'
    publicNetworkAccessForQuery: 'Enabled'
  }
}

// The workbook is the operations dashboard from requirement 4.1. It is
// committed as JSON under infra/monitoring/workbook.json.
resource workbook 'Microsoft.Insights/workbooks@2022-04-01' = {
  name: guid(appInsights.id, 'receipts-operations-workbook')
  location: location
  tags: tags
  kind: 'shared'
  properties: {
    displayName: 'Receipts operations'
    serializedData: loadTextContent('./monitoring/workbook.json')
    sourceId: appInsights.id
    category: 'workbook'
  }
}

@description('Resource id of the Log Analytics workspace.')
output workspaceId string = workspace.id

@description('Name of the Log Analytics workspace.')
output workspaceName string = workspace.name

@description('Workspace customer id used by Container Apps log configuration.')
output workspaceCustomerId string = workspace.properties.customerId

@description('Resource id of Application Insights.')
output appInsightsId string = appInsights.id

@description('Name of Application Insights.')
output appInsightsName string = appInsights.name

@description('Resource id of the operations workbook.')
output workbookId string = workbook.id
