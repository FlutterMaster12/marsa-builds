#!/usr/bin/env python3
import json
import subprocess
import sys
from pathlib import Path

stage = Path(sys.argv[1]).resolve()
profile = json.loads(Path(sys.argv[2]).read_text())

args = [
    str(stage / "php"), "-n",
    "-d", f"zend_extension={stage}/ext/xdebug.so",
    "-d", f"extension={stage}/ext/mongodb.so",
    "-d", f"extension={stage}/ext/spx.so",
]

code = '''
$result = [];
foreach (get_loaded_extensions() as $ext) {
    $result[strtolower($ext)] = phpversion($ext);
}
$result["php"] = PHP_VERSION;
$result["openssl"] = explode(" ", OPENSSL_VERSION_TEXT)[1];
$result["curl"] = curl_version()["version"];
$result["onig"] = MB_ONIGURUMA_VERSION;
echo json_encode($result);
'''

actual = json.loads(
    subprocess.check_output(args + ["-r", code], text=True)
)

info = subprocess.check_output(
    args + ["--ri", "event"], text=True
)

for line in info.splitlines():
    if line.startswith("libevent2 headers version =>"):
        actual["libevent"] = line.split("=>", 1)[1].strip()
        break

errors = []

def check(name, expected, found):
    if expected != found:
        errors.append(name)
        print(f"FAIL: {name}: expected {expected}, found {found}")
    else:
        print(f"PASS: {name} {found}")

check(
    "PHP line",
    profile["php_line"],
    ".".join(actual["php"].split(".")[:2])
)

check("PHP version", profile["php_version"], actual["php"])

for name, version in profile["extensions"].items():
    check(name, version, actual.get(name.lower()))

for name, version in profile["libraries"].items():
    check(name, version, actual.get(name))

if errors:
    print(f"PROFILE VERIFICATION FAILED: {len(errors)} mismatches")
    sys.exit(1)

print("ALL PROFILE CHECKS PASSED")
