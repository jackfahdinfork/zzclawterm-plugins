"""Sign an inspected Windows CI archive locally; CI never receives the secret."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

import components
import prepare_x11

PUBLIC_KEY = Path(__file__).with_name("x11-public-key.txt")
BASE = "https://github.com/jackfahdinfork/zzclawterm-plugins/releases/download/x11-ipc2"


def sign(payload, key):
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "payload"
        data.write_bytes(payload)
        subprocess.run(["minisign", "-S", "-s", key, "-m", data], check=True)
        subprocess.run(["minisign", "-V", "-H", "-q", "-p", PUBLIC_KEY, "-m", data], check=True)
        return data.with_suffix(".minisig").read_bytes()


def stage(archive, revision, key, output):
    manifest, files = components.inspect(archive)
    if any(manifest[k] != v for k, v in {
        "component": "x11", "component_version": components.component_version("x11"),
        "ipc_version": 2, "target": prepare_x11.TARGET, "runtime": "windows-msvc",
        "build_id": revision, "host_version": ">=0.3.0, <0.4.0",
    }.items()) or "component.minisig" in files:
        raise ValueError("Unexpected X11 build identity")
    source = json.loads(files["vcxsrv/SOURCE.json"])
    if source["revision"] != prepare_x11.REVISION or source["repository"] != prepare_x11.REPOSITORY:
        raise ValueError("Unexpected server source")
    for name in ("vcxsrv.exe", "xkbcomp.exe", "COPYING", "NOTICE.md"):
        if not files.get("vcxsrv/" + name):
            raise ValueError("Incomplete X11 runtime")
    files["component.minisig"] = sign(files["component.json"], key)
    version = manifest["component_version"]
    output.mkdir(parents=True, exist_ok=True)
    package = output / f"x11-{version}-{prepare_x11.TARGET}.zip"
    with zipfile.ZipFile(package, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as dest:
        for name, data in files.items():
            dest.writestr(name, data)
    components.inspect(package)
    release = {k: manifest[k] for k in ("component", "host_version", "ipc_version", "runtime", "target")}
    release.update(version=version, size=package.stat().st_size, sha256=components.digest(package.read_bytes()),
                   url=f"{BASE}/{package.name}")
    index = json.dumps({"schema_version": 1, "releases": [release]}, sort_keys=True)
    envelope = {"index": index, "signature": sign(index.encode(), key).decode()}
    (output / "index.json").write_text(json.dumps(envelope), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--revision", required=True, help="Verified SHA of the successful CI run")
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    stage(args.archive, args.revision, args.key, args.output)
