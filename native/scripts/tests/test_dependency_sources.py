"""Check the native consumer, where Cargo resolves all workspace patches."""

from pathlib import Path
import unittest

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


ROOT = Path(__file__).resolve().parents[2]


class NativeDependencyTests(unittest.TestCase):
    def test_remote_desktop_packages_resolve_to_one_revision_per_fork(self):
        manifest = tomllib.loads((ROOT / "Cargo.toml").read_text(encoding="utf-8"))
        packages = tomllib.loads((ROOT / "Cargo.lock").read_text(encoding="utf-8"))["package"]
        deps = manifest["workspace"]["dependencies"]
        patches = manifest["patch"]["crates-io"]
        families = {
            "IronRDP": (patches["ironrdp-client"], {"ironrdp-client", "ironrdp-connector"}),
            "picky-rs": (patches["picky"], {"picky", "picky-asn1", "picky-asn1-der", "picky-asn1-x509"}),
            "sspi-rs": (patches["sspi"], {"sspi", "winscard"}),
            "vnc-rs": (deps["vnc"], {"vnc-rs"}),
        }
        for repo, (pin, required) in families.items():
            with self.subTest(repo=repo):
                url = f"https://github.com/jackfahdinfork/{repo}"
                self.assertEqual(pin["git"], url)
                rev = pin["rev"]
                self.assertRegex(rev, r"^[0-9a-f]{40}$")
                source = f"git+{url}?rev={rev}#{rev}"
                seen = set()
                for package in packages:
                    name = package["name"]
                    if name in required or (repo == "IronRDP" and name.startswith("ironrdp-")):
                        self.assertNotIn(name, seen)
                        self.assertEqual(package.get("source"), source, name)
                        seen.add(name)
                self.assertFalse(required - seen, required - seen)
