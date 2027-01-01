"""Run FileStorage against an isolated Linux filesystem and a fresh framework copy."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


FRAMEWORK = Path(__file__).resolve().parents[1] / "framework"
CASE = "host_storage_tests.blood"

# The placeholders are replaced only with a checked, private mkdtemp path.
BLOOD = r'''namespace briar

test "named storage confines reads writes replacements and deletes to the selected root" {
    provide { std.sys.Host } {
        let disk = FileStorage.new("@ROOT@/storage")?
        let replace = FileStorage.new("@ROOT@/storage","",true)?
        assert (try FileStorage.new("@ROOT@/storage/alias")).is_err()
        let file = ContentFile.text("new data")?
        let key = disk.save(.Some("real/file.txt"),file)?
        assert key == "real/file.txt"
        let second = disk.save(.Some("real/file.txt"),file)?
        assert second != key && second.starts_with("real/file_") && second.ends_with(".txt")
        let bytes = disk.open(key)?
        assert bytes.read_text()? == "new data"
        assert std.sys.Fs.stat(disk.path(key)?)?.mode & 511 == 384
        for bad in ["alias/original","alias/new","link","hard","dangling",
                    "../neighbor/original","..\\neighbor\\original","@ROOT@/neighbor/original"] {
            assert (try disk.open(bad)).is_err()
            assert (try disk.delete(.Some(bad.clone()))).is_err()
            assert (try disk.save(.Some(bad.clone()),file)).is_err()
            assert (try replace.save(.Some(bad.clone()),file)).is_err()
            assert std.sys.Fs.read_text("@ROOT@/neighbor/original")? == "sentinel"
        }
        let _ = replace.save(.Some(key.clone()),ContentFile.text("ok")?)?
        assert disk.size(key)? == 2
        let unchanged = disk.open(second)?
        assert unchanged.read_text()? == "new data"
        disk.delete(.Some(key.clone()))?
        disk.delete(.Some(second.clone()))?
        assert !disk.exists(key)? && !disk.exists(second)?
    }
}
'''


def copy_framework(destination: Path) -> None:
    """Copy only compiler inputs. Leave binaries, databases and local data behind."""
    destination.mkdir()
    for source in [*FRAMEWORK.glob("*.blood"), FRAMEWORK / "package.lock", FRAMEWORK / "native/libsodium.so",
                   FRAMEWORK / "native/libbriar_crypto.so"]:
        if source.is_symlink() or source.resolve().parent not in (FRAMEWORK, FRAMEWORK / "native"):
            raise RuntimeError("Unexpected source link or file outside the framework")
        target = destination / source.relative_to(FRAMEWORK)
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(source, target)


def run(root: Path) -> None:
    if not re.fullmatch(r"/tmp/briar-storage-[a-zA-Z0-9_-]+", str(root)):
        raise RuntimeError("Unexpected temporary directory")
    if root.stat().st_uid != os.getuid() or stat.S_IMODE(root.stat().st_mode) != 0o700:
        raise RuntimeError("Expected a private temporary directory")
    work = root / "framework"
    copy_framework(work)
    neighbor = root / "neighbor"
    store = root / "storage"
    neighbor.mkdir()
    store.mkdir()
    sentinel = neighbor / "original"
    sentinel.write_bytes(b"sentinel")
    (store / "alias").symlink_to(neighbor, target_is_directory=True)
    (store / "link").symlink_to(sentinel)
    (store / "hard").hardlink_to(sentinel)
    (store / "dangling").symlink_to(neighbor / "new")
    before = sentinel.stat()
    (work / CASE).write_text(BLOOD.replace("@ROOT@", str(root)), encoding="utf-8")
    result = subprocess.run(
        ["blood", "test", "--frozen", "--engine", "native", CASE],
        cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=600,
    )
    if result.returncode or not re.search(r"\bexecuted=1 passed=1 failed=0 skipped=0 refused=0\b", result.stdout):
        output = result.stdout.replace(str(root), "<work>").replace(str(Path.home()), "<home>")
        raise RuntimeError("Host storage test did not pass\n" + output[-2000:])
    if set(neighbor.iterdir()) != {sentinel} or sentinel.read_bytes() != b"sentinel":
        raise RuntimeError("Sibling directory or file changed")
    after = sentinel.stat()
    if (after.st_ino, after.st_mtime_ns, after.st_nlink) != (before.st_ino, before.st_mtime_ns, 2):
        raise RuntimeError("Sentinel identity or contents changed")
    if not (store / "hard").samefile(sentinel) or any(
        not (store / name).is_symlink() for name in ("alias", "link", "dangling")
    ):
        raise RuntimeError("A fixture link changed")
    if set(p.name for p in store.iterdir()) != {"alias", "link", "hard", "dangling", "real"}:
        raise RuntimeError("Unexpected entry in the storage root")
    if any((store / "real").iterdir()):
        raise RuntimeError("File cleanup left unexpected entries")


def main() -> None:
    if not sys.platform.startswith("linux"):
        raise SystemExit("Run the host storage test on Linux or WSL.")
    try:
        with tempfile.TemporaryDirectory(prefix="briar-storage-", dir="/tmp") as directory:
            run(Path(directory).resolve(strict=True))
    except OSError as exc:
        raise SystemExit(f"Storage fixture or compiler error: {exc.strerror}") from None
    except subprocess.TimeoutExpired:
        raise SystemExit("Storage test exceeded 600 seconds.") from None
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    print("PASS Linux storage permissions, collision naming, replacement, confinement and cleanup")


if __name__ == "__main__":
    main()
