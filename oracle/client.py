"""Temporary OCI runtime for the pinned, disposable Linux Oracle container only."""
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path


def client_env(container: str, target: Path) -> dict[str, str]:
    from .service import IMAGE, FREE_IMAGE
    if not re.fullmatch(r"[a-f0-9]{12,64}", container):
        raise ValueError("Invalid Oracle container ID")
    image = subprocess.check_output(["docker", "inspect", "-f", "{{.Config.Image}}", container],
                                    text=True, timeout=30).strip()
    if image not in (IMAGE, FREE_IMAGE):
        raise ValueError("Unexpected database image")
    home = (target / "oci-home").resolve()
    home.mkdir(mode=0o700)
    # Copy only the client side and localization resources, never server data.
    script = """
        set -eu
        cd "$ORACLE_HOME"
        tar -chf - rdbms/public lib/libclntsh.so.21.1 lib/libclntshcore.so.21.1 lib/libnnz21.so \
            lib/libons.so lib/libipc1.so lib/libmql1.so nls/data nls/mesg \
            network/mesg/*us.msb rdbms/mesg/oraus.msb oracore/zoneinfo \
            -C /lib64 libaio.so.1
    """
    # Use one OCI SDK and runtime on both servers. The 23.26.3 client
    # failed all five LeakSanitizer checks. This helper container runs
    # only tar and never starts another Oracle service.
    command = ["docker", "exec", container, "bash", "-c", script]
    if image == FREE_IMAGE:
        command = ["docker", "run", "--rm", "--network=none", "--entrypoint", "bash", IMAGE, "-c", script]
    with tempfile.TemporaryFile(dir=target) as cache:
        subprocess.run(command,
                       stdout=cache, timeout=180, check=True)
        cache.seek(0)
        with tarfile.open(fileobj=cache, mode="r:") as stream:
            stream.extractall(home, filter="data")
    libs = home / "lib"
    (home / "libaio.so.1").rename(libs / "libaio.so.1")
    (libs / "libclntsh.so").symlink_to("libclntsh.so.21.1")
    return {"ORACLE_HOME": str(home), "LD_LIBRARY_PATH": str(libs), "NLS_LANG": ".AL32UTF8"}
