#!/usr/bin/env bash
# Screenshots for the README (captures.py), written to .cache/captures. kind only: the images
# are labelled as such. Usage: captures.sh install | trace | dashboard <start> <end>
# (start and end of the run to show, in seconds since 1970).
source "$(dirname "$0")/env.sh"
cd "$ROOT"

# Used only here, so not project dependencies. For the trace screenshot (spec §10) and the GIF.
capture() {
  uv run --with playwright==1.65.2 --with pillow==13.0.0 "$@"
}

if [ "${1:-}" = install ]; then
  capture playwright install --with-deps chromium
  exit
fi
[ "$TARGET" = kind ] || { echo "Captures are for the kind cluster only." >&2; exit 1; }
require_our_cluster

forward_in_background service/grafana 13000:3000
grafana=$FORWARD_PID
forward_in_background service/jaeger 26686:16686
jaeger=$FORWARD_PID
trap 'kill "$grafana" "$jaeger" 2>/dev/null || true' EXIT

mkdir -p .cache/captures
capture python scripts/k8s/captures.py "$@"
