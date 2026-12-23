"""Read-only acceptance of the public signed index and selected release packages."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
from components import IDS, MAX_ARCHIVE, component_platforms, digest, inspect, verify_signature
from github_release import MAX_INDEX, download, index_url
from publish import read_index


def verify(components, version):
    with tempfile.TemporaryDirectory(prefix="native-public-") as temporary:
        root = Path(temporary)
        index = root / "index.json"
        releases = []
        for component in components:
            download(index_url(component), index, MAX_INDEX)
            catalog = read_index(index, component)
            releases.extend(r for r in catalog["releases"] if r["version"] == version)
        for component in components:
            selected = [r for r in releases if r["component"] == component]
            expected = component_platforms(component)
            if len(selected) != len(expected) or {(r["target"], r["runtime"]) for r in selected} != expected:
                raise ValueError("incomplete public platform matrix: " + component)
        for release in releases:
            package = root / "component.zip"
            download(release["url"], package, MAX_ARCHIVE)
            if package.stat().st_size != release["size"] or digest(package.read_bytes()) != release["sha256"]:
                raise ValueError("public package digest/size mismatch")
            manifest, files = inspect(package)
            verify_signature(files["component.json"], files["component.minisig"].decode(), release["component"])
            for field, manifest_field in (("component", "component"), ("version", "component_version"),
                                          ("host_version", "host_version"), ("ipc_version", "ipc_version"),
                                          ("target", "target"), ("runtime", "runtime")):
                if release[field] != manifest[manifest_field]:
                    raise ValueError("public index and package disagree: " + field)
        return {"status": "verified", "version": version, "components": components, "packages": len(releases)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--component", choices=IDS, action="append")
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.component or list(IDS), args.version), indent=2))
