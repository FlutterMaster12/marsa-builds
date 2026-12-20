"""Regression tests for the PHP 8.6 extension preparation and early stop."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent.parent
HELPER = HERE / "php86-compat.py"
BUILD = (HERE / "build.sh").read_text()


class PHP86Compatibility(unittest.TestCase):
    def run_helper(self, *args):
        return subprocess.run([sys.executable, str(HELPER), *map(str, args)],
                              capture_output=True, text=True)

    def test_known_unsupported_swoole_blocks_every_locked_platform(self):
        for lock in (HERE / "profiles").glob("8.6*sources.json"):
            with self.subTest(lock=lock.name):
                result = self.run_helper("preflight", lock)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Swoole 6.3.1", result.stderr)
                self.assertIn("PHP 8.5 or earlier", result.stderr)

    def test_new_reviewed_source_is_not_blocked_by_old_source_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "sources.json"
            lock.write_text(json.dumps({"swoole": {"sha256": "a" * 64}}))
            self.assertEqual(self.run_helper("preflight", lock).returncode, 0)

    def test_guard_runs_before_toolchain_and_event_after_source_verification(self):
        guard = BUILD.index('php86-compat.py" preflight')
        self.assertLess(guard, BUILD.index("git clone"))
        self.assertIn('${MARSA_SOURCE_DISCOVERY:-0}', BUILD[:guard])
        patch = BUILD.index('php86-compat.py" event')
        self.assertLess(BUILD.index('verify-sources.py" "$PWD/downloads"'), patch)
        self.assertLess(patch, BUILD.index('$SPC build "$BUILD_EXTS"'))
        self.assertIn('$SPC extract ext-event --source-only', BUILD[:patch])

    def test_event_replaces_removed_apis_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            samples = {
                "php8/src/util.h": "XtOffsetOf(A, zo)\nXtOffsetOf(B, zo)\n",
                "php8/src/util.c": "zval_dtor(pzaddr);\n" * 3 + "zval_dtor(pzport);\n",
                "php8/classes/buffer.c": "zval_dtor(zdata);\n",
            }
            for name, value in samples.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(value)
            lock = HERE / "profiles/8.6-sources.json"
            for _ in range(2):
                result = self.run_helper("event", lock, root)
                self.assertEqual(result.returncode, 0, result.stderr)
                for name, value in samples.items():
                    expected = value.replace("XtOffsetOf(", "offsetof(").replace("zval_dtor(", "zval_ptr_dtor_nogc(")
                    self.assertEqual((root / name).read_text(), expected)
            # Refuse a changed preimage without touching the other files.
            (root / "php8/src/util.h").write_text("XtOffsetOf(A, zo)\n")
            result = self.run_helper("event", lock, root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("unexpected Event source", result.stderr)
            self.assertEqual((root / "php8/classes/buffer.c").read_text(), "zval_ptr_dtor_nogc(zdata);\n")


class PHP86Diagnostic(unittest.TestCase):
    def test_only_diagnostic_excludes_swoole(self):
        # Exercise the actual early mode-selection block without cloning SPC.
        import re
        block = re.search(r"^# Select the compile list\..*?^# End compile list\.$",
                          BUILD, re.M | re.S).group()
        original = "apcu,event,swoole,redis"
        for line, mode, discovery, expected in [
            ("8.6", "0", "0", original),
            ("8.6", "1", "0", "apcu,event,redis"),
            ("8.5", "1", "0", None),
            ("8.6", "1", "1", None),
        ]:
            with self.subTest(line=line, mode=mode, discovery=discovery):
                result = subprocess.run(["bash", "-euo", "pipefail", "-c",
                    'LINE="$1"; MARSA_PHP86_DIAGNOSTIC="$2"; MARSA_SOURCE_DISCOVERY="$3"; EXTS="$4";\n'
                    + block + '\nprintf "%s\\n" "$BUILD_EXTS"',
                    "select", line, mode, discovery, original], capture_output=True, text=True)
                if expected is None:
                    self.assertNotEqual(result.returncode, 0)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip().splitlines()[-1], expected)

    def test_diagnostic_never_packages_and_keeps_source_verification(self):
        self.assertIn('--for-extensions="$EXTS,$SHARED"', BUILD)
        self.assertIn('$SPC build "$BUILD_EXTS"', BUILD)
        verify = BUILD.index('verify-sources.py" "$PWD/downloads"')
        diagnostic = BUILD.index('php86-compat.py" diagnostic "$SOURCE_LOCK"')
        pin = BUILD.index('php86-compat.py" diagnostic-spx-lock')
        self.assertLess(pin, BUILD.index('$SPC download'))
        build = BUILD.index('$SPC build "$BUILD_EXTS"')
        no_package = BUILD.index('DIAGNOSTIC COMPLETE: no release package')
        package = BUILD.index('package.sh" "$PWD/buildroot"')
        self.assertTrue(verify < diagnostic < build < no_package < package)
        self.assertIn("exit 0", BUILD[no_package:package])
        workflow = (HERE.parent.parent / ".github/workflows/php-build.yml").read_text()
        self.assertIn("MARSA_PHP86_DIAGNOSTIC:", workflow)
        self.assertIn("php86-diagnostic-", workflow)

    def test_diagnostic_patch_unknown_sources_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "sources.json"
            lock.write_text(json.dumps({"ext-imagick": {"sha256": "a" * 64}}))
            result = subprocess.run([sys.executable, str(HELPER), "diagnostic", str(lock), tmp],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("unreviewed PHP 8.6 diagnostic source", result.stderr)

    def test_diagnostic_spx_uses_only_official_reviewed_commit(self):
        for source_lock in (HERE / "profiles").glob("8.6*sources.json"):
            with self.subTest(lock=source_lock.name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                original = json.loads(source_lock.read_text())
                config = root / "source.json"
                derived = root / "diagnostic.json"
                config.write_text(json.dumps({"spx": {
                    "type": "pie", "repo": "noisebynorthwest/php-spx",
                    "path": "php-src/ext/spx",
                    "license": {"type": "file", "path": "LICENSE"}
                }}))
                for _ in range(2):
                    result = subprocess.run([sys.executable, str(HELPER),
                        "diagnostic-spx-lock", str(source_lock), str(config), str(derived)],
                        capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    locked = json.loads(derived.read_text())
                    self.assertEqual(set(locked), set(original))
                    self.assertEqual({k:v for k,v in locked.items() if k != "spx"},
                                     {k:v for k,v in original.items() if k != "spx"})
                    self.assertEqual(json.loads(source_lock.read_text()), original)
                    spx = json.loads(config.read_text())["spx"]
                    self.assertEqual(spx["url"], "https://api.github.com/repos/NoiseByNorthwest/php-spx/zipball/27c013342d2134498ba4fa7a126b4fbbf13b89e1")
                    self.assertEqual(spx["filename"], locked["spx"]["filename"])
                    self.assertEqual(spx["license"], {"type": "file", "path": "LICENSE"})
                    self.assertEqual(locked["spx"]["sha256"], "daef2c9c521884b13be13e422d23e9c418534990f3c91c62ee21146c4ed47f69")

    def test_redis_session_callbacks_use_php86_string_bytes(self):
        # The old expressions fail when PHP 8.6 session support is enabled.
        # Exercise the actual replacement helper using representative expressions
        # from BOTH PS_OPEN_FUNC callbacks and the PHP 8.6 argument contract.
        import importlib.util
        import shutil
        cc = shutil.which("cc")
        if not cc:
            self.skipTest("C compiler is required for the session ABI regression")
        spec = importlib.util.spec_from_file_location("compat", HELPER)
        compat = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compat)
        fixture = br"""
#include <ctype.h>
#include <stddef.h>
#include <string.h>
typedef struct { size_t len; char val[128]; } zend_string;
#define ZSTR_VAL(s) ((s)->val)
#define ZSTR_LEN(s) ((s)->len)
#define PS_OPEN_FUNC(x) int ps_open_##x(void **mod_data, zend_string *save_path, zend_string *session_name)
#define estrdup(s) (s)
#define estrndup(s, n) (s)
#define PARSE_STRING 0
typedef struct { int (*treat_data)(int, const char *, int *); } fake_sapi;
static int check_config(int type, const char *path, int *out) {
    *out = !strcmp(path, "seed[]=127.0.0.1:6379");
    return 0;
}
static fake_sapi sapi_module = {check_config};
PS_OPEN_FUNC(redis)
{
    int i, j, path_len;
    int count = 0;
    for (i = 0, j = 0, path_len = strlen(save_path); i < path_len; i = j + 1) {
        while ( i< path_len && (isspace(save_path[i]) || save_path[i] == ','))
            i++;
        j = i;
        while (j<path_len && !isspace(save_path[j]) && save_path[j] != ',')
            j++;
        if (i < j) {
            const char *path = estrndup(save_path+i, j-i);
            if (j-i == 3 && !strncmp(path, count == 0 ? "one" : "two", 3)) count++;
        }
    }
    return count;
}
PS_OPEN_FUNC(rediscluster) {
    int z_conf = 0;
    sapi_module.treat_data(PARSE_STRING, estrdup(save_path), &z_conf);
    return z_conf;
}
int main(void) {
    zend_string regular = {9, " one, two"};
    zend_string cluster = {sizeof("seed[]=127.0.0.1:6379") - 1, "seed[]=127.0.0.1:6379"};
    zend_string empty = {0, ""};
    return ps_open_redis(NULL, &regular, NULL) != 2 ||
           ps_open_redis(NULL, &empty, NULL) != 0 ||
           ps_open_rediscluster(NULL, &cluster, NULL) != 1;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src, exe = Path(tmp) / "session.c", Path(tmp) / "session"
            src.write_bytes(compat.diagnostic_replacements("php-src/ext/redis/redis_session.c", fixture))
            result = subprocess.run([cc, "-std=c99", "-Werror", str(src), "-o", str(exe)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(subprocess.run([str(exe)]).returncode, 0)
