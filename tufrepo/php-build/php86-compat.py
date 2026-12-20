"""Known PHP 8.6 incompatibilities, scoped to the reviewed source identities.

Keep the vendor's explicit version guard intact. A new source lock must
undergo its own review; passing this preflight is not a compatibility claim.
"""
import json
from pathlib import Path
import sys

SWOOLE_631 = "d40429876e56742de61061d9372beb7e25c363a53473f32eced8f1e1857a3618"
EVENT = "0f927719e88f48dc54a3843c1d3641fa62c0b5504eba13d99b3213fb5b77e9a6"


def preflight(lock):
    # The locked archive's ext-src/php_swoole_private.h explicitly issues
    # #error "require PHP version 8.5 or earlier" at PHP_VERSION_ID >= 80600.
    if lock["swoole"]["sha256"] == SWOOLE_631:
        sys.exit("PHP 8.6 blocked: reviewed Swoole 6.3.1 requires PHP 8.5 or earlier. "
                 "Review a PHP 8.6-compatible upstream source before rebuilding; "
                 "do not remove the vendor guard or omit the extension.")


def patch_event(lock, root):
    if lock["ext-event"]["sha256"] != EVENT:
        return  # Do not apply a version-specific patch to a different source.
    # PHP 8.6 UPGRADING.INTERNALS identifies both replacements as aliases.
    changes = (
        ("php8/src/util.h", "XtOffsetOf(", "offsetof(", 2),
        ("php8/src/util.c", "zval_dtor(", "zval_ptr_dtor_nogc(", 4),
        ("php8/classes/buffer.c", "zval_dtor(", "zval_ptr_dtor_nogc(", 1),
    )
    pending = []
    # Validate all files before writing any; accept an already applied patch.
    for name, old, new, count in changes:
        path = root / name
        data = path.read_bytes()
        old, new = old.encode(), new.encode()
        if data.count(old) == count and data.count(new) == 0:
            pending.append((path, data.replace(old, new)))
        elif data.count(old) != 0 or data.count(new) != count:
            sys.exit("FAIL: unexpected Event source: " + name)
    for path, data in pending:
        path.write_bytes(data)
    print("PASS: reviewed Event PHP 8.6 API replacements")


if __name__ == "__main__":
    action, lock_path, *args = sys.argv[1:]
    lock = json.loads(Path(lock_path).read_text())
    if action == "preflight" and not args:
        preflight(lock)
    elif action == "event" and len(args) == 1:
        patch_event(lock, Path(args[0]))
    else:
        sys.exit("usage: php86-compat.py preflight LOCK | event LOCK EVENT_ROOT")
