#!/bin/bash
# Register the custom search attributes the workflows need on the dev server (idempotent).
set -euo pipefail
for _ in $(seq 20); do
  have=$(/usr/local/bin/temporal operator search-attribute list 2>/dev/null) && break
  sleep 1
done
have=${have:-}
for name in MeshOfferNode MeshVolunteerNode; do
  grep -qw "$name" <<<"$have" && continue
  /usr/local/bin/temporal operator search-attribute create --name "$name" --type Keyword
done
