"""Bring Olive Grove's lakehouse up on this computer, and seed its source bucket.

    python platform/up.py            run from the project folder; safe to run again

It starts one Kubernetes node (k3s) inside Docker Desktop, makes the object store's access key once, applies the two
workloads in platform/k3s/ (SeaweedFS and Trino) and waits until both answer. Then it copies PwC's six files from
data/raw into the bucket raw, with a control file (bytes and MD5 per file) that every later copy is proved against.
"""
from __future__ import annotations

import json
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

PLATFORM = Path(__file__).resolve().parent
PROJECT = PLATFORM.parent
ENV = PLATFORM / ".env"
DEFAULTS: dict[str, str] = {
    # Setting          Where the notebooks reach the stack
    "S3_ENDPOINT":     "http://localhost:8333",                 # SeaweedFS · S3
    "TRINO_HOST":      "localhost",
    "TRINO_PORT":      "8080",
}
SECRET = """apiVersion: v1
kind: Namespace
metadata:
  name: lakehouse
---
apiVersion: v1
kind: Secret
metadata:
  name: object-store
  namespace: lakehouse
stringData:
  access-key: "{S3_ACCESS_KEY}"
  secret-key: "{S3_SECRET_KEY}"
"""


def settings(env: Path = ENV) -> dict[str, str]:
    """platform/.env as a dictionary. The access key is made here, once, and the file is readable by you only."""
    kept = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    keys = dict(line.split("=", 1) for line in kept if "=" in line and not line.startswith("#"))
    made = {**DEFAULTS, "S3_ACCESS_KEY": secrets.token_hex(10), "S3_SECRET_KEY": secrets.token_hex(20)}
    if any(not keys.get(name) for name in made):
        keys = {**made, **{name: value for name, value in keys.items() if value}}
        env.touch(mode=0o600)                          # Yours alone before the password goes in
        env.chmod(0o600)
        env.write_text("".join(f"{name}={value}\n" for name, value in keys.items()), encoding="utf-8")
    return keys


def docker(*arguments: str, stdin: str | None = None, wait: int = 120) -> str:
    """One docker command; Docker Desktop keeps the program in ~/.docker/bin when it is not on the PATH."""
    program = shutil.which("docker") or str(Path.home() / ".docker" / "bin" / "docker")
    done = subprocess.run([program, *arguments], input=stdin, capture_output=True, text=True, timeout=wait)
    if done.returncode:
        raise RuntimeError(f"docker {' '.join(arguments[:6])} failed: {done.stderr.strip()[-600:]}")
    return done.stdout


def compose(*arguments: str, stdin: str | None = None, wait: int = 120) -> str:
    return docker("compose", "-f", str(PLATFORM / "docker-compose.yml"), *arguments, stdin=stdin, wait=wait)


def kubectl(*arguments: str, stdin: str | None = None, wait: int = 120) -> str:
    """kubectl inside the node: nothing to install on this computer."""
    return compose("exec", "-T", "k3s", "kubectl", *arguments, stdin=stdin, wait=wait)


def answers(url: str) -> bool:
    """Does a web address answer from this computer? A refusal of an unsigned request is an answer too."""
    try:
        urllib.request.urlopen(url, timeout=5).close()
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False
    return True


def trino_ready(keys: dict[str, str]) -> bool:
    try:
        with urllib.request.urlopen(f"http://{keys['TRINO_HOST']}:{keys['TRINO_PORT']}/v1/info", timeout=5) as reply:
            return not json.load(reply)["starting"]
    except (OSError, ValueError):
        return False


def start(keys: dict[str, str]) -> None:
    """The node, the key and the two workloads; returns when SeaweedFS and Trino answer from this computer."""
    compose("up", "-d", wait=900)                              # The first run pulls the k3s image
    for _ in range(60):                                        # The node answers within a minute
        try:
            if kubectl("get", "--raw=/readyz").strip() == "ok":
                break
        except RuntimeError:
            pass
        time.sleep(3)
    else:
        raise RuntimeError("The Kubernetes node did not become ready. Look at: docker logs olive-grove-k3s-1")
    manifests = [SECRET.format(**keys)] + [file.read_text(encoding="utf-8")
                                           for file in sorted((PLATFORM / "k3s").glob("*.yaml"))]
    kubectl("apply", "-f", "-", stdin="\n---\n".join(manifests))   # The key goes in by pipe, never by a file
    for workload in ("seaweedfs", "trino"):                    # The first run pulls both images (1.4 GB)
        kubectl("-n", "lakehouse", "rollout", "status", f"deployment/{workload}", "--timeout=1800s", wait=1830)
    for _ in range(120):                                       # A restarted node needs a minute before both answer
        if answers(keys["S3_ENDPOINT"]) and trino_ready(keys):
            break
        time.sleep(5)
    else:
        raise RuntimeError("SeaweedFS and Trino are rolled out, but do not answer on this computer (ports 8333, 8080). "
                           "Look at: docker logs olive-grove-k3s-1")
    print("SeaweedFS and Trino answer")


def seed() -> None:
    """PwC's six files → the bucket raw, each proved by its MD5; then the control file the notebooks check against."""
    sys.path.insert(0, str(PROJECT))
    from src.stack import SOURCE, ObjectStore, fingerprint

    raw = PROJECT / "data" / "raw"
    for archive in raw.glob("*.zip"):                          # PwC delivers six zips: unzip what is not there yet
        with zipfile.ZipFile(archive) as zipped:
            for member in zipped.namelist():
                if member.endswith(".csv") and not (raw / Path(member).name).exists():
                    with zipped.open(member) as packed, (raw / Path(member).name).open("wb") as unpacked:
                        shutil.copyfileobj(packed, unpacked)
    files = sorted(raw.glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"{raw} holds no files. Download PwC's six zips into it (README.md, How to run).")
    store = ObjectStore(ENV)
    held = {file: md5 for file, _, md5 in store.control()}
    control = []
    for path in files:
        md5 = fingerprint(path)
        if held.get(path.name) != md5:
            store.put(path, f"{SOURCE}/{path.name}")
        control.append((path.name, path.stat().st_size, md5))
        print(f"{path.name:32s} {path.stat().st_size:>13,} bytes  {'kept' if held.get(path.name) == md5 else 'sent'}")
    store.record(control)
    print(f"bucket {SOURCE}: {len(control)} files, {sum(size for _, size, _ in control):,} bytes, control file written")


def main() -> None:
    start(settings())
    seed()


if __name__ == "__main__":
    main()
