#!/usr/bin/env bash
set -euo pipefail
view() {
  curl -sf -X POST http://kibana:5601/api/data_views/data_view -H 'kbn-xsrf: setup' -H 'Content-Type: application/json' \
    -d "{\"override\": true, \"data_view\": {\"id\": \"$1\", \"name\": \"$2\", \"title\": \"$3\", \"timeFieldName\": \"@timestamp\"}}" >/dev/null
  echo "added: $2"
}
view medinexus-logs "MediNexus logs" "logs-medinexus-*"
view medinexus-traces "MediNexus traces" "traces-*"
