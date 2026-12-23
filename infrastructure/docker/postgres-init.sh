#!/bin/bash
# Runs once, when the database is first created, here and in Azure. Gives each service its own login and schema.
# Running it again sets the passwords again and changes nothing else.
set -euo pipefail

for service in identity documents chat workflow audit; do
  variable="$(echo "$service" | tr '[:lower:]' '[:upper:]')_DB_PASSWORD"
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v name="mnx_$service" -v schema="$service" -v password="${!variable:?$variable is not set}" <<'SQL'
select format('create role %I login', :'name') where not exists (select from pg_roles where rolname = :'name') \gexec
alter role :"name" password :'password';
-- Azure's administrator is not a superuser, and may create a schema only for a role it belongs to.
grant :"name" to current_user;
create schema if not exists :"schema" authorization :"name";
SQL
done

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -c "revoke create on schema public from public;"
