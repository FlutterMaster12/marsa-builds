#!/usr/bin/env python3
"""Pin StaticPHP's sources to the exact files in the reviewed lock.

StaticPHP 2.8.5 downloads many sources at "latest": the newest GitHub release or
tag (ghrel, ghtar, ghtagtar), the newest file in a directory listing (filelist)
or the newest PECL package (pecl.php.net/get/<name>). Every upstream release
then changes the downloaded file, and verify-sources.py rightly stops the build.

This rewrites StaticPHP's config/source.json so each such source is fetched as a
fixed URL that yields the very file the lock names (same filename; the SHA-256
is still checked by verify-sources.py). Nothing is trusted more than before.

Usage: pin-sources.py <platform lock> <spc config/source.json> <line profile>
"""
import json
import os
import re
import subprocess
import sys
import urllib.request

PECL = re.compile(r"https://pecl\.php\.net/get/([A-Za-z0-9_]+)")
# GitHub tarball names: <owner>-<repo>-<ref>-0-g<short commit>.tar.gz
GHTAR = re.compile(r".+-0-g([0-9a-f]{7,40})\.tar\.gz")


def plan(lock, cfg, versions, release_asset, overridden=()):
    """Return {name: new source config} for every floating source in the lock.
    Sources the line profile already fetches by its own URL are left alone."""
    out = {}
    for name, want in sorted(lock.items()):
        src = cfg.get(name)
        if not src or want.get("type") != "archive" or name in overridden:
            continue
        kind = src.get("type")
        fn = want["filename"]
        url = None
        if kind in ("ghtar", "ghtagtar"):
            m = GHTAR.fullmatch(fn)
            if m:  # the commit, not the tag: tags may contain "/"
                url = f"https://api.github.com/repos/{src['repo']}/tarball/{m.group(1)}"
        elif kind == "ghrel":
            url = release_asset(src["repo"], fn)
        elif kind == "filelist":
            url = src["url"].rstrip("/") + "/" + fn
        elif kind == "url":
            m = PECL.fullmatch(src["url"])
            ver = versions.get(m.group(1).lower()) if m else None
            if ver:
                url = f"https://pecl.php.net/get/{m.group(1)}-{ver}.tgz"
        if not url:
            continue  # fixed URL already, a mirror file, or no known version
        new = {"type": "url", "url": url, "filename": fn}
        for k in ("path", "extract", "license", "provide-pre-built", "alt"):
            if k in src:
                new[k] = src[k]
        out[name] = new
    return out


def github_release_asset(repo, filename):
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        try:
            token = subprocess.check_output(["gh", "auth", "token"], text=True,
                                            stderr=subprocess.DEVNULL).strip()
        except (OSError, subprocess.CalledProcessError):
            token = ""
    for page in range(1, 6):
        req = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/releases?per_page=100&page={page}",
            headers={"Accept": "application/vnd.github+json",
                     **({"Authorization": f"Bearer {token}"} if token else {})})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    releases = json.load(r)
                break
            except OSError:
                if attempt == 3:
                    raise
        for rel in releases:
            for a in rel.get("assets", []):
                if a["name"] == filename:
                    return a["browser_download_url"]
        if len(releases) < 100:
            break
    sys.exit(f"ERROR: {repo} has no release file {filename} (reviewed lock)")


def main():
    lock = json.load(open(sys.argv[1]))
    path = sys.argv[2]
    cfg = json.load(open(path))
    profile = json.load(open(sys.argv[3]))
    versions = {k.lower(): v for k, v in profile["extensions"].items()}
    pins = plan(lock, cfg, versions, github_release_asset, set(profile.get("source_overrides", {})))
    for name, new in pins.items():
        print(f"pin {name}: {new['url']}")
    cfg.update(pins)
    json.dump(cfg, open(path, "w"), indent=4)


if __name__ == "__main__":
    main()
