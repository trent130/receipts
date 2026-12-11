// One Container App with a user-assigned identity, ACR pull by identity and a
// scale rule: Event Hubs lag for consumers, HTTP for ingress, none otherwise.

@description('Container App name (matches the azd service name through the azd-service-name tag).')
param name string

@description('Azure region.')
param location string

@description('Tags including azd-service-name.')
param tags object

@description('Resource id of the Container Apps environment.')
param environmentId string

@description('ACR login server.')
param acrLoginServer string

@description('Resource id of the user-assigned identity.')
param identityId string

@description('Container image.')
param image string

@description('Expose HTTP ingress.')
param ingressEnabled bool = false

@description('Expose ingress externally.')
param external bool = false

@description('Container port for ingress.')
param targetPort int = 8000

@description('Minimum replicas. Zero for workers, one or more for the API.')
@minValue(0)
param minReplicas int = 0

@description('Maximum replicas.')
@minValue(1)
param maxReplicas int = 3

@description('Event Hub consumed by this app, used by the KEDA scale rule. Empty disables it.')
param scaleTopic string = ''

@description('Consumer group used by the KEDA scale rule.')
param consumerGroup string = ''

@description('Fully qualified Event Hubs namespace for the KEDA scale rule.')
param eventHubNamespace string = ''

@description('Plain (non-secret) environment variables.')
param env array = []

@description('CPU request for the container.')
param cpu string = '0.5'

@description('Memory request for the container.')
param memory string = '1Gi'

var ingressConfig = ingressEnabled ? {
  ingress: {
    external: external
    targetPort: targetPort
    transport: 'http'
    allowInsecure: false
  }
} : {}

var httpScaleRule = {
  name: 'http'
  http: {
    metadata: {
      concurrentRequests: '50'
    }
  }
}

// KEDA Azure Event Hubs scaler. Identity-based authentication is provided by
// the scale rule identity; the checkpoint strategy defaults to the SDK
// default because no connection string is allowed.
var eventHubScaleRule = {
  name: 'eventhub-${scaleTopic}'
  custom: {
    type: 'azure-eventhub'
    identity: identityId
    metadata: {
      namespace: eventHubNamespace
      eventHubName: scaleTopic
      consumerGroup: consumerGroup
      activationMessageCount: '5'
    }
  }
}

var scaleRules = scaleTopic != '' ? [eventHubScaleRule] : (ingressEnabled ? [httpScaleRule] : [])

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: name
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identityId}': {}
    }
  }
  properties: {
    managedEnvironmentId: environmentId
    configuration: union({
      activeRevisionsMode: 'Single'
      registries: [
        {
          server: acrLoginServer
          identity: identityId
        }
      ]
    }, ingressConfig)
    template: {
      containers: [
        {
          name: 'app'
          image: image
          resources: {
            cpu: json(cpu)
            memory: memory
          }
          env: env
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: maxReplicas
        rules: scaleRules
      }
    }
  }
}

@description('Fully qualified domain name of the app ingress, empty when ingress is disabled.')
output fqdn string = ingressEnabled ? app.properties.configuration.ingress.fqdn : ''

@description('Resource id of the Container App.')
output id string = app.id
