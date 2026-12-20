#!/usr/bin/env bash
# Diagnostic only: this is not the package verification or release gate.
set -euo pipefail
ROOT="$(cd "$1" && pwd)"
EXTS="$2"
ARGS=(-n -d "zend_extension=$ROOT/modules/xdebug.so"
    -d "extension=$ROOT/modules/mongodb.so" -d "extension=$ROOT/modules/spx.so"
    -d "spx.http_enabled=0")
for ext in xdebug mongodb spx; do
    test -s "$ROOT/modules/$ext.so"
done
for BIN in "$ROOT/bin/php" "$ROOT/bin/php-fpm"; do
    test -x "$BIN"
    "$BIN" "${ARGS[@]}" -v
    MODULES=$("$BIN" "${ARGS[@]}" -m 2>&1)
    printf '%s\n' "$MODULES"
    if printf '%s\n' "$MODULES" | grep -Ei 'warning|fatal error|unable to load|^swoole$'; then
        exit 1
    fi
    for EXT in ${EXTS//,/ } xdebug mongodb spx; do
        case "$EXT" in
            mbregex) continue ;;
            opcache) EXT="Zend OPcache" ;;
        esac
        if ! printf '%s\n' "$MODULES" | grep -Fxiq "$EXT"; then
            echo "FAIL: $BIN missing $EXT"
            exit 1
        fi
    done
    echo "PASS: $(basename "$BIN") required diagnostic modules"
done
"$ROOT/bin/php" "${ARGS[@]}" -r '
$checks = [
    "PHP 8.6" => PHP_VERSION_ID >= 80600 && PHP_VERSION_ID < 80700,
    "Event" => class_exists("EventBase") && new EventBase() instanceof EventBase,
    "Imagick" => class_exists("Imagick") && new Imagick() instanceof Imagick,
    "Redis" => class_exists("Redis") && new Redis() instanceof Redis,
    "Arabic regex" => function_exists("mb_ereg") && mb_ereg("مرحبا", "مرحبا بالعالم"),
    "IMAP" => function_exists("imap_open"),
    "PDO MySQL" => in_array("mysql", PDO::getAvailableDrivers()),
    "PDO PostgreSQL" => in_array("pgsql", PDO::getAvailableDrivers()),
    "PDO SQLite" => in_array("sqlite", PDO::getAvailableDrivers()),
    "Swoole intentionally absent" => !extension_loaded("swoole"),
];
foreach ($checks as $name => $ok) {
    echo ($ok ? "PASS: " : "FAIL: "), $name, PHP_EOL;
    if (!$ok) exit(1);
}'
# Keep a native dependency inventory in the diagnostic output. This does not
# replace the release package dependency/redistribution checks.
for BIN in "$ROOT/bin/php" "$ROOT/bin/php-fpm" "$ROOT/modules/"{xdebug,mongodb,spx}.so; do
    case "$(uname -s)" in
        Darwin) otool -L "$BIN" ;;
        Linux)
            DEPS=$(ldd "$BIN")
            printf '%s\n' "$DEPS"
            if printf '%s\n' "$DEPS" | grep -q 'not found'; then exit 1; fi ;;
    esac
done
