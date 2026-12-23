import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
import components
import prepare_x11
import sign_x11


class Release(unittest.TestCase):
    @unittest.skipUnless(shutil.which("minisign"), "requires minisign")
    def test_signed_release_binds_build_and_zip_and_rejects_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key, public = root / "test.key", root / "test.pub"
            subprocess.run(["minisign", "-G", "-W", "-s", key, "-p", public],
                           check=True, stdout=subprocess.DEVNULL)
            payload, archive, output = root / "payload", root / "test.zip", root / "signed"
            runtime = payload / "vcxsrv"
            runtime.mkdir(parents=True)
            (runtime / "SOURCE.json").write_text(json.dumps(dict(
                revision=prepare_x11.REVISION, repository=prepare_x11.REPOSITORY)))
            for name in ("vcxsrv.exe", "xkbcomp.exe", "COPYING", "NOTICE.md"):
                (runtime / name).write_bytes(b"test")
            (payload / "zzclawterm-x11-helper.exe").write_bytes(b"test")
            components.write_package(payload, archive, "x11", components.component_version("x11"),
                                     ">=0.3.0, <0.4.0", prepare_x11.TARGET, "windows-msvc", "a"*40)
            with patch.object(sign_x11, "PUBLIC_KEY", public):
                with self.assertRaises(ValueError):
                    sign_x11.stage(archive, "b"*40, key, output)
                sign_x11.stage(archive, "a"*40, key, output)
                with self.assertRaises(FileExistsError):
                    sign_x11.stage(archive, "a"*40, key, output)
            envelope = json.loads((output / "index.json").read_text())
            release = json.loads(envelope["index"])["releases"][0]
            package = output / release["url"].rsplit("/", 1)[1]
            self.assertEqual(release["sha256"], components.digest(package.read_bytes()))
            self.assertIn("component.minisig", components.inspect(package)[1])
