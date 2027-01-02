"""Compare Redis scalar encodings with Django on a private pair of Unix sockets."""
import argparse
from importlib.metadata import version
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

import redis
from django.core.cache.backends.redis import RedisSerializer


ROOT = Path(__file__).resolve().parents[1]
replay = runpy.run_path(str(ROOT / "redis/replay.py"))


def compare(client, env, work):
    codec = RedisSerializer()
    cases = [123, -42, True, False, None, "abc", "π\r\n🙂\0", bytes([0, 255, 13, 10]),
             b"", "", *("x" * n for n in (255, 256, 65535, 65536))]
    for i, value in enumerate(cases):
        client.set(f":1:from-python-{i}", codec.dumps(value))
    env.update(BLOOD_NO_VERDICT_CACHE="1")
    subprocess.run(["blood", "pkg", "fetch"], cwd=work, env=env, check=True)
    subprocess.run(["blood", "test", "--frozen", "--engine", "native", "redis_wire_probe_tests.blood"],
                   cwd=work, env=env, check=True)
    for i, value in enumerate(cases):
        expected = codec.dumps(value)
        if type(expected) is int:
            expected = str(expected).encode("ascii")
        actual = client.get(f":1:from-blood-{i}")
        # Never pass unchecked input to a Python object decoder.
        if expected != actual:
            raise ValueError(f"Different scalar bytes at {i}")
        decoded = codec.loads(expected)
        if type(decoded) is not type(value) or decoded != value:
            raise ValueError(f"Different decoded scalar at {i}")
    print(f"{len(cases)} Redis scalar exchanges passed in both directions")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--debs", type=Path)
    args = parser.parse_args()
    if version("Django") != "5.2.20" or version("redis") != "5.2.1":
        raise ValueError("Use the pinned Django and Redis versions")
    with tempfile.TemporaryDirectory(prefix="briar-scalar-") as directory:
        root = Path(directory)
        debs = args.debs
        if debs is None:
            debs = root / "packages"
            debs.mkdir()
            pins = [name.rsplit("_", 1)[0].replace("_", "=", 1).replace("%3a", ":")
                    for name in replay["PACKAGES"]]
            subprocess.run(["apt-get", "download", *pins], cwd=debs, check=True)
        sysroot = root / "sysroot"
        replay["extract"](debs, sysroot)
        work = root / "build"
        replay["stage"](ROOT / "framework", work)
        shutil.copyfile(ROOT / "scripts/redis_wire_probe.blood", work / "redis_wire_probe_tests.blood")
        with replay["servers"](sysroot, root) as (_, env):
            with redis.Redis(unix_socket_path=env["BRIAR_REDIS_SOCKET"]) as client:
                compare(client, env, work)


if __name__ == "__main__":
    main()
