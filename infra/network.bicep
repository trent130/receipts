// Network foundation: one VNet with a Container Apps subnet, a Postgres
// delegated subnet and a private-endpoint subnet, plus the Postgres private DNS
// zone used by the VNet-integrated database.

@description('Azure region for the virtual network.')
param location string

@description('Tags applied to every resource.')
param tags object

@description('Prefix for resource names (project-environment).')
param namePrefix string

@description('Address space of the virtual network.')
param vnetAddressPrefix string = '10.42.0.0/16'

@description('Subnet delegated to Microsoft.App/environments (must be /23 or larger).')
param containerAppsSubnetPrefix string = '10.42.0.0/23'

@description('Subnet delegated to the Postgres flexible server.')
param dataSubnetPrefix string = '10.42.2.0/24'

@description('Subnet reserved for private endpoints.')
param privateEndpointsSubnetPrefix string = '10.42.3.0/24'

@description('Private DNS zone attached to the Postgres flexible server.')
param postgresPrivateDnsZoneName string = 'privatelink.postgres.database.azure.com'

resource vnet 'Microsoft.Network/virtualNetworks@2023-11-01' = {
  name: 'vnet-${namePrefix}'
  location: location
  tags: tags
  properties: {
    addressSpace: {
      addressPrefixes: [vnetAddressPrefix]
    }
  }
}

resource containerAppsSubnet 'Microsoft.Network/virtualNetworks/subnets@2023-11-01' = {
  parent: vnet
  name: 'snet-containerapps'
  properties: {
    addressPrefix: containerAppsSubnetPrefix
    delegations: [
      {
        name: 'Microsoft.App/environments'
        properties: {
          serviceName: 'Microsoft.App/environments'
        }
      }
    ]
  }
}

resource dataSubnet 'Microsoft.Network/virtualNetworks/subnets@2023-11-01' = {
  parent: vnet
  name: 'snet-data'
  properties: {
    addressPrefix: dataSubnetPrefix
    delegations: [
      {
        name: 'Microsoft.DBforPostgreSQL/flexibleServers'
        properties: {
          serviceName: 'Microsoft.DBforPostgreSQL/flexibleServers'
        }
      }
    ]
  }
}

resource privateEndpointsSubnet 'Microsoft.Network/virtualNetworks/subnets@2023-11-01' = {
  parent: vnet
  name: 'snet-privateendpoints'
  properties: {
    addressPrefix: privateEndpointsSubnetPrefix
  }
}

resource postgresPrivateDnsZone 'Microsoft.Network/privateDnsZones@2020-06-01' = {
  name: postgresPrivateDnsZoneName
  location: 'global'
  tags: tags
}

resource postgresPrivateDnsLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = {
  parent: postgresPrivateDnsZone
  name: 'link-${namePrefix}'
  location: 'global'
  tags: tags
  properties: {
    registrationEnabled: false
    virtualNetwork: {
      id: vnet.id
    }
  }
}

@description('Resource id of the Container Apps infrastructure subnet.')
output containerAppsSubnetId string = containerAppsSubnet.id

@description('Resource id of the Postgres delegated subnet.')
output dataSubnetId string = dataSubnet.id

@description('Resource id of the private-endpoint subnet.')
output privateEndpointsSubnetId string = privateEndpointsSubnet.id

@description('Resource id of the Postgres private DNS zone.')
output postgresPrivateDnsZoneId string = postgresPrivateDnsZone.id

@description('Resource id of the virtual network.')
output vnetId string = vnet.id
