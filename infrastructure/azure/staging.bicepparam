using 'main.bicep'

param environment = 'staging'
param entraClientId = readEnvironmentVariable('ENTRA_CLIENT_ID')
param administratorObjectId = readEnvironmentVariable('ADMINISTRATOR_OBJECT_ID')
param contactEmail = readEnvironmentVariable('CONTACT_EMAIL')
param postgresAdminPassword = readEnvironmentVariable('POSTGRES_ADMIN_PASSWORD')
param githubRepository = readEnvironmentVariable('GITHUB_REPOSITORY', '')

// Check that your region offers these models and versions, and when they are retired:
//   az cognitiveservices model list --location <region> --output table
param chatModel = { name: readEnvironmentVariable('CHAT_MODEL'), version: readEnvironmentVariable('CHAT_MODEL_VERSION'), sku: 'GlobalStandard', capacity: 50 }
param embeddingModel = { name: 'text-embedding-3-large', version: '1', sku: 'Standard', capacity: 50 }

// The smallest sizes that work. Not for real use.
param apiManagementTier = 'Developer'
param searchTier = 'basic'
param nodeSize = 'Standard_D2s_v5'
param minimumNodes = 2
param maximumNodes = 3
param postgresSize = 'Standard_B1ms'
param highlyAvailable = false
