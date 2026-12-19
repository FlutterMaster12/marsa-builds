import importlib.util
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pin", HERE / "pin-sources.py")
pin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pin)


class PinSources(unittest.TestCase):
    def test_floating_sources_get_the_locked_file(self):
        cfg = {
            "libjpeg": {"type": "ghtar", "repo": "libjpeg-turbo/libjpeg-turbo", "license": {"type": "file"}},
            "frankenphp": {"type": "ghtar", "repo": "php/frankenphp"},
            "mongodb": {"type": "ghrel", "repo": "mongodb/mongo-php-driver", "path": "php-src/ext/mongodb"},
            "libtiff": {"type": "filelist", "url": "https://download.osgeo.org/libtiff/"},
            "ext-imagick": {"type": "url", "url": "https://pecl.php.net/get/imagick", "filename": "imagick.tgz"},
            "igbinary": {"type": "url", "url": "https://pecl.php.net/get/igbinary", "filename": "igbinary.tgz"},
            "sqlite": {"type": "url", "url": "https://www.sqlite.org/2024/sqlite-autoconf-3450200.tar.gz"},
            "imap": {"type": "git", "url": "https://github.com/static-php/imap.git"},
        }
        lock = {
            "libjpeg": {"type": "archive", "filename": "libjpeg-turbo-libjpeg-turbo-3.2.1-0-g7b49937.tar.gz"},
            "frankenphp": {"type": "archive", "filename": "php-frankenphp-caddy-v1.14.0-0-g30c6bb7.tar.gz"},
            "mongodb": {"type": "archive", "filename": "mongodb-2.5.10.tgz"},
            "libtiff": {"type": "archive", "filename": "tiff-4.7.2.tar.xz"},
            "ext-imagick": {"type": "archive", "filename": "imagick.tgz"},
            "igbinary": {"type": "archive", "filename": "igbinary.tgz"},
            "sqlite": {"type": "archive", "filename": "sqlite-autoconf-3450200.tar.gz"},
            "imap": {"type": "git", "dirname": "imap"},
        }
        asked = []

        def asset(repo, fn):
            asked.append((repo, fn))
            return f"https://github.com/{repo}/releases/download/2.5.10/{fn}"

        tags = []

        def tag_for(repo, sanitized, short):
            tags.append((repo, sanitized, short))
            return {"caddy-v1.14.0": "caddy/v1.14.0"}.get(sanitized, sanitized)

        p = pin.plan(lock, cfg, {"imagick": "3.8.1"}, asset, tag_for)
        self.assertEqual(p["libjpeg"]["url"], "https://api.github.com/repos/libjpeg-turbo/libjpeg-turbo/tarball/refs/tags/3.2.1")
        self.assertEqual(p["libjpeg"]["filename"], lock["libjpeg"]["filename"])
        self.assertEqual(p["libjpeg"]["license"], {"type": "file"})
        self.assertEqual(p["frankenphp"]["url"], "https://api.github.com/repos/php/frankenphp/tarball/refs/tags/caddy/v1.14.0")
        self.assertEqual(asked, [("mongodb/mongo-php-driver", "mongodb-2.5.10.tgz")])
        self.assertIn(("libjpeg-turbo/libjpeg-turbo", "3.2.1", "7b49937"), tags)
        self.assertEqual(p["mongodb"]["path"], "php-src/ext/mongodb")
        self.assertEqual(p["libtiff"]["url"], "https://download.osgeo.org/libtiff/tiff-4.7.2.tar.xz")
        self.assertEqual(p["ext-imagick"]["url"], "https://pecl.php.net/get/imagick-3.8.1.tgz")
        self.assertEqual(p["ext-imagick"]["filename"], "imagick.tgz")
        for name in ("igbinary", "sqlite", "imap"):
            self.assertNotIn(name, p)
        # The profile's own source_overrides win: not pinned, not looked up.
        asked.clear()
        p = pin.plan(lock, cfg, {}, asset, tag_for, {"mongodb"})
        self.assertNotIn("mongodb", p)
        self.assertEqual(asked, [])

    def test_watcher_reviewed_commit_archive(self):
        # GitHub's tag tarball is different from the exact reviewed commit tarball.
        cfg = {"watcher": {"type": "ghtar", "repo": "e-dant/watcher", "license": {"type": "file"}}}
        lock = {"watcher": {"type": "archive",
                            "filename": "e-dant-watcher-release-0.14.5-0-g06f84a1.tar.gz",
                            "sha256": "7098217c78e6deb6ab92bc7b469e3d016ae82185bb2ff6cb2b7531ae4ef34e43"}}
        def tag_for(*args):
            return "release/0.14.5"
        p = pin.plan(lock, cfg, {}, None, tag_for)
        self.assertEqual(p["watcher"]["url"], "https://api.github.com/repos/e-dant/watcher/tarball/06f84a1")
        self.assertEqual(p["watcher"]["filename"], lock["watcher"]["filename"])
        self.assertEqual(p["watcher"]["license"], {"type": "file"})
        # A different reviewed archive must not inherit this exact-byte override.
        lock["watcher"]["sha256"] = "0" * 64
        p = pin.plan(lock, cfg, {}, None, tag_for)
        self.assertEqual(p["watcher"]["url"], "https://api.github.com/repos/e-dant/watcher/tarball/refs/tags/release/0.14.5")

    def test_every_lock_parses(self):
        for f in sorted((HERE / "profiles").glob("*-sources.json")):
            json.loads(f.read_text())


if __name__ == "__main__":
    unittest.main()


class TagNames(unittest.TestCase):
    def test_slash_tags_and_annotated_tags(self):
        refs = {
            "repos/php/frankenphp/git/ref/tags/caddy/v1.14.0":
                {"ref": "refs/tags/caddy/v1.14.0", "object": {"type": "tag", "sha": "t1"}},
            "repos/php/frankenphp/git/tags/t1": {"object": {"type": "commit", "sha": "30c6bb7aa"}},
            # A prefix match must not count: the API returns a list for it.
            "repos/php/frankenphp/git/ref/tags/caddy-v1.14.0": [{"ref": "refs/tags/caddy-v1.14.0-rc1"}],
        }
        orig = pin.github_api
        pin.github_api = lambda path, missing_ok=False: refs.get(path)
        try:
            self.assertEqual(pin.github_tag("php/frankenphp", "caddy-v1.14.0", "30c6bb7"), "caddy/v1.14.0")
            with self.assertRaises(SystemExit):
                pin.github_tag("php/frankenphp", "caddy-v1.14.0", "deadbee")
        finally:
            pin.github_api = orig


class GnuSources(unittest.TestCase):
    def test_no_random_gnu_mirror(self):
        # ftpmirror.gnu.org redirects to any volunteer mirror; one had a wrong certificate.
        self.assertNotIn("https://ftpmirror.gnu.org", (HERE / "build.sh").read_text())
