#!/usr/bin/env bash
# Builds services that have no upstream macOS archive, for Marsa's signed downloads:
#   valkey   -> valkey-<ver>-darwin-<arch>.tar.gz  (serves the Redis and Valkey services)
#   mariadb  -> mariadb-<ver>-darwin-<arch>.tar.gz
# Each package is smoke-tested, must link only to system libraries, and comes with
# candidates.json for "marsa-dist add". Nothing is signed or published here.
# Usage: build.sh <valkey|mariadb> <version> <out dir>
# Sources are verified against sources.sha256 (reviewed pin); MariaDB also against
# the sha256sums.txt published by archive.mariadb.org. With MARSA_SOURCE_DISCOVERY=1
# the script only downloads and prints the hash to review and pin.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMP="$1"; VER="$2"; OUT="$(mkdir -p "$3" && cd "$3" && pwd)"
test "$(uname -s)" = Darwin || { echo "macOS only" >&2; exit 2; }
case "$(uname -m)" in x86_64) ARCH=amd64 ;; arm64) ARCH=arm64 ;; *) echo "unsupported arch" >&2; exit 2 ;; esac
JOBS=$(sysctl -n hw.ncpu)
WORK="${RUNNER_TEMP:-/tmp}/marsa-svc-$COMP-$VER"
rm -rf "$WORK"; mkdir -p "$WORK"; cd "$WORK"
PKG="$COMP-$VER-darwin-$ARCH"
STAGE="$WORK/$PKG"

fetch() { curl -fsSL --retry 3 -o "$2" "$1"; }
sha() { shasum -a 256 "$1" | cut -d' ' -f1; }

case "$COMP" in
valkey)
  SRC="valkey-$VER.tar.gz"
  fetch "https://github.com/valkey-io/valkey/archive/refs/tags/$VER.tar.gz" "$SRC"
  GOT=$(sha "$SRC")
  if [ "${MARSA_SOURCE_DISCOVERY:-0}" = 1 ]; then
    echo "REVIEW AND PIN in tufrepo/services-build/sources.sha256:"
    echo "$GOT  $SRC"
    exit 0
  fi
  WANT=$(awk -v f="$SRC" '$2==f {print $1}' "$SCRIPT_DIR/sources.sha256")
  test -n "$WANT" || { echo "no reviewed pin for $SRC (run with MARSA_SOURCE_DISCOVERY=1)" >&2; exit 1; }
  test "$GOT" = "$WANT" || { echo "sha256 mismatch for $SRC" >&2; exit 1; }
  echo "PASS: $SRC matches the reviewed pin"
  tar -xzf "$SRC"
  cd "valkey-$VER"
  # Local development: no TLS (it would tie the binary to Homebrew's OpenSSL).
  make -j"$JOBS" BUILD_TLS=no MALLOC=libc
  mkdir -p "$STAGE/bin"
  cp src/valkey-server src/valkey-cli "$STAGE/bin/"
  ln -sf valkey-server "$STAGE/bin/redis-server"
  ln -sf valkey-cli "$STAGE/bin/redis-cli"
  cp COPYING "$STAGE/" 2>/dev/null || cp LICENSE* "$STAGE/"   # the licence ships with the binaries
  # Smoke test
  P=$((20000 + RANDOM % 1000))
  "$STAGE/bin/valkey-server" --port "$P" --bind 127.0.0.1 --daemonize no --save "" &
  PID=$!
  for _ in $(seq 1 50); do "$STAGE/bin/valkey-cli" -p "$P" ping 2>/dev/null | grep -q PONG && break; sleep 0.2; done
  "$STAGE/bin/valkey-cli" -p "$P" set marsa ok >/dev/null
  test "$("$STAGE/bin/valkey-cli" -p "$P" get marsa)" = ok
  kill "$PID"; wait "$PID" 2>/dev/null || true
  COMPONENTS="redis valkey"
  ;;
mariadb)
  SRC="mariadb-$VER.tar.gz"
  BASE="https://archive.mariadb.org/mariadb-$VER/source"
  fetch "$BASE/$SRC" "$SRC"
  fetch "$BASE/sha256sums.txt" sums.txt
  WANT=$(awk -v f="$SRC" '{n=$2; sub(/^\*/,"",n); sub(/^\.\//,"",n)} n==f {print $1}' sums.txt)
  GOT=$(sha "$SRC")
  test -n "$WANT" && test "$GOT" = "$WANT" || { echo "sha256 mismatch for $SRC (archive.mariadb.org: $WANT)" >&2; exit 1; }
  echo "PASS: $SRC matches sha256sums.txt from archive.mariadb.org"
  # The reviewed pin must agree too: a change on the mirror alone is not enough.
  PIN=$(awk -v f="$SRC" '$2==f {print $1}' "$SCRIPT_DIR/sources.sha256")
  if [ "${MARSA_SOURCE_DISCOVERY:-0}" != 1 ]; then
    test -n "$PIN" && test "$GOT" = "$PIN" || { echo "$SRC is not pinned in sources.sha256 (got $GOT)" >&2; exit 1; }
    echo "PASS: $SRC matches its reviewed pin"
  fi
  [ "${MARSA_SOURCE_DISCOVERY:-0}" = 1 ] && exit 0
  tar -xzf "$SRC"
  command -v bison >/dev/null && bison --version | head -1
  BISON=$(brew --prefix bison 2>/dev/null)/bin/bison   # build machine only
  # Connector/C (the client library and its auth plugins) needs GnuTLS when the
  # server uses the bundled wolfSSL. Left alone, cmake finds Homebrew's GnuTLS,
  # nettle and zstd on the runner, and the package then needs Homebrew (run
  # 49992312449). Build GnuTLS and its dependencies statically from pinned
  # sources, and keep Homebrew out of cmake's search paths.
  DEPS="$WORK/deps"; mkdir -p "$DEPS"
  export MACOSX_DEPLOYMENT_TARGET=12.0 PKG_CONFIG_LIBDIR="$DEPS/lib/pkgconfig"
  export CPPFLAGS="-I$DEPS/include" LDFLAGS="-L$DEPS/lib"
  dep() {   # dep <url> <archive>: download, check the reviewed pin, unpack
    fetch "$1" "$2"
    local want; want=$(awk -v f="$2" '$2==f {print $1}' "$SCRIPT_DIR/sources.sha256")
    test -n "$want" && test "$(sha "$2")" = "$want" || { echo "sha256 mismatch or no pin for $2" >&2; exit 1; }
    echo "PASS: $2 matches its reviewed pin"
    tar -xf "$2"
  }
  dep https://ftp.gnu.org/gnu/gmp/gmp-6.3.0.tar.xz gmp-6.3.0.tar.xz
  dep https://ftp.gnu.org/gnu/nettle/nettle-3.10.2.tar.gz nettle-3.10.2.tar.gz
  dep https://ftp.gnu.org/gnu/libtasn1/libtasn1-4.21.0.tar.gz libtasn1-4.21.0.tar.gz
  dep https://www.gnupg.org/ftp/gcrypt/gnutls/v3.8/gnutls-3.8.14.tar.xz gnutls-3.8.14.tar.xz
  GMP_FAT=""; [ "$ARCH" = amd64 ] && GMP_FAT=--enable-fat   # not tuned to the build machine's CPU
  (cd gmp-6.3.0 && ./configure --prefix="$DEPS" --disable-shared --enable-static --with-pic $GMP_FAT && make -j"$JOBS" && make install)
  (cd nettle-3.10.2 && ./configure --prefix="$DEPS" --libdir="$DEPS/lib" --disable-shared --enable-static \
     --disable-documentation --disable-openssl && make -j"$JOBS" && make install)
  (cd libtasn1-4.21.0 && ./configure --prefix="$DEPS" --disable-shared --enable-static --disable-doc && make -j"$JOBS" && make install)
  (cd gnutls-3.8.14 && GMP_CFLAGS="-I$DEPS/include" GMP_LIBS="$DEPS/lib/libgmp.a" ./configure --prefix="$DEPS" \
     --disable-shared --enable-static --disable-tools --disable-doc --disable-tests --disable-cxx --disable-libdane \
     --disable-nls --with-included-unistring --without-p11-kit --without-idn --without-tpm --without-tpm2 \
     --without-zlib --without-brotli --without-zstd --without-libintl-prefix --without-libiconv-prefix \
     && make -j"$JOBS" && make install)
  unset CPPFLAGS LDFLAGS   # PKG_CONFIG_LIBDIR stays: cmake reads the GnuTLS version from gnutls.pc
  # Only files go into the library list: Connector/C's plugin rules treat each entry as a
  # file to make (run 50750577896: "No rule to make target -liconv"). The system libraries
  # static GnuTLS needs (iconv, Security, CoreFoundation) go in as linker flags instead.
  GNUTLS_LIBS="$DEPS/lib/libgnutls.a;$DEPS/lib/libhogweed.a;$DEPS/lib/libnettle.a;$DEPS/lib/libtasn1.a;$DEPS/lib/libgmp.a"
  SYS_LINK="-liconv -framework Security -framework CoreFoundation"
  mkdir build && cd build
  cmake "../mariadb-$VER" -G "Unix Makefiles" \
    -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_INSTALL_PREFIX="$STAGE" -DINSTALL_LAYOUT=STANDALONE \
    -DCMAKE_OSX_DEPLOYMENT_TARGET=12.0 -DBISON_EXECUTABLE="$BISON" \
    -DCMAKE_IGNORE_PREFIX_PATH="$(brew --prefix)" -DCMAKE_PREFIX_PATH="$DEPS" -DPKG_CONFIG_EXECUTABLE="$(brew --prefix)/bin/pkg-config" \
    -DCONC_WITH_SSL=GNUTLS -DGNUTLS_INCLUDE_DIR="$DEPS/include" -DGNUTLS_LIBRARY="$GNUTLS_LIBS" \
    -DCMAKE_EXE_LINKER_FLAGS="$SYS_LINK" -DCMAKE_SHARED_LINKER_FLAGS="$SYS_LINK" -DCMAKE_MODULE_LINKER_FLAGS="$SYS_LINK" \
    -DNETTLE_INCLUDE_DIR="$DEPS/include" -DNETTLE_LIBRARY="$DEPS/lib/libnettle.a" \
    -DHOGWEED_INCLUDE_DIR="$DEPS/include" -DHOGWEED_LIBRARY="$DEPS/lib/libhogweed.a" \
    -DWITH_SSL=bundled -DWITH_PCRE=bundled -DWITH_ZLIB=bundled -DWITH_LIBFMT=bundled \
    -DWITH_UNIT_TESTS=OFF -DCONC_WITH_UNIT_TESTS=OFF -DWITH_EMBEDDED_SERVER=OFF -DWITH_MARIABACKUP=OFF \
    -DPLUGIN_ROCKSDB=NO -DPLUGIN_MROONGA=NO -DPLUGIN_SPIDER=NO -DPLUGIN_CONNECT=NO -DPLUGIN_COLUMNSTORE=NO \
    -DPLUGIN_S3=NO -DPLUGIN_OQGRAPH=NO -DPLUGIN_AUTH_GSSAPI=NO -DPLUGIN_AUTH_GSSAPI_CLIENT=OFF \
    -DPLUGIN_PROVIDER_LZ4=NO -DPLUGIN_PROVIDER_LZO=NO -DPLUGIN_PROVIDER_SNAPPY=NO -DPLUGIN_PROVIDER_BZIP2=NO -DPLUGIN_PROVIDER_LZMA=NO \
    -DWITH_SAFEMALLOC=OFF -DMYSQL_MAINTAINER_MODE=OFF
  make -j"$JOBS" -k   # -k: one run shows every failing target, not just the first
  make install
  rm -rf "$STAGE/mysql-test" "$STAGE/mariadb-test" "$STAGE/sql-bench" "$STAGE/man"
  # GPLv2: the licence ships with the binaries; the source is the pinned archive above.
  test -s "$STAGE/COPYING" || cp "../mariadb-$VER/COPYING" "$STAGE/COPYING"
  printf 'MariaDB %s built by Marsa from the unmodified source\nhttps://archive.mariadb.org/mariadb-%s/source/mariadb-%s.tar.gz\nsha256 %s\n' "$VER" "$VER" "$VER" "$GOT" > "$STAGE/SOURCE.txt"
  # GnuTLS, nettle, GMP and libtasn1 (LGPL) are linked statically into the client library and plugins.
  mkdir -p "$STAGE/licenses"
  for d in gmp-6.3.0 nettle-3.10.2 libtasn1-4.21.0 gnutls-3.8.14; do
    for f in "../$d"/COPYING* "../$d"/LICENSE*; do [ -f "$f" ] && cp "$f" "$STAGE/licenses/$d-$(basename "$f")"; done
    printf '%s (static, unmodified): sha256 %s\n' "$d" "$(awk -v f="$d" 'index($2, f".tar")==1 {print $1}' "$SCRIPT_DIR/sources.sha256")" >> "$STAGE/SOURCE.txt"
  done
  # Smoke test: create a data folder, set a password over --bootstrap, query.
  D="$WORK/data"; P=$((23000 + RANDOM % 1000))
  "$STAGE/scripts/mariadb-install-db" --no-defaults --basedir="$STAGE" --datadir="$D" --auth-root-authentication-method=normal --skip-test-db
  printf "FLUSH PRIVILEGES;\nALTER USER 'root'@'localhost' IDENTIFIED BY 'smoke';\n" |
    "$STAGE/bin/mariadbd" --no-defaults --basedir="$STAGE" --datadir="$D" --bootstrap
  "$STAGE/bin/mariadbd" --no-defaults --basedir="$STAGE" --datadir="$D" --port="$P" --bind-address=127.0.0.1 --socket="$WORK/m.sock" &
  PID=$!
  for _ in $(seq 1 100); do "$STAGE/bin/mariadb" -h127.0.0.1 -P"$P" -uroot -psmoke -e "select 1" >/dev/null 2>&1 && break; sleep 0.3; done
  test "$("$STAGE/bin/mariadb" -h127.0.0.1 -P"$P" -uroot -psmoke -N -e "select version()")" != ""
  # The client's TLS (static GnuTLS) must actually work against the server (wolfSSL).
  CIPHER=$("$STAGE/bin/mariadb" -h127.0.0.1 -P"$P" -uroot -psmoke --ssl -N -e "show status like 'Ssl_cipher'" | cut -f2)
  test -n "$CIPHER" || { echo "client TLS did not work" >&2; exit 1; }
  echo "PASS: client TLS works ($CIPHER)"
  kill "$PID"; wait "$PID" 2>/dev/null || true
  COMPONENTS="mariadb"
  ;;
*) echo "unknown component $COMP" >&2; exit 2 ;;
esac

# Only system libraries (no Homebrew paths).
BAD=$(find "$STAGE" -type f -perm -u+x -exec sh -c 'file "$1" | grep -q Mach-O && otool -L "$1" | tail -n +2 | sed "s|^|$1: |"' _ {} \; | grep -Ev ':\s*(/usr/lib/|/System/|@rpath|@loader_path|@executable_path)' || true)
if [ -n "$BAD" ]; then echo "non-system libraries:"; echo "$BAD"; exit 1; fi
echo "PASS: only system libraries"

tar -C "$WORK" -czf "$OUT/$PKG.tar.gz" "$PKG"
gzip -t "$OUT/$PKG.tar.gz"
SUM=$(sha "$OUT/$PKG.tar.gz")
echo "$SUM  $PKG.tar.gz" > "$OUT/$PKG.tar.gz.sha256"
python3 - "$OUT" "$PKG" "$VER" "$ARCH" "$SUM" $COMPONENTS <<'PY'
import json, sys
from pathlib import Path
out, pkg, ver, arch, sha, *comps = sys.argv[1:]
p = Path(out) / "candidates.json"
data = json.loads(p.read_text()) if p.exists() else []
for c in comps:
    data.append({"path": f"{c}/{ver}/darwin-{arch}/{pkg}.tar.gz", "file": str(Path(out) / (pkg + ".tar.gz")), "sha256": sha,
                 "meta": {"component": c, "version": ver, "os": "darwin", "arch": arch, "format": "tar.gz", "strip": True,
                          "upstreamCheck": "built by Marsa from verified source; smoke-tested"}})
p.write_text(json.dumps(data, indent=2) + "\n")
PY
echo "OK: $OUT/$PKG.tar.gz"
