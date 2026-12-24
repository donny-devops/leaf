#!/usr/bin/env bash
# LEAF demo driver — runs the four safeguard scenarios against the live stack.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  reset|down) ;;  # teardown needs no real key; up.sh creates one after a reset
  *) source scripts/ensure-key.sh ;;  # compose cannot parse the file without the key
esac
# Compose interpolates the whole file even for `down`; any value satisfies it there.
teardown() { N8N_ENCRYPTION_KEY="${N8N_ENCRYPTION_KEY:-unused-for-teardown}" docker compose down "$@"; }

LEAF_CORE="${LEAF_CORE:-http://localhost:8000}"
TOKEN="${LEAF_API_TOKEN:-demo-token}"
LOOP="dependency-sweeper"

# Resolve the production webhook URL from n8n's registration table — the
# registered path shape varies by activation path/version, so read it live.
_HOOK_CACHE=""
webhook_url() {
  if [ -n "${N8N_HOOK:-}" ]; then echo "$N8N_HOOK"; return; fi
  if [ -z "$_HOOK_CACHE" ]; then
    local p
    p=$(MSYS2_ARG_CONV_EXCL="*" docker compose exec -T n8n node -e \
      "const {DatabaseSync}=require('node:sqlite');const db=new DatabaseSync('/home/node/.n8n/database.sqlite',{readOnly:true});const r=db.prepare(\"SELECT webhookPath FROM webhook_entity WHERE node='Webhook' LIMIT 1\").get();console.log(r?r.webhookPath:'')" \
      2>/dev/null | tr -d '[:space:]')
    [ -n "$p" ] || { echo "!! no registered webhook found — run ./scripts/seed.sh first" >&2; return 1; }
    _HOOK_CACHE="http://localhost:5678/webhook/$p"
  fi
  echo "$_HOOK_CACHE"
}

api() {
  local method="$1" path="$2" data="${3:-}"
  if [ -n "$data" ]; then
    curl -sf -X "$method" "$LEAF_CORE$path" -H "Authorization: Bearer $TOKEN" -H 'content-type: application/json' -d "$data"
  else
    curl -sf -X "$method" "$LEAF_CORE$path" -H "Authorization: Bearer $TOKEN"
  fi
}

jget() { python -c "import sys, json; d = json.load(sys.stdin); print($1)"; }

fire() { curl -sf -X POST "$(webhook_url)" -H 'content-type: application/json' -d "$1" >/dev/null; }

pending_token() {
  api GET /state | python -c "import sys, json; g = json.load(sys.stdin)['pending_gates']; print(g[-1]['gate_token'] if g else '')"
}

wait_pending_gate() {
  local token=""
  for _ in $(seq 1 30); do
    token=$(pending_token)
    [ -n "$token" ] && { echo "$token"; return 0; }
    sleep 2
  done
  return 1
}

audit_tail() { api GET "/audit?tail=${1:-10}" | python -m json.tool; }
workspace_log() { MSYS2_ARG_CONV_EXCL="*" docker compose exec -T mock-agents git -C /workspace log --oneline | head -6; }

cmd="${1:-help}"
case "$cmd" in
  happy)
    echo ">> firing loop webhook"
    fire '{}'
    echo ">> waiting for the human approval gate..."
    token=$(wait_pending_gate) || { echo "!! no approval gate appeared — is the workflow seeded and active?"; exit 1; }
    echo ">> loop is PAUSED at the human gate"
    echo ">> gate_token=$token"
    echo ">> approve with: ./scripts/demo.sh approve"
    ;;
  approve)
    token=$(pending_token)
    [ -n "$token" ] || { echo "!! no pending gate"; exit 1; }
    echo ">> approving gate $token as ${USER:-human}"
    api POST "/loops/$LOOP/approval" "{\"gate_token\": \"$token\", \"approved\": true, \"approver\": \"${USER:-human}\"}" | python -m json.tool
    echo ">> resuming loop via webhook"
    fire "{\"gate_token\": \"$token\"}"
    sleep 8
    echo ">> workspace git log:"
    workspace_log
    echo ">> audit tail:"
    audit_tail 8
    ;;
  reject)
    echo ">> firing loop (next queued task is sabotaged — verification must fail)"
    fire '{}'
    token=$(wait_pending_gate) || { echo "!! no approval gate appeared"; exit 1; }
    echo ">> approving gate $token (human approves; verifier still gets the last word)"
    api POST "/loops/$LOOP/approval" "{\"gate_token\": \"$token\", \"approved\": true, \"approver\": \"${USER:-human}\"}" >/dev/null
    fire "{\"gate_token\": \"$token\"}"
    sleep 8
    echo ">> workspace git log (expect a revert commit on top):"
    workspace_log
    echo ">> gate check after failure (expect deny: cooldown):"
    api POST "/loops/$LOOP/gate" "{\"stage\": \"triage\", \"idempotency_key\": \"reject-gate-$(date +%s)\"}" | python -m json.tool
    ;;
  runaway)
    echo ">> simulating a runaway loop: 5000 tokens per step against the 60000/day cap"
    for i in $(seq 1 20); do
      resp=$(api POST /budget/debit "{\"loop\": \"$LOOP\", \"tokens\": 5000, \"idempotency_key\": \"runaway-$i-$(date +%s)\"}")
      ok=$(echo "$resp" | jget "d['ok']")
      remaining=$(echo "$resp" | jget "d['remaining']")
      echo "   step $i: ok=$ok remaining=$remaining"
      [ "$ok" = "False" ] && break
      sleep 1
    done
    echo ">> gate check with exhausted budget (expect deny — reason names whichever safeguard trips first):"
    api POST "/loops/$LOOP/gate" "{\"stage\": \"triage\", \"idempotency_key\": \"runaway-gate-$(date +%s)\"}" | python -m json.tool
    echo ">> NOTE: budget is now spent for today. Run './scripts/demo.sh reset' to restore the demo."
    ;;
  kill)
    api POST /kill | python -m json.tool
    echo ">> firing loop under the kill switch (expect an immediate gate deny)..."
    fire '{}'
    sleep 5
    api GET "/audit?tail=3" | python -c "import sys, json; [print('  ', e['event'], '->', e['detail']) for e in json.load(sys.stdin)['entries']]"
    echo ">> thaw with: ./scripts/demo.sh resume"
    ;;
  resume)
    api POST /resume | python -m json.tool
    ;;
  state)
    api GET /state | python -m json.tool
    ;;
  logs)
    audit_tail "${2:-20}"
    ;;
  reset)
    echo ">> wiping demo volumes and rebuilding from scratch"
    teardown -v
    ./scripts/up.sh
    ./scripts/seed.sh
    echo ">> demo reset complete"
    ;;
  down)
    teardown
    ;;
  *)
    echo "usage: $0 {happy|approve|reject|runaway|kill|resume|state|logs|reset|down}"
    exit 1
    ;;
esac
