import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
import components
import github_release as github
import publish


class PublicationTests(unittest.TestCase):
    def setUp(self):
        # No publication test may reach an authenticated developer's GitHub CLI.
        guard = mock.patch.object(github, "gh", side_effect=AssertionError("unexpected GitHub CLI call"))
        guard.start()
        self.addCleanup(guard.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.release = github.Release("vnc")
        self.index = self.root / "index.json"
        self.index.write_bytes(b"signed index")
        self.package = self.root / "test.zip"
        self.package.write_bytes(b"signed zip")

    def update(self):
        self.release.publish([self.package], self.index, 1, "a"*40, "1.0.0 | >=0.3.0")

    def test_each_component_has_a_unique_channel_and_each_runtime_a_unique_asset(self):
        urls = set()
        self.assertEqual(len({github.index_url(c) for c in components.IDS}), 7)
        for c in components.IDS:
            for t, r in components.component_platforms(c):
                url = github.archive_url(c, "1.2.3", t, r)
                self.assertNotIn(url, urls)
                urls.add(url)
                self.assertEqual(url.rsplit("/", 1)[0], github.index_url(c).rsplit("/", 1)[0])
        self.assertIn(github.BASE + "/x11-ipc2/x11-1.2.3-x86_64-pc-windows-msvc.zip", urls)

    def test_release_title_uses_component_name_and_version(self):
        self.assertEqual(github.release_title("x11", "1.1.1"), "X11 Server · v1.1.1")
        self.assertEqual(github.release_title("browser", "2.0.0"), "Browser Helper · v2.0.0")

    def test_initial_release_includes_signed_index_and_never_replaces_latest(self):
        with mock.patch.object(self.release, "assets", return_value=None), mock.patch.object(github, "gh") as run:
            self.release.publish([self.package], self.index, None, "a"*40, "1.0.0 | >=0.3.0")
            args = run.call_args.args
            self.assertEqual(args[:3], ("release", "create", "native-vnc"))
            self.assertIn("--latest=false", args)
            self.assertIn(str(self.package), args)
            self.assertTrue(args[-1].startswith(str(self.index)+"#"))

    def test_missing_index_in_existing_release_is_not_an_empty_history(self):
        with mock.patch.object(self.release, "assets", return_value={"old.zip": 1}):
            with self.assertRaises(RuntimeError):
                publish.fetch_index(self.release)

    def test_conflicting_archive_never_overwrites_existing_asset_or_index(self):
        with mock.patch.object(self.release, "assets", return_value={"test.zip": 2, "index.json": 1}), \
             mock.patch.object(github, "download", side_effect=lambda _, p, limit: p.write_bytes(b"other")), \
             mock.patch.object(github, "gh") as gh:
            with self.assertRaisesRegex(RuntimeError, "readback"):
                self.update()
            gh.assert_not_called()

    def test_interrupted_promotion_restores_previous_index_and_retry_reuses_verified_zip(self):
        pending = f"pending-{components.digest(self.index.read_bytes())}.json"
        assets = {"test.zip": 2, "index.json": 1, pending: 3}
        def read(url, path, limit):
            path.write_bytes(self.package.read_bytes() if url.endswith(".zip") else self.index.read_bytes())
        with mock.patch.object(self.release, "assets", return_value=assets), \
             mock.patch.object(github, "download", side_effect=read), \
             mock.patch.object(self.release, "update_title") as update_title, \
             mock.patch.object(self.release, "upload") as upload, \
             mock.patch.object(self.release, "rename", side_effect=[None, RuntimeError("rename"), None]) as rename:
            with self.assertRaisesRegex(RuntimeError, "rename"):
                self.update()
            self.assertEqual(rename.call_args_list, [mock.call(1, "previous-1.json"),
                                                     mock.call(3, "index.json"), mock.call(1, "index.json")])
            upload.assert_not_called()
            update_title.assert_not_called()
            rename.side_effect = None
            self.update()
            upload.assert_not_called()
            self.assertEqual(rename.call_args, mock.call(3, "index.json"))
            update_title.assert_called_once_with("VNC Helper · v1.0.0")

    def test_title_is_only_updated_when_the_existing_name_differs(self):
        title = "VNC Helper · v1.0.3"
        release = {"id": 123, "name": "previous"}
        with mock.patch.object(self.release, "release", return_value=release), \
             mock.patch.object(github, "gh") as run:
            self.release.update_title(title)
            run.assert_called_once_with("api", "--method", "PATCH", f"{self.release.api}/123",
                                        "-f", f"name={title}")
            release["name"] = title
            run.reset_mock()
            self.release.update_title(title)
            run.assert_not_called()

    def test_untrusted_index_is_rejected_before_publication(self):
        self.index.write_text(json.dumps(dict(index="{}", signature="invalid")))
        with mock.patch.object(publish, "verify_signature", side_effect=ValueError("bad signature")):
            with self.assertRaisesRegex(ValueError, "bad signature"):
                publish.read_index(self.index, "vnc")

    @unittest.skipUnless(shutil.which("minisign"), "requires minisign")
    def test_signed_matrix_preserves_history_and_detects_a_stale_publication(self):
        key, public = self.root/"test.key", self.root/"test.pub"
        subprocess.run(["minisign", "-G", "-W", "-s", key, "-p", public],
                       check=True, stdout=subprocess.DEVNULL)
        host, revision = ">=0.3.0, <0.4.0", "a"*40
        source = self.root/"build"
        source.mkdir()
        store = mock.Mock(component="vnc")
        store.fetch_index.return_value = None
        def prepare(version):
            for i, (target, runtime) in enumerate(sorted(components.component_platforms("vnc"))):
                payload = self.root/f"{version}-{i}"
                payload.mkdir()
                (payload/components.package_entry("vnc", target)).write_bytes(b"fixture")
                components.write_package(payload, source/f"{i}.zip", "vnc", version, host, target, runtime, revision)
            with mock.patch.object(components, "component_version", return_value=version):
                publish.prepare(source, self.root/version, store, revision, host)
        env = {"NATIVE_SIGNING_KEY_B64": base64.b64encode(key.read_bytes()).decode()}
        with mock.patch.object(components, "PUBLIC_KEY", public), mock.patch.dict(os.environ, env):
            os.environ.pop("NATIVE_SIGNING_KEY_FILE", None)
            prepare("1.0.0")
            def previous(path):
                shutil.copyfile(self.root/"1.0.0/index.json", path)
                return 1
            store.fetch_index.side_effect = previous
            prepare("1.0.1")
            index = publish.read_index(self.root/"1.0.1/index.json", "vnc")
            self.assertEqual(len(index["releases"]), 2 * len(components.component_platforms("vnc")))
            with mock.patch.object(components, "component_version", return_value="1.0.1"):
                publish.publish(self.root/"1.0.1", store, revision, host)
                store.publish.assert_called_once()
                store.fetch_index.side_effect = None
                with self.assertRaisesRegex(ValueError, "history"):
                    publish.publish(self.root/"1.0.1", store, revision, host)
                store.publish.assert_called_once()
