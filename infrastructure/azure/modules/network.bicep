param prefix string
param location string
param tags object
param delegateApiSubnet bool

// API Management needs these rules when it runs inside the network.
resource apiRules 'Microsoft.Network/networkSecurityGroups@2024-05-01' = {
  name: '${prefix}-api'
  location: location
  tags: tags
  properties: {
    securityRules: [
      {
        name: 'users'
        properties: {
          priority: 100
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefix: 'Internet'
          sourcePortRange: '*'
          destinationAddressPrefix: 'VirtualNetwork'
          destinationPortRange: '443'
        }
      }
      {
        name: 'management'
        properties: {
          priority: 110
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefix: 'ApiManagement'
          sourcePortRange: '*'
          destinationAddressPrefix: 'VirtualNetwork'
          destinationPortRange: '3443'
        }
      }
      {
        name: 'load-balancer'
        properties: {
          priority: 120
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefix: 'AzureLoadBalancer'
          sourcePortRange: '*'
          destinationAddressPrefix: 'VirtualNetwork'
          destinationPortRange: '6390'
        }
      }
    ]
  }
}

resource network 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: prefix
  location: location
  tags: tags
  properties: {
    addressSpace: { addressPrefixes: ['10.20.0.0/16'] }
    subnets: [
      { name: 'cluster', properties: { addressPrefix: '10.20.0.0/20' } }
      {
        name: 'api'
        properties: {
          addressPrefix: '10.20.16.0/24'
          networkSecurityGroup: { id: apiRules.id }
          delegations: delegateApiSubnet
            ? [{ name: 'api', properties: { serviceName: 'Microsoft.Web/serverFarms' } }]
            : []
        }
      }
      {
        name: 'postgres'
        properties: {
          addressPrefix: '10.20.17.0/28'
          delegations: [
            { name: 'postgres', properties: { serviceName: 'Microsoft.DBforPostgreSQL/flexibleServers' } }
          ]
        }
      }
    ]
  }

  resource clusterSubnet 'subnets' existing = { name: 'cluster' }
  resource apiSubnet 'subnets' existing = { name: 'api' }
  resource postgresSubnet 'subnets' existing = { name: 'postgres' }
}

resource postgresZone 'Microsoft.Network/privateDnsZones@2024-06-01' = {
  name: '${prefix}.private.postgres.database.azure.com'
  location: 'global'
  tags: tags

  resource link 'virtualNetworkLinks' = {
    name: 'network'
    location: 'global'
    properties: { registrationEnabled: false, virtualNetwork: { id: network.id } }
  }
}

output clusterSubnetId string = network::clusterSubnet.id
output apiSubnetId string = network::apiSubnet.id
output postgresSubnetId string = network::postgresSubnet.id
output postgresDnsZoneId string = postgresZone.id
