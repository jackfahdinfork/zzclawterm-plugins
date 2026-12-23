import os
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
import components
import preflight


class PreflightTests(unittest.TestCase):
    def test_published_version_is_rejected_on_every_channel(self):
        for component in components.IDS:
            store = mock.Mock(component=component)
            index = dict(releases=[dict(version=components.component_version(component))])
            with mock.patch.object(preflight, "fetch_index", return_value=(index, 1)):
                with self.assertRaisesRegex(ValueError, "already published"):
                    preflight.check_version(store)

    def test_read_failure_does_not_authorize_first_publication(self):
        store = mock.Mock(component="vnc")
        store.fetch_index.return_value = None
        preflight.check_version(store)
        store.fetch_index.side_effect = RuntimeError("read failed")
        with self.assertRaises(RuntimeError):
            preflight.check_version(store)
        store.publish.assert_not_called()

    def test_publication_requires_fork_branch_and_protected_key(self):
        env = dict(GITHUB_REF="refs/heads/zzclawterm", GITHUB_REPOSITORY="jackfahdinfork/zzclawterm-plugins",
                   NATIVE_SIGNING_KEY_B64="fixture")
        preflight.configuration(env)
        for key in env:
            with self.subTest(key=key), self.assertRaises(ValueError):
                preflight.configuration({k: v for k, v in env.items() if k != key})
        with self.assertRaises(ValueError):
            preflight.configuration(dict(env, GITHUB_REF="refs/heads/main"))

    def test_invalid_key_encoding_is_redacted(self):
        with mock.patch.dict(os.environ, {"NATIVE_SIGNING_KEY_B64": "bad secret!"}, clear=True):
            with self.assertRaisesRegex(ValueError, "^Invalid signing key encoding$"):
                components.sign_bytes(b"message", "rdp")
