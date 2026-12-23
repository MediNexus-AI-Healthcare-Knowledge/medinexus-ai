param prefix string
param suffix string
param location string
param tags object
param subnetId string
param serviceNames array
param nodeSize string
param minimumNodes int
param maximumNodes int
param highlyAvailable bool
param administratorObjectId string
param administratorType string
param githubRepository string
param githubEnvironment string

var roles = {
  reader: 'acdd72a7-3385-48ef-bd42-f606fba81ae7'
  acrPull: '7f951dda-4ed3-4680-a7ca-43fe172d538d'
  acrPush: '8311e382-0749-4cb8-b61a-304f252e45ec'
  networkContributor: '4d97b98b-1d4f-4787-a291-c67834d212e7'
  clusterUser: '4abbcc35-e782-43d8-92c5-2d3f1bd2253f'
  clusterAdministrator: 'b1ff04bb-8a4e-4dc4-8eb5-8693973ce19b'
}
var deploys = !empty(githubRepository)

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: prefix
  location: location
  tags: tags
  properties: { sku: { name: 'PerGB2018' }, retentionInDays: 30 }
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: replace('${prefix}${suffix}', '-', '')
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

resource clusterIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-cluster'
  location: location
  tags: tags
}

resource network 'Microsoft.Network/virtualNetworks@2024-05-01' existing = {
  name: prefix
  resource subnet 'subnets' existing = { name: 'cluster' }
}

// Lets the cluster create the internal address of the gateway.
resource clusterNetwork 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: network::subnet
  name: guid(network::subnet.id, clusterIdentity.id, roles.networkContributor)
  properties: {
    principalId: clusterIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.networkContributor)
  }
}

resource cluster 'Microsoft.ContainerService/managedClusters@2024-09-01' = {
  name: prefix
  location: location
  tags: tags
  sku: { name: 'Base', tier: highlyAvailable ? 'Standard' : 'Free' }
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${clusterIdentity.id}': {} } }
  properties: {
    dnsPrefix: prefix
    disableLocalAccounts: true
    aadProfile: { managed: true, enableAzureRBAC: true }
    oidcIssuerProfile: { enabled: true }
    securityProfile: { workloadIdentity: { enabled: true } }
    autoUpgradeProfile: { upgradeChannel: 'patch', nodeOSUpgradeChannel: 'NodeImage' }
    agentPoolProfiles: [
      {
        name: 'main'
        mode: 'System'
        vmSize: nodeSize
        osSKU: 'AzureLinux'
        enableAutoScaling: true
        minCount: minimumNodes
        maxCount: maximumNodes
        count: minimumNodes
        availabilityZones: highlyAvailable ? ['1', '2', '3'] : []
        vnetSubnetID: subnetId
      }
    ]
    networkProfile: {
      networkPlugin: 'azure'
      networkPluginMode: 'overlay'
      networkDataplane: 'cilium'
      networkPolicy: 'cilium'
      serviceCidr: '10.21.0.0/16'
      dnsServiceIP: '10.21.0.10'
    }
    addonProfiles: { omsagent: { enabled: true, config: { logAnalyticsWorkspaceResourceID: logs.id } } }
  }
  dependsOn: [clusterNetwork]
}

resource pullImages 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: registry
  name: guid(registry.id, cluster.id, roles.acrPull)
  properties: {
    principalId: cluster.properties.identityProfile.kubeletidentity.objectId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.acrPull)
  }
}

resource administrator 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: cluster
  name: guid(cluster.id, administratorObjectId, roles.clusterAdministrator)
  properties: {
    principalId: administratorObjectId
    principalType: administratorType
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.clusterAdministrator)
  }
}

// One identity for each service. The cluster vouches for the pods that run under the service's account.
resource identities 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = [
  for name in serviceNames: { name: '${prefix}-${name}', location: location, tags: tags }
]

resource federations 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = [
  for (name, index) in serviceNames: {
    parent: identities[index]
    name: 'kubernetes'
    properties: {
      issuer: cluster.properties.oidcIssuerProfile.issuerURL
      subject: 'system:serviceaccount:medinexus:${name}'
      audiences: ['api://AzureADTokenExchange']
    }
  }
]

// Lets GitHub Actions deploy without a stored password, and only from the GitHub environment of the same name.
resource github 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = if (deploys) {
  name: '${prefix}-github'
  location: location
  tags: tags

  resource federation 'federatedIdentityCredentials' = {
    name: 'github'
    properties: {
      issuer: 'https://token.actions.githubusercontent.com'
      subject: 'repo:${githubRepository}:environment:${githubEnvironment}'
      audiences: ['api://AzureADTokenExchange']
    }
  }
}

resource githubPush 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deploys) {
  scope: registry
  name: guid(registry.id, prefix, 'github', roles.acrPush)
  properties: {
    principalId: github!.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.acrPush)
  }
}

// To read the outputs of the deployment.
resource githubRead 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deploys) {
  name: guid(resourceGroup().id, prefix, 'github', roles.reader)
  properties: {
    principalId: github!.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.reader)
  }
}

resource githubDeploy 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for role in [roles.clusterUser, roles.clusterAdministrator]: if (deploys) {
    scope: cluster
    name: guid(cluster.id, prefix, 'github', role)
    properties: {
      principalId: github!.properties.principalId
      principalType: 'ServicePrincipal'
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
    }
  }
]

output clusterName string = cluster.name
output registry string = registry.properties.loginServer
output servicePrincipals array = [for (name, index) in serviceNames: identities[index].properties.principalId]
output serviceClientIds array = [for (name, index) in serviceNames: identities[index].properties.clientId]
output githubClientId string = deploys ? github!.properties.clientId : ''
