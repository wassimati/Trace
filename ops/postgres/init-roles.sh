#!/bin/sh
# Runs once on first start of the compose PostgreSQL container.
set -eu
psql -v ON_ERROR_STOP=1 -U postgres \
  -v migrator_password="$TRACE_MIGRATOR_PASSWORD" -v app_password="$TRACE_APP_PASSWORD" \
  -f /opt/trace/roles.sql
