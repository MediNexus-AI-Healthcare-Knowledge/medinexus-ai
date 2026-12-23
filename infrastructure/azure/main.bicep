// Everything one environment needs. Deploy it once for staging and once for production, each in its own resource group.
// See docs/DEPLOYMENT.md. This has been compiled, but not deployed yet.

@description('Short name of the environment. It becomes part of every name.')
@allowed(['staging', 'production'])
param environment string

param location string = resourceGroup().location

@description('Region of the AI models, if they are not available in the main region.')
param aiLocation string = location

@description('Client ID of the Entra ID app registration.')
param entraClientId string

@secure()
param postgresAdminPassword string

@description('Shown by API Management as the owner of the APIs.')
param contactEmail string

@description('Object ID of the Entra ID group or user that administers the cluster and the secrets.')
param administratorObjectId string
@allowed(['Group', 'User'])
param administratorType string = 'Group'

@description('GitHub repository that may deploy, as owner/name. Empty creates no access for GitHub.')
param githubRepository string = ''

param chatModel object
param embeddingModel object

@allowed(['Developer', 'StandardV2'])
@description('Developer is far cheaper but has no uptime guarantee.')
param apiManagementTier string

@allowed(['basic', 'standard'])
param searchTier string
param nodeSize string
param minimumNodes int
param maximumNodes int
param postgresSize string
param highlyAvailable bool

var prefix = 'mnx-${environment}'
var suffix = take(uniqueString(resourceGroup().id), 6)
var tags = { application: 'medinexus', environment: environment }
var serviceNames = [
  'identity-service'
  'agent-orchestration-service'
  'knowledge-service'
  'document-service'
  'workflow-service'
  'audit-evaluation-service'
]
// The gateway's address inside the network. API Management sends requests there.
var gatewayAddress = '10.20.15.250'

module network 'modules/network.bicep' = {
  name: 'network'
  params: { prefix: prefix, location: location, tags: tags, delegateApiSubnet: apiManagementTier == 'StandardV2' }
}

module cluster 'modules/cluster.bicep' = {
  name: 'cluster'
  params: {
    prefix: prefix
    suffix: suffix
    location: location
    tags: tags
    subnetId: network.outputs.clusterSubnetId
    serviceNames: serviceNames
    nodeSize: nodeSize
    minimumNodes: minimumNodes
    maximumNodes: maximumNodes
    highlyAvailable: highlyAvailable
    administratorObjectId: administratorObjectId
    administratorType: administratorType
    githubRepository: githubRepository
    githubEnvironment: environment
  }
}

module data 'modules/data.bicep' = {
  name: 'data'
  params: {
    prefix: prefix
    suffix: suffix
    location: location
    tags: tags
    principals: cluster.outputs.servicePrincipals
    postgresSubnetId: network.outputs.postgresSubnetId
    postgresDnsZoneId: network.outputs.postgresDnsZoneId
    postgresAdminPassword: postgresAdminPassword
    postgresSize: postgresSize
    highlyAvailable: highlyAvailable
    administratorObjectId: administratorObjectId
    administratorType: administratorType
  }
}

module ai 'modules/ai.bicep' = {
  name: 'ai'
  params: {
    prefix: prefix
    suffix: suffix
    location: location
    aiLocation: aiLocation
    tags: tags
    principals: cluster.outputs.servicePrincipals
    chatModel: chatModel
    embeddingModel: embeddingModel
    searchTier: searchTier
  }
}

module api 'modules/api.bicep' = {
  name: 'api'
  params: {
    name: '${prefix}-api-${suffix}'
    location: location
    tags: tags
    tier: apiManagementTier
    contactEmail: contactEmail
    subnetId: network.outputs.apiSubnetId
    gatewayUrl: 'http://${gatewayAddress}:8080'
    entraClientId: entraClientId
  }
}

// scripts/render_kubernetes.py puts these into the Kubernetes files. None of them is a secret.
output tenantId string = tenant().tenantId
output entraClientId string = entraClientId
output applicationUrl string = api.outputs.url
output registry string = cluster.outputs.registry
output clusterName string = cluster.outputs.clusterName
output keyVaultName string = data.outputs.keyVaultName
output keyVaultUrl string = data.outputs.keyVaultUrl
output serviceBusNamespace string = data.outputs.serviceBusNamespace
output storageUrl string = data.outputs.storageUrl
output postgresServer string = data.outputs.postgresServer
output redisName string = data.outputs.redisName
output redisHost string = data.outputs.redisHost
output modelUrl string = ai.outputs.modelUrl
output chatDeployment string = ai.outputs.chatDeployment
output embeddingDeployment string = ai.outputs.embeddingDeployment
output searchUrl string = ai.outputs.searchUrl
output documentIntelligenceUrl string = ai.outputs.documentIntelligenceUrl
output contentSafetyUrl string = ai.outputs.contentSafetyUrl
output gatewayAddress string = gatewayAddress
output identityClientId string = cluster.outputs.serviceClientIds[0]
output agentOrchestrationClientId string = cluster.outputs.serviceClientIds[1]
output knowledgeClientId string = cluster.outputs.serviceClientIds[2]
output documentClientId string = cluster.outputs.serviceClientIds[3]
output workflowClientId string = cluster.outputs.serviceClientIds[4]
output auditEvaluationClientId string = cluster.outputs.serviceClientIds[5]
output githubClientId string = cluster.outputs.githubClientId
