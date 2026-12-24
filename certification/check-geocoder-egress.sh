#!/usr/bin/env bash
# usage: check-geocoder-egress.sh CONTAINER...
# The candidate logs every outbound HttpClient request URI, so its log shows any call to a public geocoder.
set -euo pipefail

(( $# > 0 )) || { echo '::error::No candidate container was named.'; exit 2; }

log="$(mktemp)"
trap 'rm -f "${log}"' EXIT
result=0
for container in "$@"; do
  if ! docker logs "${container}" > "${log}" 2>&1 || [[ ! -s "${log}" ]]; then
    echo "::error::The log of ${container} cannot be read, so public geocoder traffic cannot be excluded."
    result=1
    continue
  fi
  matched=0
  grep -Eiq 'openstreetmap\.org|nominatim\.' "${log}" || matched=$?
  case "${matched}" in
    0) echo "::error::${container} contacted a public geocoder during certification."; result=1 ;;
    1) ;;
    *) echo "::error::The log of ${container} could not be searched."; result=1 ;;
  esac
done
exit "${result}"
