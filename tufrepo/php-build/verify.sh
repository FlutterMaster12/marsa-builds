#!/usr/bin/env bash
set -euo pipefail

STAGE="$(cd "$1" && pwd)"
EXTS="$2"

PHP="$STAGE/php"
FPM="$STAGE/php-fpm"

test -x "$PHP"
test -x "$FPM"

for ext in xdebug mongodb spx; do
    test -s "$STAGE/ext/$ext.so"
done

test -s "$STAGE/share/misc/php-spx/assets/web-ui/index.html"
test -d "$STAGE/license"

ARGS=(
    -n
    -d "zend_extension=$STAGE/ext/xdebug.so"
    -d "extension=$STAGE/ext/mongodb.so"
    -d "extension=$STAGE/ext/spx.so"
    -d "spx.http_enabled=0"
    -d "spx.http_ui_assets_dir=$STAGE/share/misc/php-spx/assets/web-ui"
)

"$PHP" "${ARGS[@]}" -v
"$FPM" "${ARGS[@]}" -v

for BIN in "$PHP" "$FPM"; do
    MODULES=$("$BIN" "${ARGS[@]}" -m 2>&1)

    if printf '%s\n' "$MODULES" |
        grep -Ei 'warning|fatal error|unable to load'; then
        exit 1
    fi

    for EXT in ${EXTS//,/ } xdebug mongodb spx; do
        case "$EXT" in
            mbregex) continue ;;
            opcache) EXT="Zend OPcache" ;;
        esac

        if ! printf '%s\n' "$MODULES" |
            grep -Fxiq "$EXT"; then
            echo "FAIL: $BIN missing $EXT"
            exit 1
        fi

        echo "PASS: $(basename "$BIN") $EXT"
    done
done

"$PHP" "${ARGS[@]}" -r '
$checks = [
    "mbregex" => function_exists("mb_ereg")
        && function_exists("mb_split"),
    "Arabic regex" => mb_ereg("مرحبا", "مرحبا بالعالم"),
    "Swoole HTTP2" => class_exists("Swoole\Coroutine\Http2\Client"),
    "IMAP" => function_exists("imap_open"),
    "PDO MySQL" => in_array("mysql", PDO::getAvailableDrivers()),
    "PDO PostgreSQL" => in_array("pgsql", PDO::getAvailableDrivers()),
    "PDO SQLite" => in_array("sqlite", PDO::getAvailableDrivers()),
    "Xdebug stable" => preg_match("/^\d+\.\d+\.\d+$/", phpversion("xdebug")),
    "SPX assets" => is_dir(ini_get("spx.http_ui_assets_dir"))
];

foreach ($checks as $name => $ok) {
    echo ($ok ? "PASS: " : "FAIL: "), $name, PHP_EOL;
    if (!$ok) exit(1);
}
'

if [ "$(uname -s)" = Linux ]; then
    for BIN in "$PHP" "$FPM" "$STAGE"/ext/*.so; do
        DEPS=$(ldd "$BIN")
        if printf '%s\n' "$DEPS" | grep 'not found'; then
            exit 1
        fi
        echo "PASS: dependencies $(basename "$BIN")"
    done
fi

echo "ALL PACKAGE CHECKS PASSED"
