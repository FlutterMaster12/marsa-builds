"""Known PHP 8.6 incompatibilities, scoped to the reviewed source identities.

Keep the vendor's explicit version guard intact. A new source lock must
undergo its own review; passing this preflight is not a compatibility claim.
"""
import hashlib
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


DIAGNOSTIC_PATCHES = {
    'ext-imagick': ('3a3587c0a524c17d0dad9673a160b90cd776e836838474e173b549ed864352ee', 'php-src/ext/imagick', {
        'imagick.c': ('66effa1aa153a6ca45d09c1f9302e2bf8b28830c43de36033d16413403e8c7ad', '5764c793d68f69323abbfac5fa05ae13290368a86bf84aafdcffe97a6d576bb2'),
        'imagick_helpers.c': ('cec52b7814d4dc752693f1e5f3e7ed16fdfca02e5dfb0f2a9faa087dee8c3b65', '6efe9917f9cb9935ab55b7690b8202b92528b4166ace43e315d9ed2f75da41f3'),
        'php_imagick_defs.h': ('ff277c8f6fae1e2ebe7f2fb1230ce8e70a79627a1649745ecd4846d4e1ae4373', 'aac517fe99a12f3a6fbce7fb3dee6c60e123dedade87543b48ccd4b542c2d634'),
    }),
    'ext-imap': ('0c2c0b1f94f299004be996b85a424e3d11ff65ac0a3c980db3213289a4a3faaf', 'php-src/ext/imap', {
        'php_imap.c': ('7e08421f2ea0d0205a62e81d96e294536791bb936557c3e7a789c21a2792922f', '1a7a9693d3b8a6d0df47fa12b2b59e7e85abac88f97057457bb8483a57f3711b'),
    }),
    'protobuf': ('153c321122a6d51107530fc04a0ff26bed0637442af61198fe30a02369c3dc9e', 'php-src/ext/protobuf', {
        'map.c': ('9a43c7b1d3298788832e8f1d2d3dc25301290f18e97ff2437695166a67a6f27a', 'b3321fd240dc10d3e6059c574fd6659f43eab8791fa5fe73e56dd98507f93ddf'),
        'message.c': ('564e4109959c2e564803e5964b27fa7be78efc50cc1955cf39b5d310c4f5394f', 'f6b8f2fb380787366f8551cb1fe8656c6e80588fd10091fbeb03aa93a33081ad'),
    }),
    'redis': ('0d5141f634bd1db6c1ddcda053d25ecf2c4fc1c395430d534fd3f8d51dd7f0b5', 'php-src/ext/redis', {
        'cluster_library.c': ('540e156af571c15fd886f48d97d8cfe165cfb0b197c91be7bf0b4c2052ccdfc0', '9d4e2e0292b4a7f70d3706a6e67eb3b097973c701efdc9b912c66195af41e25d'),
        'cluster_library.h': ('073f2bbd3f10b1f4179f53927c3fd68c343199870f5012b07ae82a21b854227f', 'b25cf5b33454028faa6b6564deb587478e61a308022cc2130ab6e9577afd6cca'),
        'common.h': ('50ae4b4a1ac0f0159b7de3663b89e450531fbe27fb9bfa92e93b8f04fec9cc1c', '39c9d8de21f47aa41019b71af0ca6a6cea5aa3ba79c6d7426736a2898beae54d'),
        'library.c': ('90af1bfbba2e020e4fe17674d18e593dfafade8de28aaa4e1eca9c04d5c6d9fb', '97b42084d2a82c455cdde1743d723e999968f6acc60d65e1b4bced7bde48cb38'),
        'library.h': ('ac53a05ea2fedf4f7ab0b3333a7501666e587b09e848d12d0c46a292d50b2a65', '17dc789f10ab2f326a32cd83ab2e34863218d93af597314576a687633911e5ce'),
        'redis.c': ('e30586fc44f6f69d9adf8514812e8733d0c1ef5bc9ba2d077aa9e8b92766a75f', 'cefc1becd297f7010907278480bc90a84c96bb40cdfc4a9646a1d4b0a7b553e4'),
        'redis_array.c': ('61ba07bceb3d5ecf2bd827deff36c7e988b02323000f7aa9702ec43ade82db8e', 'bfd131c8b3a24015a7eef358fd71c6210357c952fa7cfcc9e0bc141af3b52f9f'),
        'redis_array_impl.c': ('36d57460ed0f17d4983b6cb1e8bbbc2eb58d753ba53c75f0ca1975de32cbaebf', 'f4b0c9ffc12c5c84bd4fa1845eb89531e40c616dc1abcd246e2b25691b5de277'),
        'redis_cluster.c': ('1042084e3365ef125dd47cac11f09f156598b4fa9da646f2ca0b8b099f164c17', 'bbd023c31d7e9caa9d474ea94606a5a619fa2c85f768dbdcd8672e7b163b7892'),
        'redis_commands.c': ('c1165944ca2da869c548b875dd22ba261e0ce09430bda4deb85f47acb5670ee6', 'ebea885133e69a43a9e2947b805f2d848bf3b3de8a7e25faaadd496b95a0c571'),
        'redis_session.c': ('dc7e17517cc5d3b830088e0464758f4e31ff889a258cb8d6feed9b8300c91c26', 'b4fdcaa22966d007ca136faaa8e93f6cfddd2b4c4a1554a3f53198bc4ef8c23b'),
        'sentinel_library.c': ('4e299eea11386a49bb6d675e7632a8aa86335e7a7e64b9cb00ef72dc9a04f100', 'cf95d050b766571ad05631198d562d94c85b8991f5f03a2b1d076d3583910fb2'),
    }),
    'xdebug': ('954e56021668121ecc50b92d2ad1ce945f22ecf81ffc5bb5835219485b12ef5f', 'xdebug', {
        'src/base/base.c': ('ae8ba84ff5200ad13c1633d20d38f0ec147ad591ddee0cceba9ef35c0321bd59', 'bf06975b710e8a5ef5b16ca9ee68b5aa375de93ee4a313a24ac53a264779a267'),
        'src/debugger/debugger.c': ('a62386340d55c991ba1441387f9eae069c58f47eaf6517f4791b8c5dffb9e767', '5d9cd467d00b780139f37330f840f0203bbdf02f134e572c5b303f2608a6335f'),
        'src/debugger/handler_dbgp.c': ('6828ee4241e1f48d591ec8e966fed99f23dfe3f096711368d86290fd6f69235f', '1b82db3582e719898dc94bb5a8d9999d673e0ceaf9f965a11ff37205d03fc969'),
        'src/develop/php_functions.c': ('243a17ecce5c6bdae7b35bd6a56e1d2c36cc8c3331d9571b28e617ef322a7739', '641219fcc2b06b0af54a6a4588ea9d1044e4b6af03e2f2e9835f4b28e63a6396'),
        'src/develop/stack.c': ('977c616382e220bc8903a1d51b75b16cf9e403204ed1a1ac984bebbb48d368f4', 'e0b407ca6aac508f45da9fb4caf8b083047429dc0c0480dfb0de76d3e151c27e'),
        'src/profiler/profiler.c': ('36846a3c45ccc0285b533c31dcb2c5ae0fa767b5e584b8d89fba9e470d6b34cf', 'a514f87792845ff0df4cb3edfd55dab23c50f68ea04efa6395d2ef6011b9a829'),
    }),
}

def diagnostic_replacements(name, data):
    # Mechanical PHP 8.6 changes documented in UPGRADING.INTERNALS.
    for old, new in (
        (b"XtOffsetOf(", b"offsetof("),
        (b"zval_dtor(", b"zval_ptr_dtor_nogc("),
        (b"zval_dtor (", b"zval_ptr_dtor_nogc("),
        (b"zval_is_true(", b"zend_is_true("),
        (b"php_hash_bin2hex(", b"zend_bin2hex("),
        (b"ZSTR_INIT_LITERAL(tmp_name, false)", b"zend_string_init(tmp_name, strlen(tmp_name), false)"),
        (b"INI_STR((char*) ", b"INI_STR("),
        (b"INI_STR(", b"zend_ini_string_literal("),
        (b"INI_INT(", b"zend_ini_long_literal("),
        (b"ZEND_WRONG_PARAM_COUNT();", b"zend_wrong_param_count(); RETURN_THROWS();"),
        (b"WRONG_PARAM_COUNT;", b"zend_wrong_param_count(); RETURN_THROWS();"),
        (b"EMPTY_SWITCH_DEFAULT_CASE()", b"default: ZEND_UNREACHABLE(); break;"),
    ):
        data = data.replace(old, new)
    # INI strings are read-only in PHP 8.6; these callers only read or copy.
    if name in ("php-src/ext/redis/redis_cluster.c", "php-src/ext/redis/redis_array_impl.c"):
        data = data.replace(b"char *iptr;", b"const char *iptr;")
    if name in ("php-src/ext/redis/library.c", "php-src/ext/redis/library.h"):
        data = data.replace(b"redis_pool_spprintf(RedisSock *redis_sock, char *fmt,",
                            b"redis_pool_spprintf(RedisSock *redis_sock, const char *fmt,")
    if name == "php-src/ext/redis/redis_session.c":
        # PHP 8.6's PS_OPEN_ARGS passes zend_string* instead of const char*.
        # Both regular and cluster session handlers must read the string
        # bytes, not the struct itself (as in upstream phpredis develop).
        for old, new in (
            (b"strlen(save_path)", b"ZSTR_LEN(save_path)"),
            (b"save_path[", b"ZSTR_VAL(save_path)["),
            (b"save_path+i", b"ZSTR_VAL(save_path)+i"),
            (b"estrdup(save_path)", b"estrdup(ZSTR_VAL(save_path))"),
        ):
            data = data.replace(old, new)
    if name == "xdebug/src/base/base.c":
        # Internal arg_info names are zend_string* in PHP 8.6.
        data = data.replace(b"zdata->func->internal_function.arg_info[i].name,",
                            b"ZSTR_VAL(zdata->func->internal_function.arg_info[i].name),")
        data = data.replace(b"strlen(zdata->func->internal_function.arg_info[i].name)",
                            b"ZSTR_LEN(zdata->func->internal_function.arg_info[i].name)")
    if name == "xdebug/src/develop/stack.c":
        for decl in (b"char       *", b"char *"):
            for var in (b"prepend_string", b"append_string"):
                data = data.replace(decl + var, b"const " + decl + var)
    return data

def patch_diagnostic(lock, root):
    pending = []
    for source, (archive_sha, directory, files) in DIAGNOSTIC_PATCHES.items():
        if lock.get(source, {}).get("sha256") != archive_sha:
            sys.exit("FAIL: unreviewed PHP 8.6 diagnostic source: " + source)
        for name, (before, after) in files.items():
            path = root / directory / name
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest == after:
                continue
            if digest != before:
                sys.exit("FAIL: unexpected PHP 8.6 diagnostic preimage: " + str(path))
            patched = diagnostic_replacements(directory + "/" + name, data)
            if hashlib.sha256(patched).hexdigest() != after:
                sys.exit("FAIL: unexpected PHP 8.6 diagnostic postimage: " + str(path))
            pending.append((path, patched))
    for path, data in pending:
        path.write_bytes(data)
    print("PASS: reviewed PHP 8.6 diagnostic extension replacements")


def prepare_diagnostic_spx_lock(lock, config_path, output_path):
    # SPX v0.4.22 explicitly rejects PHP 8.6. Use the official v0.5
    # compatibility merge commit (PR #353), not an unreviewed fork or an
    # edited version check. The development source is diagnostic-only.
    old = lock.get("spx", {})
    if old.get("sha256") != "37407e60b6966b9b8d2e170298c9e5538f9cc271077cca5e3119ef42d3f2bf47":
        sys.exit("FAIL: unexpected original SPX archive lock")
    commit = "27c013342d2134498ba4fa7a126b4fbbf13b89e1"
    filename = "php-spx-" + commit + ".zip"
    lock["spx"] = {
        "type": "archive", "filename": filename,
        "sha256": "daef2c9c521884b13be13e422d23e9c418534990f3c91c62ee21146c4ed47f69",
    }
    config = json.loads(config_path.read_text())
    source = config["spx"]
    if (source.get("path") != "php-src/ext/spx" or
            source.get("license") != {"type": "file", "path": "LICENSE"}):
        sys.exit("FAIL: SPX extraction or licence configuration changed")
    new = {k: v for k, v in source.items() if k not in ("type", "repo", "url", "filename")}
    new.update(type="url", filename=filename,
               url="https://api.github.com/repos/NoiseByNorthwest/php-spx/zipball/" + commit)
    config["spx"] = new
    output_path.write_text(json.dumps(lock, indent=2) + "\n")
    config_path.write_text(json.dumps(config, indent=4) + "\n")
    print("DIAGNOSTIC SPX: official v0.5 source at", commit)


if __name__ == "__main__":
    action, lock_path, *args = sys.argv[1:]
    lock = json.loads(Path(lock_path).read_text())
    if action == "preflight" and not args:
        preflight(lock)
    elif action == "event" and len(args) == 1:
        patch_event(lock, Path(args[0]))
    elif action == "diagnostic" and len(args) == 1:
        patch_diagnostic(lock, Path(args[0]))
    elif action == "diagnostic-spx-lock" and len(args) == 2:
        prepare_diagnostic_spx_lock(lock, Path(args[0]), Path(args[1]))
    else:
        sys.exit("usage: php86-compat.py preflight LOCK | event LOCK EVENT_ROOT | "
                 "diagnostic LOCK SOURCE_ROOT | diagnostic-spx-lock LOCK CONFIG OUTPUT")
