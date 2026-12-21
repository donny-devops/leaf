#!/usr/bin/env bash
# Bring up the LEAF demo stack and wait for all services to be healthy.
set -euo pipefail
cd "$(dirname "$0")/.."

# n8n's encryption key has no built-in default; create a random one once and
# keep it in .env (gitignored) so stored n8n credentials stay readable.
if [[ -z "${N8N_ENCRYPTION_KEY:-}" ]] && ! grep -qsE '^N8N_ENCRYPTION_KEY=.+' .env; then
  echo "generating N8N_ENCRYPTION_KEY in .env"
  key_line="N8N_ENCRYPTION_KEY=$(openssl rand -hex 32)"
  if grep -qs '^N8N_ENCRYPTION_KEY=$' .env; then
    # .env copied from .env.example: fill in the empty entry.
    sed -i.bak "s/^N8N_ENCRYPTION_KEY=\$/${key_line}/" .env && rm -f .env.bak
  else
    if [[ -s .env && -n "$(tail -c1 .env)" ]]; then echo >> .env; fi
    echo "$key_line" >> .env
  fi
fi

docker compose up -d --build

echo "waiting for leaf-core..."
until curl -sf http://localhost:8000/health >/dev/null 2>&1; do sleep 2; done
echo "waiting for mock-agents..."
until curl -sf http://localhost:8100/health >/dev/null 2>&1; do sleep 2; done
echo "waiting for n8n (first boot can take a minute)..."
until curl -sf http://localhost:5678/healthz >/dev/null 2>&1; do sleep 3; done

echo "all services healthy:"
echo "  leaf-core   http://localhost:8000"
echo "  mock-agents http://localhost:8100"
echo "  n8n         http://localhost:5678"
