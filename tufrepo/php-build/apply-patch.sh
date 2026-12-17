#!/usr/bin/env bash
set -euo pipefail

TARGET="$1"
PATCH="$2"

if git -C "$TARGET" apply --check "$PATCH" 2>/dev/null; then
    git -C "$TARGET" apply "$PATCH"
    echo "PASS: Applied $(basename "$PATCH")"
elif git -C "$TARGET" apply --reverse --check "$PATCH" 2>/dev/null; then
    echo "PASS: Already applied $(basename "$PATCH")"
else
    echo "FAIL: Cannot apply $PATCH" >&2
    exit 1
fi
