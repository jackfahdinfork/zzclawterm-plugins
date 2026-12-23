"""Check the protected signing environment and component version before building."""
import argparse
import os

from components import IDS, component_version, sign_bytes
from github_release import Release, REPOSITORY
from publish import fetch_index


def check_version(store):
    component = store.component
    version = component_version(component)
    index, _ = fetch_index(store)
    if any(r["version"] == version for r in index["releases"]):
        raise ValueError(f"{component} {version} is already published; bump the helper version and Cargo.lock")


def configuration(env):
    if env.get("GITHUB_REPOSITORY") != REPOSITORY or env.get("GITHUB_REF") != "refs/heads/zzclawterm":
        raise ValueError("Native publication is restricted to the zzclawterm branch")
    if not env.get("NATIVE_SIGNING_KEY_B64"):
        raise ValueError("Missing protected native signing key")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--component", required=True, choices=IDS)
    component = parser.parse_args().component
    configuration(os.environ)
    if os.environ.get("HOST_VERSION") != ">=0.3.0, <0.4.0":
        raise ValueError("Use the tested ZzClawTerm host range >=0.3.0, <0.4.0")
    sign_bytes(b"ZzClawTerm native component signing preflight v1\n", component)
    check_version(Release(component))
