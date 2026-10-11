#!/usr/bin/env bash
# Upload dist/ as a new version of the private Kaggle dataset <user>/gemma4-agent.
# The first run creates the dataset (private by default); later runs add versions.
# Usage: scripts/push_kaggle.sh "what changed"
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIST="$ROOT/dist"
KUSER="${KUSER:-while404}"
SLUG="${SLUG:-gemma4-agent}"
ID="$KUSER/$SLUG"
MSG="${1:-$(git -C "$ROOT" log -1 --pretty=%s 2>/dev/null || echo update)}"

command -v kaggle >/dev/null || { echo "kaggle CLI not found. Run: uv tool install kaggle"; exit 1; }
[ -f "$DIST/submission.zip" ] || { echo "No dist/submission.zip. Run: uv run scripts/pack.py"; exit 1; }

# The TEST notebook reads the dev set from the dataset too
if [ -f "$ROOT/data/dev_set.txt" ]; then cp "$ROOT/data/dev_set.txt" "$DIST/"; fi

cat > "$DIST/dataset-metadata.json" <<EOF
{"title": "$SLUG", "id": "$ID", "licenses": [{"name": "other"}]}
EOF

head -3 "$DIST/BUILD_INFO.txt"
if kaggle datasets status "$ID" >/dev/null 2>&1; then
  kaggle datasets version -p "$DIST" -m "$MSG"
else
  echo "Dataset $ID not found; creating it (private)."
  kaggle datasets create -p "$DIST"
fi

echo
echo "Pushed. In each notebook, update the $SLUG input to the newest version before running,"
echo "and check that it prints the same build as above."
