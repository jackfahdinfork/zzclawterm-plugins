import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
import components
import prepare_x11
import sign_x11


class SlimRuntime(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runtime = Path(tmp.name) / "vcxsrv"

    def archive(self, extra=None, omit=None):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for name in prepare_x11.REQUIRED - {omit}:
                archive.writestr(f"{prepare_x11.STEM}/{name}", b"runtime")
            if extra:
                archive.writestr(extra, b"extra")
        return data.getvalue()

    def stage(self, data, expected=None):
        with patch.dict(os.environ, ZZCLAWTERM_X11_ARCHIVE=""), \
                patch.object(prepare_x11, "SHA256", expected or components.digest(data)), \
                patch("urllib.request.urlopen", return_value=io.BytesIO(data)) as download:
            prepare_x11.stage(prepare_x11.TARGET, self.runtime)
            download.assert_called_once_with(prepare_x11.URL, timeout=90)

    def test_preserves_layout_and_binds_source_to_download(self):
        data = self.archive(f"{prepare_x11.STEM}/locale/locale.alias")
        self.stage(data)
        self.assertEqual((self.runtime / "locale/locale.alias").read_bytes(), b"extra")
        self.assertEqual((self.runtime / "vcxsrv.exe").read_bytes(), b"runtime")
        source = json.loads((self.runtime / "SOURCE.json").read_bytes())
        self.assertEqual(source["archive"], prepare_x11.URL)
        self.assertEqual(source["sha256"], components.digest(data))
        files = {p.relative_to(self.runtime.parent).as_posix(): p.read_bytes()
                 for p in self.runtime.rglob("*") if p.is_file()}
        with patch.object(prepare_x11, "SHA256", components.digest(data)):
            prepare_x11.validate_runtime(files)
            source["sha256"] = "0" * 64
            files["vcxsrv/SOURCE.json"] = json.dumps(source)
            with self.assertRaisesRegex(ValueError, "Unexpected ZzXsrv release"):
                prepare_x11.validate_runtime(files)

    def test_local_archive_must_match_the_same_pin(self):
        local = self.runtime.parent / "slim.zip"
        local.write_bytes(self.archive())
        with patch.dict(os.environ, ZZCLAWTERM_X11_ARCHIVE=str(local)), \
                self.assertRaisesRegex(ValueError, "checksum"):
            prepare_x11.stage(prepare_x11.TARGET, self.runtime)

    def test_rejects_replaced_archive_before_extraction(self):
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.stage(self.archive(), "0" * 64)
        self.assertFalse(self.runtime.exists())

    def test_rejects_missing_software_renderer(self):
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.stage(self.archive(omit="swrast_dri.dll"))

    def test_rejects_paths_outside_runtime(self):
        with self.assertRaisesRegex(ValueError, "archive entry"):
            self.stage(self.archive(f"{prepare_x11.STEM}/../escape"))
        self.assertFalse((self.runtime.parent / "escape").exists())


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
            (runtime / "SOURCE.json").write_text(json.dumps(prepare_x11.source()))
            for name in prepare_x11.REQUIRED | {"NOTICE.md"}:
                (runtime / name).parent.mkdir(parents=True, exist_ok=True)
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
