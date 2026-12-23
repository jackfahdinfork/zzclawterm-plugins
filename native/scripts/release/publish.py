"""Prepare a signed component release, then publish without access to signing keys."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

import components
from components import digest, inspect, sign_bytes, sign_package, verify_signature
from github_release import MAX_INDEX, Release, archive_url, index_url


def release_record(path: Path) -> dict:
    manifest, files = inspect(path)
    component = manifest["component"]
    verify_signature(files["component.json"], files["component.minisig"].decode(), component)
    record = {k: manifest[k] for k in ("component", "host_version", "ipc_version", "target", "runtime")}
    record.update(version=manifest["component_version"], size=path.stat().st_size, sha256=digest(path.read_bytes()))
    record["url"] = archive_url(*identity(record))
    return record


def identity(release):
    return tuple(release[k] for k in ("component", "version", "target", "runtime"))


def merge(index, releases):
    if set(index) != {"schema_version", "releases"} or index["schema_version"] != 1:
        raise ValueError("unsupported native index")
    entries = {}
    for release in [*index["releases"], *releases]:
        key = identity(release)
        if key in entries and entries[key] != release:
            raise ValueError("published native version cannot be replaced")
        entries[key] = release
    if len(entries) > 10_000:
        raise ValueError("native index capacity exceeded")
    return {"schema_version": 1, "releases": [entries[key] for key in sorted(entries)]}


def read_index(path, component):
    if path.stat().st_size > MAX_INDEX:
        raise ValueError("native index size limit")
    envelope = json.loads(path.read_text(encoding="utf-8"))
    verify_signature(envelope["index"].encode(), envelope["signature"], component)
    index = json.loads(envelope["index"])
    if merge(index, []) != index:
        raise ValueError("invalid native index ordering or duplicate entry")
    for entry in index["releases"]:
        if entry["component"] != component or entry["url"] != archive_url(*identity(entry)):
            raise ValueError("incorrect component channel or archive URL")
    return index


def fetch_index(store):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "index.json"
        previous = store.fetch_index(path)
        if previous is None:
            return {"schema_version": 1, "releases": []}, None
        return read_index(path, store.component), previous


def validate_build(paths, component, revision, host):
    expected = components.component_platforms(component)
    platforms = set()
    for path in paths:
        manifest, files = inspect(path)
        if any(manifest[k] != v for k, v in {
            "component": component, "component_version": components.component_version(component),
            "build_id": revision, "ipc_version": components.ipc_version(component), "host_version": host,
        }.items()):
            raise ValueError("component build identity mismatch")
        if component == "x11":
            import prepare_x11
            source = json.loads(files["vcxsrv/SOURCE.json"])
            if source["revision"] != prepare_x11.REVISION or source["repository"] != prepare_x11.REPOSITORY:
                raise ValueError("unexpected X11 source")
            for name in ("vcxsrv.exe", "xkbcomp.exe", "COPYING", "NOTICE.md"):
                if not files.get("vcxsrv/" + name):
                    raise ValueError("incomplete X11 runtime")
        platforms.add((manifest["target"], manifest["runtime"]))
    if len(paths) != len(expected) or platforms != expected:
        raise ValueError("incomplete component platform matrix")


def prepare(directory, output, store, revision, host):
    packages = sorted(directory.glob("*.zip"))
    component = store.component
    validate_build(packages, component, revision, host)
    old, _ = fetch_index(store)
    output.mkdir(parents=True, exist_ok=False)
    records = []
    for package in packages:
        signed = output / package.name
        shutil.copyfile(package, signed)
        sign_package(signed)
        record = release_record(signed)
        target = output / record["url"].rsplit("/", 1)[1]
        if target != signed:
            signed.rename(target)
        records.append(record)
    raw = json.dumps(merge(old, records), sort_keys=True, separators=(",", ":"))
    envelope = {"index": raw, "signature": sign_bytes(raw.encode(), component)}
    index = output / "index.json"
    index.write_text(json.dumps(envelope) + "\n", encoding="utf-8")
    read_index(index, component)


def publish(directory, store, revision, host):
    component = store.component
    packages = sorted(directory.glob("*.zip"))
    validate_build(packages, component, revision, host)
    records = [release_record(p) for p in packages]
    for path, entry in zip(packages, records):
        if path.name != entry["url"].rsplit("/", 1)[1]:
            raise ValueError("unexpected package name")
    index = directory / "index.json"
    signed = read_index(index, component)
    old, previous = fetch_index(store)
    if signed != merge(old, records):
        raise ValueError("signed index no longer matches release history")
    if signed != old:
        version = records[0]["version"]
        store.publish(packages, index, previous, revision, f"{version} | {host}")
    return dict(status="published", index_url=index_url(component), index_sha256=digest(index.read_bytes()),
                build_id=revision, releases=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("prepare", "publish"))
    parser.add_argument("--component", required=True, choices=components.IDS)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--host-version", required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    store = Release(args.component)
    if args.operation == "prepare":
        prepare(args.directory, args.output, store, args.revision, args.host_version)
    else:
        report = publish(args.directory, store, args.revision, args.host_version)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
