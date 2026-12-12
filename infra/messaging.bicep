// Messaging foundation: one Event Hubs namespace with one hub per pipeline
// topic, a consumer group per consuming service, Entra-only auth and
// match_id-based partitioning (the producer sets the partition key).

@description('Azure region for the Event Hubs namespace.')
param location string

@description('Tags applied to every resource.')
param tags object

@description('Prefix for resource names (project-environment).')
param namePrefix string

@description('Deploy only the events hub, for the hello-world deployment slice.')
param helloWorld bool = false

@description('Resource id of the Log Analytics workspace for diagnostic settings.')
param logAnalyticsWorkspaceId string

@description('Partitions per hub. Partition key is match_id, so one match maps to one partition.')
@minValue(1)
@maxValue(32)
param partitionCount int = 2

@description('Message retention in days (Standard tier supports 1 day by default).')
@minValue(1)
@maxValue(7)
param messageRetentionDays int = 1

// Topic -> services that consume it. Each entry becomes a consumer group.
var allHubs = [
  {
    name: 'events'
    groups: ['stats', 'api']
  }
  {
    name: 'snapshots'
    groups: ['agents', 'overlay']
  }
  {
    // Stats threshold notices are an internal convention with no contract
    // schema; the overlay compiler is their only consumer.
    name: 'notices'
    groups: ['overlay']
  }
  {
    name: 'claims'
    groups: ['verifier', 'agents', 'overlay']
  }
  {
    name: 'verdicts'
    groups: ['agents', 'overlay']
  }
  {
    name: 'overlays'
    groups: ['api']
  }
  {
    name: 'matchstate'
    groups: ['agents', 'api']
  }
  {
    name: 'recaps'
    groups: ['api']
  }
  {
    name: 'deadletter'
    groups: []
  }
]

var hubs = helloWorld ? [allHubs[0]] : allHubs

var consumerSpecs = flatten([
  for i in range(0, length(hubs)): [
    for group in hubs[i].groups: {
      hubIndex: i
      group: group
    }
  ]
])

resource namespace 'Microsoft.EventHub/namespaces@2024-01-01' = {
  name: 'ehns-${namePrefix}-${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  sku: {
    name: 'Standard'
    tier: 'Standard'
    capacity: 1
  }
  properties: {
    disableLocalAuth: true
    isAutoInflateEnabled: false
    minimumTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    zoneRedundant: false
  }
}

resource eventHubs 'Microsoft.EventHub/namespaces/eventhubs@2024-01-01' = [for hub in hubs: {
  parent: namespace
  name: hub.name
  properties: {
    messageRetentionInDays: messageRetentionDays
    partitionCount: partitionCount
  }
}]

resource consumerGroups 'Microsoft.EventHub/namespaces/eventhubs/consumergroups@2024-01-01' = [for spec in consumerSpecs: {
  parent: eventHubs[spec.hubIndex]
  name: spec.group
}]

resource namespaceDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'diag-eventhubs'
  scope: namespace
  properties: {
    workspaceId: logAnalyticsWorkspaceId
    logs: [
      {
        category: 'OperationalLogs'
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

@description('Resource id of the Event Hubs namespace.')
output namespaceId string = namespace.id

@description('Event Hubs namespace name.')
output namespaceName string = namespace.name

@description('Fully qualified Event Hubs namespace host name.')
output namespaceHostName string = '${namespace.name}.servicebus.windows.net'

@description('Event Hub names provisioned by this module.')
output hubNames array = [for hub in hubs: hub.name]
