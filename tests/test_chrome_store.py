"""Offline Chrome Web Store v2 request and submission checks."""

import json
import unittest
from unittest.mock import Mock, patch

from scripts.chrome_store import ITEM, Store, StoreError, plan, submit


CURRENT, TARGET = "0.4.9", "0.4.10"
PUBLISHER = "00000000-1111-2222-3333-444444444444"
UPLOAD = {"uploadState": "SUCCEEDED", "crxVersion": TARGET}
PUBLISH = {"state": "PENDING_REVIEW"}


def revision(state, number):
    return {"state": state, "distributionChannels": [{"crxVersion": number}]}


def status(pending=None, number=TARGET, *, current=CURRENT, **fields):
    fields["publishedItemRevisionStatus"] = revision("PUBLISHED", current)
    if pending:
        fields["submittedItemRevisionStatus"] = revision(pending, number)
    return fields


class ChromeStoreTests(unittest.TestCase):
    def setUp(self):
        # Every call goes through the real client with only transport and delays mocked.
        https = patch("http.client.HTTPSConnection")
        sleep = patch("time.sleep")
        self.connect = https.start()
        sleep.start()
        self.addCleanup(https.stop)
        self.addCleanup(sleep.stop)
        self.conn = self.connect.return_value
        self.store = Store(PUBLISHER, "test-token")
        self.archive = Mock()
        self.archive.read_bytes.return_value = b"release-zip"

    def responses(self, *items):
        self.conn.reset_mock()
        identity = {"name": self.store.name, "itemId": ITEM}
        self.conn.getresponse.side_effect = [
            Mock(status=200, read=Mock(return_value=json.dumps(identity | item).encode()))
            if isinstance(item, dict) else item for item in items
        ]

    def send(self):
        return submit(self.store, self.archive, TARGET, CURRENT, attempts=2)

    def writes(self):
        return [call.args[1].split(":")[-1] for call in self.conn.request.call_args_list
                if call.args[0] == "POST"]

    def test_verified_upload_and_review_use_fixed_item_and_explicit_options(self):
        self.responses(status(), UPLOAD, status(), PUBLISH, status("PENDING_REVIEW"))
        self.assertEqual(self.send(), "PENDING_REVIEW")
        base = f"/v2/publishers/{PUBLISHER}/items/{ITEM}"
        calls = [call.args for call in self.conn.request.call_args_list]
        self.assertEqual([c[:2] for c in calls], [
            ("GET", base + ":fetchStatus"), ("POST", "/upload" + base + ":upload"),
            ("GET", base + ":fetchStatus"), ("POST", base + ":publish"), ("GET", base + ":fetchStatus")
        ])
        self.assertTrue(all(c.args[0] == "chromewebstore.googleapis.com" for c in self.connect.call_args_list))
        self.assertTrue(all(c[3]["Authorization"] == "Bearer test-token" for c in calls))
        self.assertEqual(calls[1][2], b"release-zip")
        self.assertEqual(calls[1][3]["Content-Type"], "application/zip")
        self.assertEqual(calls[3][3]["Content-Type"], "application/json")
        self.assertEqual(json.loads(calls[3][2]), {
            "publishType": "DEFAULT_PUBLISH", "skipReview": False, "blockOnWarnings": True
        })
        self.assertEqual(self.conn.close.call_count, len(calls))

    def test_async_upload_and_delayed_publication_only_poll_reads(self):
        for progress in ("IN_PROGRESS", "UPLOAD_IN_PROGRESS"):
            with self.subTest(progress=progress):
                self.responses(status(), {"uploadState": progress}, status(lastAsyncUploadState=progress),
                               status(lastAsyncUploadState="SUCCEEDED"), PUBLISH, status(), status(current=TARGET))
                self.assertEqual(self.send(), "PUBLISHED")
                self.assertEqual(self.writes(), ["upload", "publish"])

    def test_manual_retry_recognizes_the_exact_version(self):
        for state, before in [("PUBLISHED", status(current=TARGET)), ("PENDING_REVIEW", status("PENDING_REVIEW"))]:
            self.responses(before)
            self.assertEqual(self.send(), state)
            self.assertEqual(self.writes(), [])

    def test_preflight_protects_other_reviews_and_publication_states(self):
        for before in (
            status(warned=True), status(takenDown=True), status(current="0.4.11"), status(current="0.4.8"),
            status(lastAsyncUploadState="IN_PROGRESS"), status("PENDING_REVIEW", "0.4.11"),
            status("STAGED"), status("PUBLISHED_TO_TESTERS"), status("UNKNOWN"), status("REJECTED"),
            status("CANCELLED"), status("CANCELLED", "0.4.11"), status(current="invalid"), {},
            {"publishedItemRevisionStatus": revision("PUBLISHED_TO_TESTERS", CURRENT)},
            status(submittedItemRevisionStatus={"state": "PENDING_REVIEW", "distributionChannels": []}),
        ):
            with self.subTest(before=before):
                self.responses(before)
                with self.assertRaises(StoreError):
                    self.send()
                self.assertEqual(self.writes(), [])

    def test_previous_async_success_cannot_confirm_a_second_upload(self):
        previous = status(lastAsyncUploadState="SUCCEEDED")
        self.responses(previous, {"uploadState": "IN_PROGRESS"}, previous)
        with self.assertRaisesRegex(StoreError, "Ambiguous"):
            self.send()
        self.assertEqual(self.writes(), ["upload"])
        for state in ("REJECTED", "CANCELLED"):
            self.assertEqual(plan(status(state, "0.4.8"), TARGET), (CURRENT, "READY"))

    def test_upload_requires_correct_item_version_and_stable_store(self):
        for after in (
            [UPLOAD | {"itemId": "other"}], [UPLOAD | {"name": "wrong-publisher"}],
            [UPLOAD | {"crxVersion": CURRENT}], [{"uploadState": "SUCCEEDED"}],
            [{"uploadState": "IN_PROGRESS", "crxVersion": CURRENT}],
            [UPLOAD | {"uploadState": "FAILED"}, status()], [UPLOAD, status("STAGED")],
            [UPLOAD, status(warned=True)], [UPLOAD, status(current=TARGET)],
            [{"uploadState": "IN_PROGRESS"}, status(lastAsyncUploadState="FAILED")],
            [{"uploadState": "IN_PROGRESS"}, status(), status(lastAsyncUploadState="IN_PROGRESS")],
            [TimeoutError()], [Mock(status=200, read=Mock(return_value=b"invalid-json"))],
            [Mock(status=429, read=Mock(return_value=b"test-token"))],
        ):
            with self.subTest(after=after):
                self.responses(status(), *after)
                with self.assertRaises(StoreError) as error:
                    self.send()
                self.assertNotIn("test-token", str(error.exception))
                self.assertEqual(self.writes(), ["upload"])

    def test_uncertain_publish_never_repeats_the_write(self):
        for result in ([TimeoutError()], [Mock(status=500)], [{"state": "STAGED"}],
                       [PUBLISH, status(), status()], [PUBLISH, status("PENDING_REVIEW", "0.4.11")]):
            with self.subTest(result=result):
                self.responses(status(), UPLOAD, status(), *result)
                with self.assertRaises(StoreError):
                    self.send()
                self.assertEqual(self.writes(), ["upload", "publish"])
