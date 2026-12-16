#!/bin/sh
# Runs once, on first start of an empty data volume (docker-entrypoint-initdb.d).
# Creates the application's login role. It belongs to the bc_app group, which has no
# table privileges of its own: the app must SET ROLE to an agent role (see migrations 0002).
set -eu

psql -v ON_ERROR_STOP=1 \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v app_user="$APP_DB_USER" -v app_password="$APP_DB_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE bc_app NOLOGIN NOINHERIT'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'bc_app') \gexec

CREATE ROLE :"app_user" LOGIN PASSWORD :'app_password' IN ROLE bc_app;
GRANT CONNECT ON DATABASE :"DBNAME" TO :"app_user";
SQL
