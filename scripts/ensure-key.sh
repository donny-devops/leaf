#!/usr/bin/env bash
# Sourced by the demo scripts before any `docker compose` call that starts or
# uses the stack. Compose refuses to parse docker-compose.yml while
# N8N_ENCRYPTION_KEY is unset (there is no public default), so make sure a key
# exists: create a random one once and keep it in .env (gitignored, mode 600)
# so the credentials n8n stores stay readable.

# An exported empty value would override .env and fail compose's check.
if [[ -n "${N8N_ENCRYPTION_KEY+x}" && -z "${N8N_ENCRYPTION_KEY//[[:space:]]/}" ]]; then
  unset N8N_ENCRYPTION_KEY
fi

# A usable entry has at least one character that is not a quote or whitespace.
_leaf_key_in_env() {
  grep -qsE "^N8N_ENCRYPTION_KEY=[\"']?[^\"'[:space:]]" .env
}

if [[ -z "${N8N_ENCRYPTION_KEY:-}" ]] && ! _leaf_key_in_env; then
  # An existing n8n volume was encrypted with the key it first started with
  # (older versions of this repo used a public built-in default). A new random
  # key would stop n8n from starting, so do not guess: tell the user.
  _leaf_project="${COMPOSE_PROJECT_NAME:-$(basename "$PWD" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9_-')}"
  if command -v docker >/dev/null 2>&1 &&
     [[ -n "$(docker volume ls -q --filter "name=^${_leaf_project}_n8n-data\$" 2>/dev/null)" ]]; then
    cat >&2 <<MSG
!! N8N_ENCRYPTION_KEY is not set, but the n8n volume ${_leaf_project}_n8n-data already exists.
   Its data was encrypted with the key n8n first started with, so a new random key
   would stop n8n from starting. Choose one:
     - ./scripts/demo.sh reset   deletes the demo volumes (stored n8n workflows and
                                 credentials included), then starts fresh with a new key
     - set N8N_ENCRYPTION_KEY in .env to the key that volume was created with
MSG
    unset _leaf_project
    return 1  # always sourced: stops the calling script under set -e
  fi
  unset _leaf_project

  echo "generating N8N_ENCRYPTION_KEY in .env"
  _leaf_key="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  # Create .env privately, or tighten an existing one, before the key goes in.
  ( umask 077 && touch .env ) && chmod 600 .env
  # Drop empty placeholder entries (blank, quoted, whitespace or CRLF only).
  if grep -qs '^N8N_ENCRYPTION_KEY=' .env; then
    sed -i.bak '/^N8N_ENCRYPTION_KEY=/d' .env && rm -f .env.bak
  fi
  if [[ -s .env && -n "$(tail -c1 .env)" ]]; then echo >> .env; fi
  echo "N8N_ENCRYPTION_KEY=${_leaf_key}" >> .env
  unset _leaf_key
fi
unset -f _leaf_key_in_env
