#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILDROOT="$(cd "$1" && pwd)"
OUT="$(mkdir -p "$2" && cd "$2" && pwd)"
EXTS="$3"

VER=$("$BUILDROOT/bin/php" -n -r 'echo PHP_VERSION;')

case "$(uname -s)" in
    Linux) OS=linux ;;
    Darwin) OS=darwin ;;
    *) exit 1 ;;
esac

case "$(uname -m)" in
    x86_64|amd64) ARCH=amd64 ;;
    arm64|aarch64) ARCH=arm64 ;;
    *) exit 1 ;;
esac

PKG="php-$VER-$OS-$ARCH"
STAGE="$OUT/$PKG"

if [ -e "$STAGE" ]; then
    echo "ERROR: Stage already exists: $STAGE"
    exit 1
fi

mkdir -p "$STAGE/ext"
mkdir -p "$STAGE/share/misc/php-spx/assets"
mkdir -p "$STAGE/license"

cp "$BUILDROOT/bin/php" "$BUILDROOT/bin/php-fpm" "$STAGE/"

for EXT in xdebug mongodb spx; do
    test -s "$BUILDROOT/modules/$EXT.so"
    cp "$BUILDROOT/modules/$EXT.so" "$STAGE/ext/"
done

cp -a "$BUILDROOT/share/misc/php-spx/assets/web-ui" \
    "$STAGE/share/misc/php-spx/assets/"

cp -a "$BUILDROOT/license/." "$STAGE/license/"
# The licences of PHP and every bundled library (written by StaticPHP) must ship.
if [ -z "$(ls -A "$STAGE/license")" ]; then
    echo "ERROR: no licence files in $BUILDROOT/license" >&2
    exit 1
fi

bash "$SCRIPT_DIR/verify.sh" "$STAGE" "$EXTS"

LINE="${VER%.*}"
PROFILE="$SCRIPT_DIR/profiles/$LINE.json"

if [ ! -f "$PROFILE" ]; then
    echo "FAIL: Missing PHP source profile: $PROFILE" >&2
    exit 1
fi

python3 "$SCRIPT_DIR/verify-profile.py" "$STAGE" "$PROFILE"


python3 - "$STAGE" "$VER" "$OS" "$ARCH" "$EXTS" <<'PY'
import json
import sys
import subprocess
from pathlib import Path

stage, ver, osn, arch, exts = sys.argv[1:]
stage = Path(stage)
shared = {}

for ext in ["xdebug", "mongodb", "spx"]:
    directive = "zend_extension" if ext == "xdebug" else "extension"
    shared[ext] = subprocess.check_output([
        str(stage / "php"), "-n",
        "-d", f"{directive}={stage}/ext/{ext}.so",
        "-r", f'echo phpversion("{ext}");'
    ], text=True).strip()

data = {
    "php": ver,
    "os": osn,
    "arch": arch,
    "extensions": exts.split(","),
    "shared": shared,
    "status": "test-candidate"
}

(stage / "BUILD.json").write_text(
    json.dumps(data, indent=2) + "\n"
)
PY

tar -C "$OUT" -czf "$OUT/$PKG.tar.gz" "$PKG"

gzip -t "$OUT/$PKG.tar.gz"

python3 - "$OUT" "$PKG" "$VER" "$OS" "$ARCH" <<'PY'
import json
import sys
import hashlib
from pathlib import Path

out, pkg, ver, osn, arch = sys.argv[1:]
out = Path(out)
archive = out / (pkg + ".tar.gz")

h = hashlib.sha256()
with archive.open("rb") as f:
    for chunk in iter(lambda: f.read(1048576), b""):
        h.update(chunk)

sha = h.hexdigest()

data = [{
    "path": f"php/{ver}/{osn}-{arch}/{pkg}.tar.gz",
    "file": str(archive),
    "sha256": sha,
    "meta": {
        "component": "php",
        "version": ver,
        "os": osn,
        "arch": arch,
        "format": "tar.gz",
        "strip": True,
        "upstream": "https://github.com/crazywhalecc/static-php-cli",
        "upstreamCheck": "Marsa local test build"
    }
}]

(out / "candidates.json").write_text(
    json.dumps(data, indent=2) + "\n"
)

(out / (pkg + ".tar.gz.sha256")).write_text(
    f"{sha}  {archive.name}\n"
)

print("SHA256:", sha)
PY

echo "PACKAGE SUCCESS: $OUT/$PKG.tar.gz"
