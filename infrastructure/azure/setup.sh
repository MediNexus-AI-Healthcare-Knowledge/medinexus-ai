#!/usr/bin/env bash
# Runs once for each environment, after main.bicep: creates the passwords, the database logins and the access rights that
# Bicep can't create. Run it again after a failure: it keeps passwords that exist already.
# Needs az and kubectl, signed in as an administrator of the environment. This has not been run against Azure yet.
# Usage: POSTGRES_ADMIN_PASSWORD=... infrastructure/azure/setup.sh <resource group>
set -euo pipefail
cd "$(dirname "$0")/../.."
group="${1:?Name the resource group}"
: "${POSTGRES_ADMIN_PASSWORD:?Set it to the value that was used for the deployment}"

output() { az deployment group show -g "$group" -n main --query "properties.outputs.$1.value" -o tsv; }
vault="$(output keyVaultName)"
vault_id="$(az keyvault show -n "$vault" --query id -o tsv)"
server="$(output postgresServer)"

# The value of a secret is passed in a file, because other users of the computer can read the arguments of a program.
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
chmod 700 "$work"

save_secret() { # name, value
  printf '%s' "$2" > "$work/value"
  az keyvault secret set --vault-name "$vault" -n "$1" --file "$work/value" --encoding utf-8 -o none
  rm "$work/value"
}

# Each service may read its own secrets and no others.
allow() { # service, output with the client ID, secret
  local principal
  principal="$(az ad sp show --id "$(output "$2")" --query id -o tsv)"
  az role assignment create --assignee-object-id "$principal" --assignee-principal-type ServicePrincipal \
    --role "Key Vault Secrets User" --scope "$vault_id/secrets/$3" -o none
}

password() { python3 -c 'import secrets; print(secrets.token_urlsafe(32))'; }

echo "Database logins"
: > "$work/logins.env"
while read -r schema service client; do
  name="$service-database-url"
  url="$(az keyvault secret show --vault-name "$vault" -n "$name" --query value -o tsv 2>/dev/null || true)"
  if [ -z "$url" ]; then
    url="postgresql+psycopg://mnx_$schema:$(password)@$server:5432/medinexus?sslmode=require"
    save_secret "$name" "$url"
  fi
  value="${url#*://*:}"
  echo "$(echo "$schema" | tr '[:lower:]' '[:upper:]')_DB_PASSWORD=${value%%@*}" >> "$work/logins.env"
  allow "$service" "$client" "$name"
done <<'LIST'
identity identity-service identityClientId
documents document-service documentClientId
chat agent-orchestration-service agentOrchestrationClientId
workflow workflow-service workflowClientId
audit audit-evaluation-service auditEvaluationClientId
LIST

echo "Redis and the pretend payer"
key="$(az redisenterprise database list-keys -g "$group" --cluster-name "$(output redisName)" --query primaryKey -o tsv)"
save_secret agent-orchestration-service-redis-url "rediss://:$key@$(output redisHost):10000/0"
allow agent-orchestration-service agentOrchestrationClientId agent-orchestration-service-redis-url
if ! az keyvault secret show --vault-name "$vault" -n workflow-service-payer-api-key -o none 2>/dev/null; then
  save_secret workflow-service-payer-api-key "$(password)"
fi
allow workflow-service workflowClientId workflow-service-payer-api-key

echo "Database schemas"
# The database is reachable only from inside the network, so this runs in the cluster.
az aks get-credentials -g "$group" -n "$(output clusterName)" --overwrite-existing
{
  cat "$work/logins.env"
  printf 'PGHOST=%s\nPGSSLMODE=require\nPOSTGRES_DB=medinexus\nPOSTGRES_USER=medinexus_admin\nPGPASSWORD=%s\n' \
    "$server" "$POSTGRES_ADMIN_PASSWORD"
} > "$work/database.env"
clean_up() {
  kubectl -n default delete pod,secret,configmap -l medinexus/setup=database --ignore-not-found > /dev/null
}
trap 'clean_up; rm -rf "$work"' EXIT
clean_up
kubectl -n default create secret generic database-setup --from-env-file="$work/database.env"
kubectl -n default create configmap database-setup --from-file=init.sh=infrastructure/docker/postgres-init.sh
kubectl -n default label secret/database-setup configmap/database-setup medinexus/setup=database
kubectl -n default apply -f - <<'POD'
apiVersion: v1
kind: Pod
metadata: { name: database-setup, labels: { medinexus/setup: database } }
spec:
  restartPolicy: Never
  containers:
    - name: psql
      image: postgres:17-alpine
      command: [bash, /setup/init.sh]
      envFrom: [{ secretRef: { name: database-setup } }]
      volumeMounts: [{ name: setup, mountPath: /setup }]
  volumes: [{ name: setup, configMap: { name: database-setup } }]
POD
if ! kubectl -n default wait pod/database-setup --for=jsonpath='{.status.phase}'=Succeeded --timeout=180s; then
  kubectl -n default logs database-setup
  exit 1
fi

echo "The service role in Entra ID"
app="$(az ad sp show --id "$(output entraClientId)" --query id -o tsv)"
role="$(az ad sp show --id "$(output entraClientId)" --query "appRoles[?value=='service'].id | [0]" -o tsv)"
: "${role:?The app registration has no role called service. See docs/ENVIRONMENT_SETUP.md}"
# Only the Knowledge service calls another service as itself. The others pass on the user's token.
principal="$(az ad sp show --id "$(output knowledgeClientId)" --query id -o tsv)"
assignments="https://graph.microsoft.com/v1.0/servicePrincipals/$principal/appRoleAssignments"
assigned="$(az rest --url "$assignments" --query "value[?appRoleId=='$role'] | length(@)" -o tsv)"
if [ "$assigned" = 0 ]; then
  az rest --method post --url "$assignments" --headers Content-Type=application/json -o none \
    --body "{\"principalId\":\"$principal\",\"resourceId\":\"$app\",\"appRoleId\":\"$role\"}"
fi
echo "Done"
