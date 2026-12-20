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
        self.assertLess(patch, BUILD.index('$SPC build "$EXTS"'))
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
