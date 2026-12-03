#!/usr/bin/env bash
# Import the LEAF loop workflow into n8n and activate it.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "importing workflow..."
docker compose exec -T n8n n8n import:workflow --input=/workflows/leaf-loop.json

echo "activating workflow(s)..."
docker compose exec -T n8n n8n update:workflow --all --active=true

echo "seeded. Fire the loop with: curl -X POST http://localhost:5678/webhook/leaf-loop -H 'content-type: application/json' -d '{}'"
