#!/usr/bin/env bash
# Vendor the canonical c4parse package into the self-contained skill folder.
# Run this after changing anything under c4parse/ so the skill stays in sync.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/skill/scripts/c4parse"
rm -rf "$DEST"
mkdir -p "$DEST"
cp -R "$ROOT/c4parse/." "$DEST/"
find "$DEST" -name '__pycache__' -type d -prune -exec rm -rf {} +
echo "Vendored c4parse -> $DEST"
