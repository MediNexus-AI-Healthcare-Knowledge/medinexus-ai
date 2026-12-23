@minLength(5)
param prefix string
param suffix string
param location string
param tags object

@description('Principal IDs of the services, in the order of main.bicep.')
param principals array
param postgresSubnetId string
param postgresDnsZoneId string
@secure()
param postgresAdminPassword string
param postgresSize string
param highlyAvailable bool
param administratorObjectId string
param administratorType string

var roles = {
  secretsOfficer: 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'
  blobContributor: 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
  busSender: '69a216fc-b8fb-44d8-bc22-1f3c2cd27a39'
  busReceiver: '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0'
}
var orchestration = principals[1]
var knowledge = principals[2]
var document = principals[3]
var workflow = principals[4]
var audit = principals[5]

// The events of docs/MICROSERVICES.md: who sends each one, and who receives it.
var events = [
  { name: 'document.uploaded', sender: document }
  { name: 'document.processed', sender: document }
  { name: 'approval.requested', sender: workflow }
  { name: 'approval.decided', sender: workflow }
  { name: 'chat.completed', sender: orchestration }
  { name: 'knowledge.gap', sender: orchestration }
]
var subscriptions = [
  { event: 0, service: 'document-service', receiver: document }
  { event: 1, service: 'knowledge-service', receiver: knowledge }
  { event: 2, service: 'document-service', receiver: document }
  { event: 3, service: 'document-service', receiver: document }
  { event: 3, service: 'agent-orchestration-service', receiver: orchestration }
  { event: 0, service: 'audit-evaluation-service', receiver: audit }
  { event: 1, service: 'audit-evaluation-service', receiver: audit }
  { event: 2, service: 'audit-evaluation-service', receiver: audit }
  { event: 3, service: 'audit-evaluation-service', receiver: audit }
  { event: 4, service: 'audit-evaluation-service', receiver: audit }
  { event: 5, service: 'audit-evaluation-service', receiver: audit }
]

// setup.sh writes the secrets, and lets each service read only its own.
resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: '${prefix}-${suffix}'
  location: location
  tags: tags
  properties: {
    tenantId: tenant().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    enablePurgeProtection: true
  }
}

resource vaultAdministrator 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: vault
  name: guid(vault.id, administratorObjectId, roles.secretsOfficer)
  properties: {
    principalId: administratorObjectId
    principalType: administratorType
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.secretsOfficer)
  }
}

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: replace('${prefix}${suffix}', '-', '')
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: highlyAvailable ? 'Standard_ZRS' : 'Standard_LRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
  }

  resource blobs 'blobServices' = {
    name: 'default'
    properties: { deleteRetentionPolicy: { enabled: true, days: 14 } }

    resource documents 'containers' = { name: 'documents' }
  }
}

resource documentFiles 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: storage::blobs::documents
  name: guid(storage::blobs::documents.id, 'document-service', roles.blobContributor)
  properties: {
    principalId: document
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.blobContributor)
  }
}

resource bus 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = {
  name: '${prefix}-${suffix}'
  location: location
  tags: tags
  sku: { name: 'Standard', tier: 'Standard' }
  properties: { disableLocalAuth: true, minimumTlsVersion: '1.2' }
}

resource topics 'Microsoft.ServiceBus/namespaces/topics@2022-10-01-preview' = [
  for event in events: { parent: bus, name: event.name, properties: { defaultMessageTimeToLive: 'P14D' } }
]

resource senders 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for (event, index) in events: {
    scope: topics[index]
    name: guid(topics[index].id, 'sender', roles.busSender)
    properties: {
      principalId: event.sender
      principalType: 'ServicePrincipal'
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.busSender)
    }
  }
]

resource receivers 'Microsoft.ServiceBus/namespaces/topics/subscriptions@2022-10-01-preview' = [
  for item in subscriptions: {
    parent: topics[item.event]
    name: item.service
    properties: { maxDeliveryCount: 5, lockDuration: 'PT1M', deadLetteringOnMessageExpiration: true }
  }
]

resource receiverRoles 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for (item, index) in subscriptions: {
    scope: receivers[index]
    name: guid(receivers[index].id, 'receiver', roles.busReceiver)
    properties: {
      principalId: item.receiver
      principalType: 'ServicePrincipal'
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.busReceiver)
    }
  }
]

// Reachable only from inside the network.
resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: '${prefix}-${suffix}'
  location: location
  tags: tags
  sku: { name: postgresSize, tier: startsWith(postgresSize, 'Standard_B') ? 'Burstable' : 'GeneralPurpose' }
  properties: {
    version: '17'
    administratorLogin: 'medinexus_admin'
    administratorLoginPassword: postgresAdminPassword
    storage: { storageSizeGB: 32, autoGrow: 'Enabled' }
    backup: { backupRetentionDays: highlyAvailable ? 30 : 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: highlyAvailable ? 'ZoneRedundant' : 'Disabled' }
    network: { delegatedSubnetResourceId: postgresSubnetId, privateDnsZoneArmResourceId: postgresDnsZoneId }
  }

  resource database 'databases' = { name: 'medinexus' }
}

resource redis 'Microsoft.Cache/redisEnterprise@2025-04-01' = {
  name: '${prefix}-${suffix}'
  location: location
  tags: tags
  sku: { name: 'Balanced_B0' }
  properties: { minimumTlsVersion: '1.2', highAvailability: highlyAvailable ? 'Enabled' : 'Disabled' }

  resource database 'databases' = {
    name: 'default'
    // EnterpriseCluster gives one address, which is what the Redis client of the services expects.
    properties: {
      clientProtocol: 'Encrypted'
      port: 10000
      clusteringPolicy: 'EnterpriseCluster'
      evictionPolicy: 'VolatileLRU'
      accessKeysAuthentication: 'Enabled'
    }
  }
}

output keyVaultName string = vault.name
output keyVaultUrl string = vault.properties.vaultUri
output serviceBusNamespace string = '${bus.name}.servicebus.windows.net'
output storageUrl string = 'https://${storage.name}.blob.${az.environment().suffixes.storage}'
output postgresServer string = postgres.properties.fullyQualifiedDomainName
output redisName string = redis.name
output redisHost string = redis.properties.hostName
