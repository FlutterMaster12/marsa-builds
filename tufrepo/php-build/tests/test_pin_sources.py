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

        p = pin.plan(lock, cfg, {"imagick": "3.8.1"}, asset)
        self.assertEqual(p["libjpeg"]["url"], "https://api.github.com/repos/libjpeg-turbo/libjpeg-turbo/tarball/7b49937")
        self.assertEqual(p["libjpeg"]["filename"], lock["libjpeg"]["filename"])
        self.assertEqual(p["libjpeg"]["license"], {"type": "file"})
        self.assertEqual(p["frankenphp"]["url"], "https://api.github.com/repos/php/frankenphp/tarball/30c6bb7")
        self.assertEqual(asked, [("mongodb/mongo-php-driver", "mongodb-2.5.10.tgz")])
        self.assertEqual(p["mongodb"]["path"], "php-src/ext/mongodb")
        self.assertEqual(p["libtiff"]["url"], "https://download.osgeo.org/libtiff/tiff-4.7.2.tar.xz")
        self.assertEqual(p["ext-imagick"]["url"], "https://pecl.php.net/get/imagick-3.8.1.tgz")
        self.assertEqual(p["ext-imagick"]["filename"], "imagick.tgz")
        for name in ("igbinary", "sqlite", "imap"):
            self.assertNotIn(name, p)
        # The profile's own source_overrides win: not pinned, not looked up.
        asked.clear()
        p = pin.plan(lock, cfg, {}, asset, {"mongodb"})
        self.assertNotIn("mongodb", p)
        self.assertEqual(asked, [])

    def test_every_lock_parses(self):
        for f in sorted((HERE / "profiles").glob("*-sources.json")):
            json.loads(f.read_text())


if __name__ == "__main__":
    unittest.main()
