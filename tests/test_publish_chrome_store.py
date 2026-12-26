"""Run the orchestration with local fixtures, without GitHub or Google credentials."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from scripts import publish_chrome_store as workflow
from scripts.chrome_store import StoreError


TAG = "v0.4.2"
SHA = "a" * 40
CURRENT = "0.4.1"


def state(name, number):
    return {"state": name, "distributionChannels": [{"crxVersion": number}]}


def status(submitted=None):
    result = {"publishedItemRevisionStatus": state("PUBLISHED", CURRENT)}
    if submitted:
        result["submittedItemRevisionStatus"] = state(submitted, TAG[1:])
    return result


class StoreWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.store = Mock()
        self.store.status.return_value = status()
        self.latest = {"tagName": TAG, "isDraft": False, "isPrerelease": False}
        self.prior = {}
        self.calls = []

        def command(*args):
            self.calls.append(args)
            if args[:2] == ("git", "rev-parse"):
                return SHA if TAG in args[-1] else "b" * 40
            if args[:2] == ("git", "merge-base"):
                return ""
            if args[:3] == ("gh", "release", "view"):
                return json.dumps(self.latest)
            if args[:2] == ("gh", "api"):
                return self.prior.get(args[2].split("/")[-2], "")
            raise AssertionError(args)

        self.start(patch.object(workflow, "command", side_effect=command))
        self.start(patch.dict(os.environ, GITHUB_RUN_ID="1"))
        self.start(patch.object(workflow, "log"))

    def start(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def posts(self):
        return [args for args in self.calls if "POST" in args]

    def test_invalid_release_stops_before_store_access(self):
        for tag, sha, overrides in (
            ("../tag", "", {}), ("v0.4.1", "", {}), (TAG, "stale", {}),
            (TAG, SHA, {"isDraft": True}), (TAG, SHA, {"isPrerelease": True})
        ):
            with self.subTest(tag=tag, sha=sha, overrides=overrides), self.assertRaises(StoreError):
                with patch.dict(self.latest, overrides):
                    workflow.run(self.store, "submit", tag, sha)
        self.assertEqual(self.store.method_calls, [])

    @patch.object(workflow, "submit", return_value="PENDING_REVIEW")
    @patch.object(workflow, "verify_package")
    @patch.object(workflow, "release_files", return_value=(Mock(read_bytes=lambda: b"zip"), Mock()))
    def test_auto_release_and_manual_check_share_preflight(self, files, verify, submit):
        workflow.run(self.store, "check", TAG)
        self.assertEqual([c.args[1] for c in files.call_args_list], [TAG, "v" + CURRENT])
        verify.assert_called_once()
        submit.assert_not_called()
        self.assertEqual(self.posts(), [])
        workflow.run(self.store, "submit", TAG, SHA)
        submit.assert_called_once_with(self.store, files.return_value[0], TAG[1:], CURRENT)
        self.assertIn("state=pending", self.posts()[0])
        self.store.status.return_value = status("PENDING_REVIEW")
        self.prior[SHA] = "pending"
        workflow.run(self.store, "submit", TAG)
        self.assertEqual(submit.call_count, 1)
        self.assertEqual(len(self.posts()), 1)

    def test_review_tracking_only_updates_existing_pending_checks(self):
        self.store.status.return_value = status("REJECTED")
        workflow.run(self.store, "monitor", "")
        self.assertEqual(self.posts(), [])

        self.prior = {SHA: "pending", "b" * 40: "pending"}
        self.store.status.return_value = status()
        workflow.run(self.store, "monitor", "")
        self.assertIn("state=success", self.posts()[0])
        self.store.status.return_value = status("REJECTED")
        with self.assertRaisesRegex(StoreError, "REJECTED"):
            workflow.run(self.store, "monitor", "")
        self.assertIn("state=failure", self.posts()[-1])
        self.assertEqual(self.store.upload.call_count + self.store.publish.call_count, 0)

    @patch.object(workflow, "submit", side_effect=workflow.PublishUnconfirmed("Timeout"))
    @patch.object(workflow, "verify_package")
    @patch.object(workflow, "release_files", return_value=(Mock(read_bytes=lambda: b"zip"), Mock()))
    def test_uncertain_publish_stays_visible_to_the_review_monitor(self, files, verify, submit):
        with self.assertRaisesRegex(StoreError, "Timeout"):
            workflow.run(self.store, "submit", TAG, SHA)
        self.assertIn("state=pending", self.posts()[0])
        self.assertIn("description=Xpert 0.4.2 • UNCONFIRMED", self.posts()[0])
        self.prior[SHA] = "pending"
        self.store.status.return_value = {"publishedItemRevisionStatus": state("PUBLISHED", TAG[1:])}
        workflow.run(self.store, "monitor", "")
        self.assertIn("state=success", self.posts()[-1])
        submit.assert_called_once()

    def test_matching_checksum_alone_cannot_replace_tag_contents(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / TAG).mkdir()
            data = json.dumps({"manifest_version": 3, "name": "Xpert", "version": TAG[1:]}).encode()
            archive = root / TAG / f"xpert-{TAG}-chrome-web-store.zip"
            with ZipFile(archive, "w") as package:
                package.writestr("manifest.json", data)
            (root / TAG / "SHA256SUMS").write_text(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}")
            with patch.object(workflow, "command", return_value="manifest.json"), \
                    patch("subprocess.check_output", return_value=b"changed"):
                with self.assertRaisesRegex(StoreError, "contents differ"):
                    workflow.release_files(root, TAG, SHA)
