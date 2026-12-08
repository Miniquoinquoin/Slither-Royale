#!/bin/sh
# Build and start the whole stack: Caddy on :8080, Django (Daphne), PostgreSQL.
cd "$(dirname "$0")" && exec docker compose up --build "$@"
