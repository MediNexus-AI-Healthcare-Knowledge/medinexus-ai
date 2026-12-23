param prefix string
param suffix string
param location string
param aiLocation string
param tags object

@description('Principal IDs of the services, in the order of main.bicep.')
param principals array

@description('name, version, sku and capacity (thousands of tokens per minute) of a model.')
param chatModel object
param embeddingModel object
param searchTier string

var roles = {
  openAiUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
  cognitiveUser: 'a97b65f3-24c7-4388-baec-2e87135dc908'
  searchData: '8ebe5a00-799e-43f5-93ac-243d3dce84a7'
  searchService: '7ca78c08-252a-4471-8644-bb5ff32d4ba0'
}
var orchestration = principals[1]
var knowledge = principals[2]
var document = principals[3]
var audit = principals[5]

resource foundry 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: '${prefix}-ai-${suffix}'
  location: aiLocation
  tags: tags
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: { customSubDomainName: '${prefix}-ai-${suffix}', disableLocalAuth: true, publicNetworkAccess: 'Enabled' }

  resource chat 'deployments' = {
    name: 'chat'
    sku: { name: chatModel.sku, capacity: chatModel.capacity }
    properties: { model: { format: 'OpenAI', name: chatModel.name, version: chatModel.version } }
  }

  // Azure creates the deployments of one account one after the other.
  resource embedding 'deployments' = {
    name: 'embedding'
    sku: { name: embeddingModel.sku, capacity: embeddingModel.capacity }
    properties: { model: { format: 'OpenAI', name: embeddingModel.name, version: embeddingModel.version } }
    dependsOn: [chat]
  }
}

resource modelUsers 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for (principal, index) in [orchestration, knowledge, audit]: {
    scope: foundry
    name: guid(foundry.id, string(index), roles.openAiUser)
    properties: {
      principalId: principal
      principalType: 'ServicePrincipal'
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.openAiUser)
    }
  }
]

resource documentIntelligence 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: '${prefix}-documents-${suffix}'
  location: location
  tags: tags
  kind: 'FormRecognizer'
  sku: { name: 'S0' }
  properties: { customSubDomainName: '${prefix}-documents-${suffix}', disableLocalAuth: true, publicNetworkAccess: 'Enabled' }
}

resource contentSafety 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: '${prefix}-safety-${suffix}'
  location: location
  tags: tags
  kind: 'ContentSafety'
  sku: { name: 'S0' }
  properties: { customSubDomainName: '${prefix}-safety-${suffix}', disableLocalAuth: true, publicNetworkAccess: 'Enabled' }
}

resource documentReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: documentIntelligence
  name: guid(documentIntelligence.id, 'document-service', roles.cognitiveUser)
  properties: {
    principalId: document
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveUser)
  }
}

resource safetyUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: contentSafety
  name: guid(contentSafety.id, 'agent-orchestration-service', roles.cognitiveUser)
  properties: {
    principalId: orchestration
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveUser)
  }
}

resource search 'Microsoft.Search/searchServices@2023-11-01' = {
  name: '${prefix}-search-${suffix}'
  location: location
  tags: tags
  sku: { name: searchTier }
  properties: { disableLocalAuth: true, semanticSearch: 'free', replicaCount: 1, partitionCount: 1 }
}

// The service contributor role lets the Knowledge service create its index.
resource searchUsers 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for role in [roles.searchData, roles.searchService]: {
    scope: search
    name: guid(search.id, 'knowledge-service', role)
    properties: {
      principalId: knowledge
      principalType: 'ServicePrincipal'
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
    }
  }
]

output modelUrl string = 'https://${foundry.properties.customSubDomainName}.openai.azure.com/openai/v1/'
output chatDeployment string = foundry::chat.name
output embeddingDeployment string = foundry::embedding.name
output searchUrl string = 'https://${search.name}.search.windows.net'
output documentIntelligenceUrl string = documentIntelligence.properties.endpoint
output contentSafetyUrl string = contentSafety.properties.endpoint
