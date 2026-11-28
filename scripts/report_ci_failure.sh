#!/bin/bash
# Keep the failing command's exit status and surface a bounded public annotation.
set -euo pipefail
label="$1"
shift
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
result=0
"$@" > "$log" 2>&1 || result=$?
cat "$log"
if [ "$result" != 0 ]; then
  detail="$(tail -c 2800 "$log")"
  detail="${detail//%/%25}"
  detail="${detail//$'\r'/%0D}"
  detail="${detail//$'\n'/%0A}"
  echo "::error title=$label::$detail"
fi
exit "$result"
