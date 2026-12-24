#!/usr/bin/env bash
# Sourced by the demo scripts before any `docker compose` call. Compose refuses
# to parse docker-compose.yml while N8N_ENCRYPTION_KEY is unset (no public
# default), so make sure one exists first: create a random key once and keep it
# in .env (gitignored) so stored n8n credentials stay readable.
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
  unset key_line
fi
