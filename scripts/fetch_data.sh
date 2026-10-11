#!/usr/bin/env bash
# Download the competition files we need into data/ (never committed):
# HARNESS_README.md, tasks.jsonl and the sample agent (without its placeholder adapters).
# Usage: scripts/fetch_data.sh
set -euo pipefail

COMP="gemma-4-developer-agent"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$ROOT/data"
mkdir -p "$DATA"

command -v kaggle >/dev/null || { echo "kaggle CLI not found. Run: uv tool install kaggle"; exit 1; }

echo "Listing competition files (about 22 GB in total; we only fetch the small ones)..."
LIST="$DATA/.files.csv"
: > "$LIST"
TOKEN=""
while :; do  # the listing comes in pages of up to 200 files
  OUT="$(kaggle competitions files "$COMP" --csv --page-size 200 ${TOKEN:+--page-token "$TOKEN"})"
  printf '%s\n' "$OUT" | grep -v -e '^Next Page Token' -e '^name,size' >> "$LIST" || true
  TOKEN="$(printf '%s\n' "$OUT" | sed -n 's/^Next Page Token = //p')"
  [ -n "$TOKEN" ] || break
done

# The first CSV column is the file path inside the competition data
WANTED="$(cut -d, -f1 "$LIST" \
  | grep -E '(^|/)(HARNESS_README\.md|tasks\.jsonl)$|(^|/)sample_submission/' \
  | grep -v '/adapters/' || true)"

if [ -z "$WANTED" ]; then
  echo "None of the expected files were found. Full listing:"
  cat "$LIST"
  exit 1
fi

echo "$WANTED" | while IFS= read -r f; do
  dir="$DATA/$(dirname "$f")"
  base="$(basename "$f")"
  mkdir -p "$dir"
  echo "  $f"
  kaggle competitions download "$COMP" -f "$f" -p "$dir" -q
  # Kaggle sends large files zipped
  if [ -f "$dir/$base.zip" ]; then
    unzip -oq "$dir/$base.zip" -d "$dir" && rm "$dir/$base.zip"
  fi
done

echo "Done. Files in data/:"
find "$DATA" -type f ! -name '.files.csv' | sed "s|^$DATA/|  |" | sort
