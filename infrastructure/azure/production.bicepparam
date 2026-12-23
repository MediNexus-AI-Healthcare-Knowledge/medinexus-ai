using 'main.bicep'

param environment = 'production'
param entraClientId = readEnvironmentVariable('ENTRA_CLIENT_ID')
param administratorObjectId = readEnvironmentVariable('ADMINISTRATOR_OBJECT_ID')
param contactEmail = readEnvironmentVariable('CONTACT_EMAIL')
param postgresAdminPassword = readEnvironmentVariable('POSTGRES_ADMIN_PASSWORD')
param githubRepository = readEnvironmentVariable('GITHUB_REPOSITORY', '')

// Check that your region offers these models and versions, and when they are retired:
//   az cognitiveservices model list --location <region> --output table
param chatModel = { name: readEnvironmentVariable('CHAT_MODEL'), version: readEnvironmentVariable('CHAT_MODEL_VERSION'), sku: 'GlobalStandard', capacity: 50 }
param embeddingModel = { name: 'text-embedding-3-large', version: '1', sku: 'Standard', capacity: 50 }

param apiManagementTier = 'StandardV2'
param searchTier = 'standard'
param nodeSize = 'Standard_D4s_v5'
param minimumNodes = 3
param maximumNodes = 8
param postgresSize = 'Standard_D2ds_v5'
param highlyAvailable = true
