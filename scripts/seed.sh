#!/usr/bin/env bash
# Import the LEAF loop workflow into n8n and activate it. Idempotent.
#
# Activation goes through n8n's REST API (the same path the UI toggle uses)
# because that is what registers the production webhook; the CLI publish
# command marks the workflow published but does not register webhooks.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/ensure-key.sh  # compose cannot parse the file without the key

N8N_URL="${N8N_URL:-http://localhost:5678}"
OWNER_EMAIL="${N8N_OWNER_EMAIL:-demo@leaf.local}"
OWNER_PASSWORD="${N8N_OWNER_PASSWORD:-LeafDemo12345}"
COOKIES="$(mktemp)"
trap 'rm -f "$COOKIES"' EXIT

list_workflows() { MSYS2_ARG_CONV_EXCL="*" docker compose exec -T n8n n8n list:workflow 2>/dev/null; }

if grep -q "LEAF Loop" <<<"$(list_workflows)"; then
  echo "workflow already imported — skipping import"
else
  echo "importing workflow..."
  MSYS2_ARG_CONV_EXCL="*" docker compose exec -T n8n n8n import:workflow --input=/workflows/leaf-loop.json
fi

WF_ID=$(list_workflows | grep "LEAF Loop" | head -1 | cut -d'|' -f1 | tr -d '[:space:]')
if [ -z "$WF_ID" ]; then
  echo "!! workflow not found after import"
  exit 1
fi

echo "ensuring local owner account (demo instance only)..."
if ! curl -sf -c "$COOKIES" -X POST "$N8N_URL/rest/owner/setup" -H 'content-type: application/json' \
    -d "{\"email\": \"$OWNER_EMAIL\", \"firstName\": \"Leaf\", \"lastName\": \"Demo\", \"password\": \"$OWNER_PASSWORD\"}" >/dev/null 2>&1; then
  curl -sf -c "$COOKIES" -X POST "$N8N_URL/rest/login" -H 'content-type: application/json' \
    -d "{\"emailOrLdapLoginId\": \"$OWNER_EMAIL\", \"password\": \"$OWNER_PASSWORD\"}" >/dev/null
fi

echo "activating workflow $WF_ID (registers the production webhook)..."
VER=$(curl -sf -b "$COOKIES" "$N8N_URL/rest/workflows/$WF_ID" \
  | python -c "import sys, json; d = json.load(sys.stdin); d = d.get('data', d); print(d.get('versionId', ''))")
if [ -z "$VER" ]; then
  echo "!! could not read workflow versionId"
  exit 1
fi
curl -sf -b "$COOKIES" -X POST "$N8N_URL/rest/workflows/$WF_ID/activate" \
  -H 'content-type: application/json' -d "{\"versionId\": \"$VER\"}" >/dev/null
sleep 3

echo "seeded. Run: ./scripts/demo.sh happy"
