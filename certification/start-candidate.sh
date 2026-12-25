#!/usr/bin/env bash
# usage: start-candidate.sh OPTIONS_ENV_FILE
# Boots the exact candidate image as `honua-server` on an empty honua_test database and waits until it is ready.
set -euo pipefail

options_env_file="$1"
: "${SERVER_IMAGE:?}" "${HONUA_CERT_DB_PASSWORD:?}" "${HONUA_CERT_KMS_ENV_FILE:?}" "${HONUA_MCP_LOCATION_ENV_FILE:?}"
master_key="$(head -c 32 /dev/urandom | base64)"
salt="$(head -c 16 /dev/urandom | base64)"

# The corpus proves anonymous handshake, empty anonymous catalog and per-call refusal, so
# run the documented open-discovery mode rather than the Production 401-at-initialize default.
docker run -d --name honua-server --network host \
  -e ASPNETCORE_ENVIRONMENT=Production \
  -e Licensing__Mode=Disabled \
  -e Mcp__RequireAuthForDiscovery=false \
  --env-file "${HONUA_CERT_KMS_ENV_FILE}" \
  -e Jobs__RequireDurableStore=true \
  -e ConnectionStrings__DefaultConnection="Host=localhost;Database=honua_test;Username=honua;Password=${HONUA_CERT_DB_PASSWORD};Application Name=honua-mcp-cert-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}" \
  -e Security__ConnectionEncryption__MasterKey="${master_key}" \
  -e Security__ConnectionEncryption__Salt="${salt}" \
  -e HONUA_ADMIN_PASSWORD="Ci-Protocol-Api-Key-2026!" \
  -e Kestrel__Endpoints__Http__Url="http://+:8080" \
  -e Kestrel__Endpoints__Http__Protocols="Http1" \
  --env-file "${options_env_file}" --env-file "${HONUA_MCP_LOCATION_ENV_FILE}" "${SERVER_IMAGE}"
for _ in $(seq 1 60); do
  [[ "$(curl -s --max-time 5 -o /dev/null -w '%{http_code}' http://localhost:8080/healthz/ready || true)" == 200 ]] && exit 0
  if [[ "$(docker inspect -f '{{.State.Running}}' honua-server 2>/dev/null || true)" != true ]]; then
    echo '::error::Honua server container exited before becoming ready.'
    break
  fi
  sleep 3
done
docker logs honua-server || true
exit 1
