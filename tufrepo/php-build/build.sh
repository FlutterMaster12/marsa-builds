#!/usr/bin/env bash
# Builds Marsa's PHP for Linux (glibc 2.17+, no other runtime dependency) or macOS
# with StaticPHP (static-php-cli), the same tool Laravel Herd uses. Output:
#   <out>/php-<version>-<os>-<arch>.tar.gz   php, php-fpm, ext/{xdebug,mongodb,spx}.so, BUILD.json
#   <out>/candidates.json                    for "marsa-dist add" (TUF targets)
# Usage: build.sh <php line, e.g. 8.4> <out dir> [work dir]
# Needs: git, curl, Docker (Linux) or Xcode command line tools (macOS). Users need none of it.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LINE="$1"; OUT="$(mkdir -p "$2" && cd "$2" && pwd)"; WORK="${3:-$HOME/.cache/marsa-php-build}"
SPC_TAG=2.8.5
# Same extensions as the static-php.dev "bulk" builds Marsa used before, plus
# pdo_sqlite and pdo_pgsql. Shared (loadable) ones: Xdebug, MongoDB, SPX.
EXTS="apcu,bcmath,bz2,calendar,ctype,curl,dba,dom,event,exif,fileinfo,filter,ftp,gd,gmp,iconv,imagick,imap,intl,mbstring,mbregex,mysqli,mysqlnd,opcache,openssl,opentelemetry,pcntl,pdo,pdo_mysql,pdo_pgsql,pdo_sqlite,pgsql,phar,posix,protobuf,readline,redis,session,shmop,simplexml,soap,sockets,sodium,sqlite3,swoole,sysvmsg,sysvsem,sysvshm,tokenizer,xml,xmlreader,xmlwriter,xsl,zip,zlib"
SHARED="xdebug,mongodb,spx"

# Select the compile list. Diagnostic runs are deliberately non-distributable.
BUILD_EXTS="$EXTS"
DIAGNOSTIC="${MARSA_PHP86_DIAGNOSTIC:-0}"
if [ "$DIAGNOSTIC" = 1 ]; then
    if [ "$LINE" != "8.6" ] || [ "${MARSA_SOURCE_DISCOVERY:-0}" = 1 ]; then
        echo "FAIL: PHP 8.6 diagnostic requires 8.6 and is incompatible with discovery" >&2
        exit 1
    fi
    BUILD_EXTS="${EXTS/,swoole,/,}"
    if [ "$BUILD_EXTS" = "$EXTS" ] || [[ ",$BUILD_EXTS," == *,swoole,* ]]; then
        echo "FAIL: diagnostic must exclude exactly Swoole" >&2
        exit 1
    fi
    echo "DIAGNOSTIC ONLY: PHP 8.6 without Swoole; no release package"
elif [ "$DIAGNOSTIC" != 0 ]; then
    echo "FAIL: invalid diagnostic flag" >&2
    exit 1
fi
# End compile list.


case "$(uname -s)" in Linux) OS=linux ;; Darwin) OS=darwin ;; *) echo "Linux or macOS only" >&2; exit 2 ;; esac
case "$(uname -m)" in x86_64|amd64) ARCH=amd64 ;; arm64|aarch64) ARCH=arm64 ;; *) echo "unsupported arch" >&2; exit 2 ;; esac

# Stop known unsupported reviewed inputs before provisioning or downloading.
# Download-only discovery remains available to review a replacement source.
if [ "$OS" = darwin ]; then
    SOURCE_LOCK="$SCRIPT_DIR/profiles/$LINE-darwin-$ARCH-sources.json"
else
    SOURCE_LOCK="$SCRIPT_DIR/profiles/$LINE-sources.json"
fi
if [ "$LINE" = "8.6" ] && [ "${MARSA_SOURCE_DISCOVERY:-0}" != 1 ] && [ "$DIAGNOSTIC" = 0 ] && [ -f "$SOURCE_LOCK" ]; then
    python3 "$SCRIPT_DIR/php86-compat.py" preflight "$SOURCE_LOCK"
fi

WORK="$WORK/$OS-$ARCH/$LINE"
# Never share prepared source/buildroot state with a normal release build.
if [ "$DIAGNOSTIC" = 1 ]; then WORK="$WORK-diagnostic"; fi
mkdir -p "$WORK"; cd "$WORK"
if [ ! -d spc ]; then git clone -q --depth 1 -b "$SPC_TAG" https://github.com/crazywhalecc/static-php-cli spc; fi
cd spc
SPC_COMMIT=$(git rev-parse HEAD)
test "$SPC_COMMIT" = "4318ef8fa32a02460ec1554746674a7bc42b49fa"
bash "$SCRIPT_DIR/apply-patch.sh" "$PWD" "$SCRIPT_DIR/patches/swoole.patch"
bash "$SCRIPT_DIR/apply-patch.sh" "$PWD" "$SCRIPT_DIR/patches/imap-extraction.patch"

# StaticPHP 2.8.5 predates PHP 8.6. It always applies phpmicro patches to
# php-src (even though Marsa builds no micro SAPI) and picks the 8.0 variants
# for an unknown version, which fail. For 8.6: keep only the huge-page patch on
# Linux, none on macOS; and PHP 8.6 configure wants --enable-pic, not --with-pic.
if [ "$LINE" = "8.6" ]; then
    sed -i.bak -e 's/^SPC_MICRO_PATCHES=cli_checks,disable_huge_page$/SPC_MICRO_PATCHES=disable_huge_page_84/' \
        -e 's/^SPC_MICRO_PATCHES=cli_checks,macos_iconv$/SPC_MICRO_PATCHES=/' \
        -e '/^SPC_CMD_PREFIX_PHP_CONFIGURE=/s/ --with-pic"$/ --enable-pic"/' config/env.ini
    rm -f config/env.ini.bak
    # Swoole also contributes --with-pic independently of the configure prefix.
    SWOOLE_BUILDER=src/SPC/builder/extension/swoole.php
    sed -i.bak 's/ --enable-swoole-coro-time --with-pic/ --enable-swoole-coro-time --enable-pic/' "$SWOOLE_BUILDER"
    rm -f "$SWOOLE_BUILDER.bak"
    grep -q -- ' --enable-swoole-coro-time --enable-pic' "$SWOOLE_BUILDER"
    if grep -q -- ' --with-pic' "$SWOOLE_BUILDER"; then
        echo "FAIL: obsolete PHP 8.6 PIC option in Swoole builder" >&2
        exit 1
    fi
    grep -q '^SPC_MICRO_PATCHES=disable_huge_page_84$' config/env.ini
    grep -q '^SPC_MICRO_PATCHES=$' config/env.ini
    ! grep -q -- '--with-pic"$' config/env.ini
fi

if [ "$OS" = linux ] && [ "$LINE" = "8.1" ]; then
    bash "$SCRIPT_DIR/apply-patch.sh" "$PWD" \
        "$SCRIPT_DIR/patches/mongodb-gnu17.patch"
fi

if [ "$OS" = linux ]; then
  SPC=bin/spc-gnu-docker            # CentOS 7 container: binaries run on glibc >= 2.17
else
  [ -x bin/php ] || bin/setup-runtime   # php and composer for StaticPHP itself, in spc/bin
  export PATH="$PWD/bin:$PATH"
  [ -d vendor ] || bin/php bin/composer install --no-dev -q
  SPC=bin/spc
  $SPC doctor --auto-fix            # build tools via Homebrew on the build machine only
fi

# Newest release of the line, and its SHA-256, from php.net (verified below).
PROFILE="$SCRIPT_DIR/profiles/$LINE.json"
test -f "$PROFILE"

PINNED=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["php_version"])' "$PROFILE")

REL=$(curl -fsSL "https://www.php.net/releases/?json&version=$PINNED")
VER=$(printf '%s' "$REL" | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])')
SRC_SHA=$(printf '%s' "$REL" | python3 -c 'import json,sys
for s in json.load(sys.stdin)["source"]:
    if s["filename"].endswith(".tar.xz"): print(s["sha256"])')

test "$VER" = "$PINNED"

# Load the version-specific source profile.
PROFILE="$SCRIPT_DIR/profiles/$LINE.json"

if [ ! -f "$PROFILE" ]; then
    echo "ERROR: Missing source profile for PHP $LINE" >&2
    exit 1
fi

OVERRIDE_TEXT=$(python3 - "$PROFILE" <<'PROFILE_PY'
import json
import sys

data = json.load(open(sys.argv[1]))

for name, url in data["source_overrides"].items():
    print(f"--custom-url={name}:{url}")
PROFILE_PY
)

OVERRIDES=()
while IFS= read -r arg; do
    [ -z "$arg" ] || OVERRIDES+=("$arg")
done <<< "$OVERRIDE_TEXT"

# Keep macOS 8.4 mirror sources aligned with the verified Linux build.
if [ "$OS" = darwin ]; then
    MIRROR=https://dl.static-php.dev/static-php-cli/deps/spc-download-mirror
    OVERRIDES+=("--custom-url=lerc:$MIRROR/lerc/lerc-spc-mirror.tar.gz")
    OVERRIDES+=("--custom-url=libjxl:$MIRROR/libjxl/libjxl-spc-mirror.txz")
    OVERRIDES+=("--custom-url=liblz4:https://github.com/lz4/lz4/releases/download/v1.11.1/lz4-1.11.1.tar.gz")
    OVERRIDES+=("--custom-url=xz:https://github.com/tukaani-project/xz/releases/download/v5.8.4/xz-5.8.4.tar.xz")

fi

# Avoid repeated GNU directory-listing timeouts; retain strict source verification.
# ftp.gnu.org itself, not ftpmirror.gnu.org: that redirects to a random volunteer
# mirror, and one served a certificate for another host (curl rightly refused).
if [ "$OS" = darwin ] && [ -f "$SCRIPT_DIR/profiles/$LINE-darwin-$ARCH-sources.json" ]; then
    GNU_URLS=$(python3 - "$SCRIPT_DIR/profiles/$LINE-darwin-$ARCH-sources.json" <<'GNU_PY'
import json, sys
sources = json.load(open(sys.argv[1]))
for name in ("libiconv", "gmp", "ncurses", "gettext", "libunistring", "libidn2", "readline"):
    if name in sources:
        directory = "libidn" if name == "libidn2" else name
        print("--custom-url=" + name + ":https://ftp.gnu.org/gnu/" + directory + "/" + sources[name]["filename"])
GNU_PY
)
    while IFS= read -r arg; do
        [ -z "$arg" ] || OVERRIDES+=("$arg")
    done <<< "$GNU_URLS"
fi

# The reviewed source lock of THIS platform was selected above. Every source
# is verified against it (set, type, filename, SHA-256, Git commit, clean tree).
# StaticPHP fetches many sources at "latest", so any upstream release breaks the
# reviewed lock. Fetch each one as the exact file the lock names instead.
if [ -f "$SOURCE_LOCK" ]; then
    python3 "$SCRIPT_DIR/pin-sources.py" "$SOURCE_LOCK" config/source.json "$SCRIPT_DIR/profiles/$LINE.json"
fi
if [ ! -f "$SOURCE_LOCK" ] && [ "${MARSA_SOURCE_DISCOVERY:-0}" != 1 ]; then
    echo "ERROR: Missing reviewed platform source lock: $SOURCE_LOCK" >&2
    exit 1
fi

# Use only the documented upstream PHP 8.6 SPX source for the diagnostic.
# Create a distinct derived lock; the release locks and checksum checks stay unchanged.
if [ "$DIAGNOSTIC" = 1 ]; then
    DIAGNOSTIC_LOCK="$PWD/marsa-php86-diagnostic-sources.json"
    python3 "$SCRIPT_DIR/php86-compat.py" diagnostic-spx-lock "$SOURCE_LOCK" config/source.json "$DIAGNOSTIC_LOCK"
    SOURCE_LOCK="$DIAGNOSTIC_LOCK"
fi

# Drop cached downloads that are not the reviewed file (for example an alternative
# mirror used after a dropped connection), so they are fetched again from the source.
REVIEWED="$SOURCE_LOCK"
# The Linux build runs StaticPHP in Docker as root: give the cached files back to
# this user so they can be checked and removed.
if [ "$OS" = linux ] && [ -d downloads ] && [ ! -w downloads/.lock.json ] && command -v docker >/dev/null; then
    docker run --rm -v "$PWD/downloads:/d" alpine:3 chown -R "$(id -u):$(id -g)" /d
fi
if [ -f "$REVIEWED" ] && [ -f downloads/.lock.json ]; then
    python3 - "$REVIEWED" <<'PRUNE_PY'
import hashlib, json, sys
from pathlib import Path
reviewed = json.load(open(sys.argv[1]))
p = Path("downloads/.lock.json")
lock = json.loads(p.read_text())
for name, got in list(lock.items()):
    want = reviewed.get(name)
    if name in ("frankenphp", "php-src") or not want or want["type"] != "archive" or got.get("source_type") != "archive":
        continue
    f = Path("downloads") / got["filename"]
    ok = got["filename"] == want["filename"] and f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == want["sha256"]
    if not ok:
        print("re-download:", name)
        f.unlink(missing_ok=True)
        del lock[name]
p.write_text(json.dumps(lock, indent=2) + "\n")
PRUNE_PY
fi

# SPC_NO_ALT=1: never take an alternative mirror; a failed file stays missing and the
# next run downloads only what is missing.
$SPC download --with-php="$VER" \
    --for-extensions="$EXTS,$SHARED" \
    "${OVERRIDES[@]}" \
    --retry="${SPC_RETRY:-3}" ${SPC_NO_ALT:+--no-alt}

if [ "$OS" = darwin ]; then
    (
        cd downloads
        printf '%s\n' \
          '61ff6ee5a66e531da2bea3ae58b27f82f4d518f3a68800d6e213b4e451e8de98  lerc-spc-mirror.tar.gz' \
          '0e4b6b447bfacb769cc2c28a393e4751c1601d3a4a4082a1aa4af9e05287a1b9  libjxl-spc-mirror.txz' |
          shasum -a 256 -c -
    )
fi

# FrankenPHP: restore the vendored reviewed archive when this platform's lock pins it.
FRANKEN=php-frankenphp-caddy-v1.14.0-0-g30c6bb7.tar.gz
FRANKEN_SHA=6516f08125f0a71d07c612314af23b3a23d6a79d1af8d3696d2baae06de7c559
if [ -f "$SOURCE_LOCK" ] && python3 - "$SOURCE_LOCK" "$FRANKEN" "$FRANKEN_SHA" <<'NEED_PY'
import json, sys
e = json.load(open(sys.argv[1])).get("frankenphp") or {}
sys.exit(0 if e.get("filename") == sys.argv[2] and e.get("sha256") == sys.argv[3] else 1)
NEED_PY
then
    cp "$SCRIPT_DIR/vendor-sources/$FRANKEN" "downloads/$FRANKEN"
    (cd downloads; printf '%s  %s\n' "$FRANKEN_SHA" "$FRANKEN" | shasum -a 256 -c -)
    python3 - "$FRANKEN" <<'FRANKEN_PY'
import json, sys
from pathlib import Path
p = Path("downloads/.lock.json")
d = json.loads(p.read_text())
d["frankenphp"] = {"source_type": "archive", "filename": sys.argv[1], "hash": "dcdbf155555d65b3a3002691ce03fbdb807b0392", "move_path": None, "lock_as": 1}
p.write_text(json.dumps(d, indent=2) + "\n")
FRANKEN_PY
fi

# libaom is a Git source: check out the commit this platform's reviewed lock pins
# (no hardcoded commit; verify-sources.py checks it again with a clean tree).
if [ -f "$SOURCE_LOCK" ]; then
    AOM_COMMIT=$(python3 - "$SOURCE_LOCK" <<'AOM_LOCK_PY'
import json, re, sys
e = json.load(open(sys.argv[1])).get("libaom") or {}
c = e.get("commit", "")
print(c if e.get("type") == "git" and re.fullmatch(r"[0-9a-f]{40}", c) else "")
AOM_LOCK_PY
)
    if [ -n "$AOM_COMMIT" ] && [ -d downloads/libaom ]; then
        git -C downloads/libaom fetch --depth 1 origin "$AOM_COMMIT"
        git -C downloads/libaom checkout --detach "$AOM_COMMIT"
        python3 - "$AOM_COMMIT" <<'AOM_PY'
import json, sys
from pathlib import Path
p = Path("downloads/.lock.json")
d = json.loads(p.read_text())
assert d["libaom"]["source_type"] == "git"
d["libaom"]["hash"] = sys.argv[1]
p.write_text(json.dumps(d, indent=2) + "\n")
AOM_PY
    fi
fi

if [ "$OS" = darwin ]; then
    # macOS download overrides (lz4, xz): the same files as the macOS lock pins.
    (
        cd downloads
        printf '%s\n' \
          '683fed08a844ad012196381e40badf80c0bbe4962959761416d41c9e67d77ec7  lz4-1.11.1.tar.gz' \
          '4ce24038fd4221e0d13bc1a2de7a4db56e90b92b3bf75321f6c14be73f65de4b  xz-5.8.4.tar.xz' |
          shasum -a 256 -c -
    )
fi

CHECKSUMS="$SCRIPT_DIR/profiles/$LINE-overrides.sha256"

if [ ! -f "$CHECKSUMS" ]; then
    echo "ERROR: Missing source checksums" >&2
    exit 1
fi

(
    cd downloads
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum -c "$CHECKSUMS"
    else
        shasum -a 256 -c "$CHECKSUMS"
    fi
)

TARBALL=$(python3 -c '
import json
d = json.load(open("downloads/.lock.json"))["php-src"]
assert d["source_type"] == "archive"
print("downloads/" + d["filename"])
')

if [ "$TARBALL" != "downloads/php-$VER.tar.xz" ]; then
    echo "Unexpected PHP source: $TARBALL" >&2
    exit 1
fi

GOT=$( (sha256sum "$TARBALL" 2>/dev/null || shasum -a 256 "$TARBALL") | cut -d' ' -f1)

if [ -z "$SRC_SHA" ] || [ "$GOT" != "$SRC_SHA" ]; then
    echo "PHP source SHA256 mismatch" >&2
    exit 1
fi

SRC_CHECK="php-src $VER archive sha256 matches php.net"
echo "PASS: $SRC_CHECK"

# Discovery is download-only; its output is NOT an approved source lock.
if [ "${MARSA_SOURCE_DISCOVERY:-0}" = 1 ]; then
    python3 - "$PWD/downloads" "$OUT/$LINE-$OS-$ARCH-candidate.json" <<'PY'
import hashlib, json, subprocess, sys
from pathlib import Path
root = Path(sys.argv[1]).resolve()
result = {}
for name, entry in sorted(json.loads((root / ".lock.json").read_text()).items()):
    kind = entry["source_type"]
    if kind == "archive":
        path = root / entry["filename"]
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        result[name] = {"type": kind, "filename": entry["filename"], "sha256": digest}
    elif kind == "git":
        path = root / entry["dirname"]
        commit = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
        if subprocess.check_output(["git", "-C", str(path), "status", "--porcelain", "--untracked-files=all"], text=True).strip():
            sys.exit("Dirty source: " + name)
        result[name] = {"type": kind, "dirname": entry["dirname"], "commit": commit}
    else:
        sys.exit("Unsupported source: " + name)
Path(sys.argv[2]).write_text(json.dumps(result, indent=2) + "\n")
PY
    cp downloads/.lock.json "$OUT/download-lock.json"
    echo "UNREVIEWED SOURCE CANDIDATE ONLY; no build or package"
    exit 0
fi

python3 "$SCRIPT_DIR/verify-sources.py" "$PWD/downloads" "$SOURCE_LOCK"

# Extract sources before applying the c-client patch.

$SPC extract php-src,imap --source-only

case "$LINE" in
  8.4|8.5|8.6)
    $SPC extract ext-imap --source-only
    ;;
esac

test -f source/php-src/ext/imap/config.m4
test -f source/imap/src/osdep/unix/ssl_unix.c

# Docker extraction may create root-owned source files.
if [ "$OS" = linux ] && [ ! -w source/imap/src/osdep/unix/ssl_unix.c ]; then
    sudo chown -R "$(id -u):$(id -g)" "$PWD/source/imap"
fi


bash "$SCRIPT_DIR/apply-patch.sh" \
  "$PWD/source/imap" \
  "$SCRIPT_DIR/patches/imap-c-client.patch"

# Only patch verified, extracted Event sources; keep the archive and lock intact.
if [ "$LINE" = "8.6" ]; then
    $SPC extract ext-event --source-only
    EVENT_ROOT="$PWD/source/php-src/ext/event"
    if [ "$OS" = linux ] && [ ! -w "$EVENT_ROOT/php8/src/util.h" ]; then
        sudo chown -R "$(id -u):$(id -g)" "$EVENT_ROOT"
    fi
    python3 "$SCRIPT_DIR/php86-compat.py" event "$SOURCE_LOCK" "$EVENT_ROOT"
fi

if [ "$DIAGNOSTIC" = 1 ]; then
    # The full set was downloaded and verified, including the unused Swoole archive.
    # Patch only the reviewed extension versions, after archive verification.
    $SPC extract ext-imagick,ext-imap,protobuf,redis,xdebug --source-only
    if [ "$OS" = linux ]; then
        for source in php-src/ext/imagick php-src/ext/imap php-src/ext/protobuf php-src/ext/redis xdebug; do
            if [ ! -w "$PWD/source/$source/config.m4" ]; then
                sudo chown -R "$(id -u):$(id -g)" "$PWD/source/$source"
            fi
        done
    fi
    python3 "$SCRIPT_DIR/php86-compat.py" diagnostic "$SOURCE_LOCK" "$PWD/source"
fi

$SPC build "$BUILD_EXTS" --build-cli --build-fpm --build-shared="$SHARED"

if [ "$DIAGNOSTIC" = 1 ]; then
    # Run native CLI/FPM checks without creating a distribution candidate.
    bash "$SCRIPT_DIR/diagnostic-smoke.sh" "$PWD/buildroot" "$BUILD_EXTS" | tee "$OUT/diagnostic-smoke.txt"
    echo "DIAGNOSTIC COMPLETE: no release package" | tee -a "$OUT/diagnostic-smoke.txt"
    exit 0
fi

# Package and verify the compiled PHP distribution.
bash "$SCRIPT_DIR/package.sh" "$PWD/buildroot" "$OUT" "$EXTS"
