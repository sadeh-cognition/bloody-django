"""Cross-verify synthetic Django account records in a disposable native workspace."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compatibility"))
import optional_ports

# Unlike app settings, enable the raw bcrypt compatibility reader for this test.
HASHERS = ("Argon2PasswordHasher", "BCryptSHA256PasswordHasher", "BCryptPasswordHasher")
PROFILES = {"argon2": "AccountArgon.new()", "bcrypt_sha256": "AccountBcrypt.sha256()",
            "bcrypt": "AccountBcrypt.legacy()"}
SAMPLES = ("", "lètmein", "🔑こんにちは", "A" * 72, "B" * 95)
PROBE = """
test "interoperate ALGORITHM" {
    provide { AccountProviders,PasswordEngine,SignatureProvider,std.sys.Host } {
        let provider = PROVIDER
        for index in 0..COUNT {
            let input = std.sys.Fs.read_text("sample-$index")?
            let imported = std.sys.Fs.read_text("django-ALGORITHM-$index")?
            assert provider.verify(input,imported)?
            assert !provider.verify("incorrect",imported)?
            assert !provider.must_update(imported)?
            let encoded = provider.make_password(input)?
            std.sys.Fs.write("blood-ALGORITHM-$index",std.bytes.of_str(encoded))?
        }
    }
}
"""


def compare(workspace):
    from django.conf import settings
    from django.contrib.auth.hashers import make_password, check_password, identify_hasher

    settings.configure(PASSWORD_HASHERS=["django.contrib.auth.hashers." + name for name in HASHERS])
    optional_ports.prepare("hashers", workspace)
    source = "namespace briar\n"
    cases = []
    for name, provider in PROFILES.items():
        samples = SAMPLES[:-1] if name == "bcrypt" else SAMPLES
        for index, value in enumerate(samples):
            (workspace / f"sample-{index}").write_text(value, encoding="utf-8")
            (workspace / f"django-{name}-{index}").write_text(make_password(value, hasher=name), encoding="utf-8")
            cases.append((name, index, value))
        source += PROBE.replace("ALGORITHM", name).replace("PROVIDER", provider).replace("COUNT", str(len(samples)))
    path = workspace / "account_interop_tests.blood"
    path.write_text(source, encoding="utf-8")
    subprocess.run(["blood", "pkg", "fetch"], cwd=workspace, check=True)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    result = subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--asan",
                             "--json", path.name], cwd=workspace, env=env, stdout=subprocess.PIPE, check=True)
    suite = json.loads(result.stdout)
    if (suite["executed"] != len(PROFILES) or suite["passed"] != len(PROFILES)
            or any(suite[k] for k in ("refused", "failed", "skipped", "cached", "omitted"))):
        raise ValueError("Incomplete account interchange suite")
    for name, index, value in cases:
        encoded = (workspace / f"blood-{name}-{index}").read_text(encoding="utf-8")
        if (identify_hasher(encoded).algorithm != name or not check_password(value, encoded, preferred=name)
                or check_password("incorrect", encoded, preferred=name)):
            raise ValueError(f"Account incompatibility in {name}, sample {index}")
    print(f"Verified {len(cases)} fresh synthetic accounts each way across {len(PROFILES)} profiles")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="briar-accounts-") as directory:
        compare(Path(directory) / "workspace")
