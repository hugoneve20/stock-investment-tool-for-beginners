#!/usr/bin/env bash
# Packages shopify-theme/ into an uploadable Shopify theme .zip
#
#   ./build-shopify-theme.sh
#   -> dist/investment-intelligence-theme.zip
#
# Upload in Shopify admin: Online Store > Themes > Add theme > Upload zip file.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$ROOT/shopify-theme"
OUT="$ROOT/dist/investment-intelligence-theme.zip"

[ -d "$SRC" ] || { echo "error: $SRC not found" >&2; exit 1; }

mkdir -p "$ROOT/dist"
rm -f "$OUT"

# Shopify expects the theme folders (assets/, config/, layout/, ...) at the zip root.
( cd "$SRC" && zip -r -q -X "$OUT" . -x '.*' -x '__MACOSX/*' -x '*/.DS_Store' -x '.DS_Store' )

echo "Built $OUT"
unzip -l "$OUT" | tail -n 1
