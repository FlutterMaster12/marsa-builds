"""Regression tests for PHP source verification (run: python3 -m unittest discover tufrepo/php-build/tests)."""
import hashlib, json, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # tufrepo/php-build
PROFILES = HERE / "profiles"
BUILD = (HERE / "build.sh").read_text()
LINES = ["8.1", "8.2", "8.3", "8.4", "8.5", "8.6"]
PLATFORMS = {"linux-amd64": "{line}-sources.json",
             "darwin-arm64": "{line}-darwin-arm64-sources.json",
             "darwin-amd64": "{line}-darwin-amd64-sources.json"}
LINUX_ONLY = {"attr", "libacl", "liburing"}
PKG_CONFIG = {"darwin-arm64": "pkg-config-aarch64-macos", "darwin-amd64": "pkg-config-x86_64-macos"}
HEX64, HEX40 = re.compile(r"[0-9a-f]{64}"), re.compile(r"[0-9a-f]{40}")


def lock(line, platform):
    return json.loads((PROFILES / PLATFORMS[platform].format(line=line)).read_text())


def build_pin(filename):
    m = re.search(r"([0-9a-f]{64})  " + re.escape(filename), BUILD)
    return m and m.group(1)


class Profiles(unittest.TestCase):
    """Every supported line and platform has a well-formed reviewed lock that agrees with build.sh."""

    def test_every_line_and_platform(self):
        for line in LINES:
            for platform in PLATFORMS:
                with self.subTest(line=line, platform=platform):
                    d = lock(line, platform)
                    self.assertIn("php-src", d)
                    for name, e in d.items():
                        if e["type"] == "archive":
                            self.assertTrue(e["filename"], name)
                            self.assertRegex(e["sha256"], HEX64, name)
                        elif e["type"] == "git":
                            self.assertTrue(e["dirname"], name)
                            self.assertRegex(e["commit"], HEX40, name)
                        else:
                            self.fail(f"unsupported type {e['type']} for {name}")
                    if platform.startswith("darwin"):
                        self.assertFalse(LINUX_ONLY & set(d), "Linux-only sources in a macOS lock")
                        self.assertIn(PKG_CONFIG[platform], d)
                        other = [p for p in PKG_CONFIG.values() if p != PKG_CONFIG[platform]]
                        self.assertFalse(set(other) & set(d), "other architecture's tool")
                    else:
                        self.assertTrue(LINUX_ONLY <= set(d))
                        self.assertFalse(set(PKG_CONFIG.values()) & set(d))

    def test_frankenphp_pin_matches_build(self):
        f = re.search(r"^FRANKEN=(\S+)", BUILD, re.M).group(1)
        sha = re.search(r"^FRANKEN_SHA=([0-9a-f]{64})", BUILD, re.M).group(1)
        self.assertEqual(hashlib.sha256((HERE / "vendor-sources" / f).read_bytes()).hexdigest(), sha)
        for line in LINES:
            for platform in PLATFORMS:
                with self.subTest(line=line, platform=platform):
                    e = lock(line, platform)["frankenphp"]
                    self.assertEqual((e["filename"], e["sha256"]), (f, sha))

    def test_macos_overrides_match_macos_locks(self):
        # Files build.sh forces on macOS must be exactly what each macOS lock pins.
        for line in LINES:
            for platform in ("darwin-arm64", "darwin-amd64"):
                d = lock(line, platform)
                for name in ("lerc", "libjxl", "liblz4", "xz"):
                    with self.subTest(line=line, platform=platform, source=name):
                        e = d[name]
                        self.assertEqual(build_pin(e["filename"]), e["sha256"])

    def test_no_hardcoded_git_commit(self):
        self.assertNotRegex(BUILD, r"AOM_COMMIT=[0-9a-f]{40}")

    def test_platform_lock_only(self):
        # Regression: macOS was checked against the Linux lock before its own.
        self.assertNotIn("PIN_PY", BUILD)
        self.assertEqual(BUILD.count('python3 "$SCRIPT_DIR/verify-sources.py"'), 1)
        self.assertIn('SOURCE_LOCK="$SCRIPT_DIR/profiles/$LINE-darwin-$ARCH-sources.json"', BUILD)
        self.assertIn('SOURCE_LOCK="$SCRIPT_DIR/profiles/$LINE-sources.json"', BUILD)


class PHP86Configure(unittest.TestCase):
    """The PHP 8.6 preparation must update both sources of the PIC option."""

    def check_pic_options(self, line, expected):
        # Exercise the real version-gated preparation without downloading/building PHP.
        block = re.search(r'^if \[ "\$LINE" = "8\.6" \]; then\n.*?^fi$', BUILD, re.M | re.S).group()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = root / "config/env.ini"
            ext = root / "src/SPC/builder/extension/swoole.php"
            env.parent.mkdir(parents=True)
            ext.parent.mkdir(parents=True)
            # Exact relevant lines from the pinned StaticPHP 2.8.5 checkout.
            env.write_text(
                "[linux]\nSPC_MICRO_PATCHES=cli_checks,disable_huge_page\n"
                'SPC_CMD_PREFIX_PHP_CONFIGURE="./configure --disable-phpdbg --with-pic"\n'
                "[macos]\nSPC_MICRO_PATCHES=cli_checks,macos_iconv\n"
            )
            ext.write_text("        $arg .= ' --enable-swoole-coro-time --with-pic';\n")
            # Repeat for a cached checkout: preparation must be idempotent.
            for _ in range(2):
                subprocess.run(["bash", "-euo", "pipefail", "-c", 'LINE="$1";\n' + block,
                                "prepare", line], cwd=root, check=True, capture_output=True, text=True)
                self.assertIn(f' --{expected}-pic"', env.read_text())
                self.assertEqual(ext.read_text(),
                                 f"        $arg .= ' --enable-swoole-coro-time --{expected}-pic';\n")

    def test_php86_uses_enable_pic_for_swoole(self):
        self.check_pic_options("8.6", "enable")

    def test_php85_retains_legacy_pic_options(self):
        self.check_pic_options("8.5", "with")


class VerifySources(unittest.TestCase):
    """verify-sources.py keeps every check: set, type, filename, SHA-256, commit, clean tree."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.dl = self.dir / "downloads"
        self.dl.mkdir()
        (self.dl / "a.tar.gz").write_bytes(b"archive a")
        g = self.dl / "repo"
        g.mkdir()
        run = lambda *a: subprocess.run(["git", "-C", str(g), *a], check=True, capture_output=True)
        run("init", "-q")
        (g / "f").write_text("x")
        run("add", "f")
        run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c")
        commit = subprocess.check_output(["git", "-C", str(g), "rev-parse", "HEAD"], text=True).strip()
        self.lock = {"a": {"source_type": "archive", "filename": "a.tar.gz"}, "g": {"source_type": "git", "dirname": "repo"}}
        self.want = {"a": {"type": "archive", "filename": "a.tar.gz", "sha256": hashlib.sha256(b"archive a").hexdigest()},
                     "g": {"type": "git", "dirname": "repo", "commit": commit}}

    def tearDown(self):
        shutil.rmtree(self.dir)

    def check(self):
        (self.dl / ".lock.json").write_text(json.dumps(self.lock))
        (self.dir / "want.json").write_text(json.dumps(self.want))
        return subprocess.run(["python3", str(HERE / "verify-sources.py"), str(self.dl), str(self.dir / "want.json")],
                              capture_output=True, text=True)

    def assertFails(self, text):
        r = self.check()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(text, r.stdout + r.stderr)

    def test_pass(self):
        self.assertEqual(self.check().returncode, 0)

    def test_sha_mismatch(self):
        (self.dl / "a.tar.gz").write_bytes(b"changed")
        self.assertFails("SHA256 mismatch: a")

    def test_filename_changed(self):
        (self.dl / "b.tar.gz").write_bytes(b"archive a")
        self.lock["a"]["filename"] = "b.tar.gz"
        self.assertFails("Filename changed: a")

    def test_source_set_changed(self):
        self.lock["extra"] = {"source_type": "archive", "filename": "a.tar.gz"}
        self.assertFails("Source list changed")

    def test_type_changed(self):
        self.lock["a"]["source_type"] = "git"
        self.assertFails("Source type changed: a")

    def test_commit_mismatch(self):
        self.want["g"]["commit"] = "0" * 40
        self.assertFails("Git commit mismatch: g")

    def test_dirty_tree(self):
        (self.dl / "repo" / "new").write_text("y")
        self.assertFails("Modified Git source: g")


if __name__ == "__main__":
    unittest.main()
