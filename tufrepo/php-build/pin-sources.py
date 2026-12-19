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
import itertools
import urllib.error
import urllib.parse
import urllib.request

PECL = re.compile(r"https://pecl\.php\.net/get/([A-Za-z0-9_]+)")
# GitHub tarball names: <owner>-<repo>-<tag, "/" as "-">-0-g<short commit>.tar.gz
GHTAR = re.compile(r"(.+)-0-g([0-9a-f]{7,40})\.tar\.gz")
# Independently downloaded and SHA-256 verified against the reviewed lock.
# watcher release/0.14.5's tag archive differs from its commit archive.
COMMIT_ARCHIVES = {
    ("e-dant/watcher", "e-dant-watcher-release-0.14.5-0-g06f84a1.tar.gz",
     "7098217c78e6deb6ab92bc7b469e3d016ae82185bb2ff6cb2b7531ae4ef34e43"),
}



def plan(lock, cfg, versions, release_asset, tag_for, overridden=()):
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
            prefix = src["repo"].replace("/", "-") + "-"
            if m and m.group(1).startswith(prefix):
                # Prefer the tag archive, except when the reviewed SHA-256
                # identifies a commit archive with different exact bytes.
                key = (src["repo"], fn, want.get("sha256"))
                if key in COMMIT_ARCHIVES:
                    url = f"https://api.github.com/repos/{src['repo']}/tarball/{m.group(2)}"
                else:
                    tag = tag_for(src["repo"], m.group(1)[len(prefix):], m.group(2))
                    url = f"https://api.github.com/repos/{src['repo']}/tarball/refs/tags/{urllib.parse.quote(tag, safe='/')}"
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


_TOKEN = None


def github_api(path, missing_ok=False):
    global _TOKEN
    if _TOKEN is None:
        _TOKEN = os.environ.get("GITHUB_TOKEN", "")
        if not _TOKEN:
            try:
                _TOKEN = subprocess.check_output(["gh", "auth", "token"], text=True,
                                                 stderr=subprocess.DEVNULL).strip()
            except (OSError, subprocess.CalledProcessError):
                pass
    req = urllib.request.Request(
        "https://api.github.com/" + path,
        headers={"Accept": "application/vnd.github+json",
                 **({"Authorization": f"Bearer {_TOKEN}"} if _TOKEN else {})})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404 and missing_ok:
                return None
            if attempt == 3 or e.code in (401, 404):
                raise
        except OSError:
            if attempt == 3:
                raise


def github_tag(repo, sanitized, short):
    """The tag whose tarball name is <sanitized>-0-g<short>: GitHub writes "/" in
    a tag name as "-", so try each way back, and check the commit it points to."""
    dashes = [i for i, c in enumerate(sanitized) if c == "-"]
    if len(dashes) > 8:
        dashes = dashes[:8]
    for k in range(len(dashes) + 1):
        for picks in itertools.combinations(dashes, k):
            name = "".join("/" if i in picks else c for i, c in enumerate(sanitized))
            ref = github_api(f"repos/{repo}/git/ref/tags/{urllib.parse.quote(name, safe='/')}", missing_ok=True)
            if not isinstance(ref, dict) or ref.get("ref") != "refs/tags/" + name:
                continue
            obj = ref["object"]
            while obj["type"] == "tag":
                obj = github_api(f"repos/{repo}/git/tags/{obj['sha']}")["object"]
            if obj["sha"].startswith(short):
                return name
    sys.exit(f"ERROR: {repo} has no tag {sanitized} at commit {short} (reviewed lock)")


def github_release_asset(repo, filename):
    for page in range(1, 6):
        releases = github_api(f"repos/{repo}/releases?per_page=100&page={page}")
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
    pins = plan(lock, cfg, versions, github_release_asset, github_tag,
                set(profile.get("source_overrides", {})))
    for name, new in pins.items():
        print(f"pin {name}: {new['url']}")
    cfg.update(pins)
    json.dump(cfg, open(path, "w"), indent=4)


if __name__ == "__main__":
    main()
