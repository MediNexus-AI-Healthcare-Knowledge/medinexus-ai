#!/bin/bash
# Runs once, when the database is first created. Gives each service its own login and schema.
set -euo pipefail

for service in identity documents chat workflow audit; do
  variable="$(echo "$service" | tr '[:lower:]' '[:upper:]')_DB_PASSWORD"
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v name="mnx_$service" -v schema="$service" -v password="${!variable:?$variable is not set}" <<'SQL'
create role :"name" login password :'password';
create schema :"schema" authorization :"name";
SQL
done

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -c "revoke create on schema public from public;"
