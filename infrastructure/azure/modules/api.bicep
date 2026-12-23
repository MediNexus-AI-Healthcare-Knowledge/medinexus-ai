param name string
param location string
param tags object
param tier string
param contactEmail string
param subnetId string
param gatewayUrl string
param entraClientId string

resource service 'Microsoft.ApiManagement/service@2024-05-01' = {
  name: name
  location: location
  tags: tags
  sku: { name: tier, capacity: 1 }
  properties: {
    publisherName: 'MediNexus AI'
    publisherEmail: contactEmail
    virtualNetworkType: 'External'
    virtualNetworkConfiguration: { subnetResourceId: subnetId }
  }
}

resource tenantValue 'Microsoft.ApiManagement/service/namedValues@2024-05-01' = {
  parent: service
  name: 'tenant-id'
  properties: { displayName: 'tenant-id', value: tenant().tenantId }
}

resource clientValue 'Microsoft.ApiManagement/service/namedValues@2024-05-01' = {
  parent: service
  name: 'client-id'
  properties: { displayName: 'client-id', value: entraClientId }
}

// The page and its API share one address, so one entry passes everything to the gateway in the cluster.
resource application 'Microsoft.ApiManagement/service/apis@2024-05-01' = {
  parent: service
  name: 'medinexus'
  properties: {
    displayName: 'MediNexus AI'
    path: ''
    protocols: ['https']
    serviceUrl: gatewayUrl
    subscriptionRequired: false
  }

  resource operations 'operations' = [
    for method in ['GET', 'POST', 'PUT', 'PATCH', 'DELETE']: {
      name: toLower(method)
      properties: { displayName: method, method: method, urlTemplate: '/*' }
    }
  ]

  resource policy 'policies' = {
    name: 'policy'
    properties: { format: 'rawxml', value: loadTextContent('api-policy.xml') }
    dependsOn: [tenantValue, clientValue]
  }
}

output url string = service.properties.gatewayUrl
