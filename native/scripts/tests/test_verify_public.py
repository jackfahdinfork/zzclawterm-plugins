import json
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
import verify_public
import github_release
import publish


class PublicVerificationTests(unittest.TestCase):
    def test_rejects_incomplete_matrix_before_downloading_archives(self):
        def download(url, path, limit):
            path.write_text(json.dumps(dict(index=json.dumps(dict(schema_version=1, releases=[])), signature="signed")))
        with mock.patch.object(verify_public, "download", side_effect=download) as fetch, mock.patch.object(publish, "verify_signature"):
            with self.assertRaisesRegex(ValueError, "incomplete public platform matrix"):
                verify_public.verify(["vnc"], "1.0.0")
            self.assertEqual(fetch.call_count, 1)

    def test_untrusted_index_never_downloads_packages(self):
        def download(url, path, limit):
            path.write_text(json.dumps(dict(index="{}", signature="wrong")))
        with mock.patch.object(verify_public, "download", side_effect=download) as fetch, mock.patch.object(publish, "verify_signature", side_effect=ValueError("signature")):
            with self.assertRaises(ValueError): verify_public.verify(["vnc"], "1.0.0")
            self.assertEqual(fetch.call_count, 1)

    def test_package_size_mismatch_rejected_before_manifest_use(self):
        releases = [dict(component="vnc", version="1.0.0", target=t, runtime=r,
                         url=github_release.archive_url("vnc", "1.0.0", t, r), size=100, sha256="a" * 64)
                    for t, r in sorted(verify_public.component_platforms("vnc"))]
        def download(url, path, limit):
            if url == github_release.index_url("vnc"):
                path.write_text(json.dumps(dict(index=json.dumps(dict(schema_version=1, releases=releases)), signature="signed")))
            else: path.write_bytes(b"truncated")
        with mock.patch.object(verify_public, "download", side_effect=download), mock.patch.object(publish, "verify_signature"), mock.patch.object(verify_public, "inspect") as inspect:
            with self.assertRaisesRegex(ValueError, "digest/size mismatch"):
                verify_public.verify(["vnc"], "1.0.0")
            inspect.assert_not_called()

    def test_untrusted_url_is_rejected_without_network(self):
        with mock.patch.object(github_release, "build_opener") as open_url:
            with self.assertRaises(ValueError):
                verify_public.download("https://example.com/native/v1/a.zip", Path("unused"), 100)
            open_url.assert_not_called()

    def test_x11_uses_separate_index_and_single_windows_platform(self):
        payload = b"signed-package"
        release = dict(component="x11", version="1.0.0", host_version=">=2.0.8", ipc_version=1,
                       target="x86_64-pc-windows-msvc", runtime="windows-msvc",
                       url=github_release.archive_url("x11", "1.0.0", "x86_64-pc-windows-msvc", "windows-msvc"),
                       size=len(payload), sha256=verify_public.digest(payload))
        manifest = dict(release, component_version="1.0.0")
        index_url = github_release.index_url("x11")
        def download(url, path, limit):
            if url == index_url:
                path.write_text(json.dumps(dict(index=json.dumps(dict(schema_version=1, releases=[release])), signature="signed")))
            elif url == release["url"]:
                path.write_bytes(payload)
            else:
                self.fail("X11 must not read the legacy index")
        with mock.patch.object(verify_public, "download", side_effect=download), mock.patch.object(publish, "verify_signature"), mock.patch.object(verify_public, "verify_signature"), mock.patch.object(verify_public, "inspect", return_value=(manifest, {"component.json": b"{}", "component.minisig": b"signed"})):
            self.assertEqual(verify_public.verify(["x11"], "1.0.0")["packages"], 1)

    def test_mtp_never_uses_the_legacy_index(self):
        seen = []
        def download(url, path, limit):
            seen.append(url)
            path.write_text(json.dumps(dict(index=json.dumps(dict(schema_version=1, releases=[])), signature="signed")))
        with mock.patch.object(verify_public, "download", side_effect=download), mock.patch.object(publish, "verify_signature"):
            with self.assertRaisesRegex(ValueError, "incomplete public platform matrix"):
                verify_public.verify(["mtp"], "1.0.0")
        self.assertEqual(seen, [github_release.index_url("mtp")])

    def test_only_one_redirect_to_the_release_asset_service_is_allowed(self):
        from urllib.request import Request
        redirect = github_release.AssetRedirect()
        origin = Request(github_release.index_url("rdp"))
        cdn = "https://release-assets.githubusercontent.com/github-production-release-asset/123/file?test=1"
        first = redirect.redirect_request(origin, None, 302, "", {}, cdn)
        self.assertEqual(first.full_url, cdn)
        for request, dest in [(first, cdn), (origin, cdn.replace("https", "http")),
                              (origin, cdn.replace(".com/", ".com.example/")),
                              (origin, cdn.replace("github-production-release-asset", "other"))]:
            with self.assertRaises(ValueError):
                redirect.redirect_request(request, None, 302, "", {}, dest)
