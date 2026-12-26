"""Chrome Web Store v2 client and guarded submission for Xpert."""

import http.client
import json
import re
import time


ITEM = "dghoikefdkdgbbhngpkjecknlhhhoooa"
IN_PROGRESS = {"IN_PROGRESS", "UPLOAD_IN_PROGRESS"}


class StoreError(RuntimeError):
    """A safe-to-display failure without response bodies or credentials."""


class PublishUnconfirmed(StoreError):
    """The submission request was sent, but its outcome needs reconciliation."""


class Store:
    def __init__(self, publisher, token):
        if not re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", publisher) or not token:
            raise StoreError("Configure the publisher ID and Google authentication")
        self.name = f"publishers/{publisher}/items/{ITEM}"
        self.token = token

    def _request(self, operation, body=None):
        upload = operation == "upload"
        path = f"{'/upload' if upload else ''}/v2/{self.name}:{operation}"
        headers = {"Authorization": "Bearer " + self.token}
        if body is not None:
            headers["Content-Type"] = "application/zip" if upload else "application/json"
        connection = http.client.HTTPSConnection("chromewebstore.googleapis.com", timeout=60)
        try:
            connection.request("GET" if body is None else "POST", path, body, headers)
            response = connection.getresponse()
            if response.status != 200:
                raise StoreError(f"{operation} returned HTTP {response.status}. Check the store dashboard before retrying.")
            data = json.loads(response.read())
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise StoreError(f"Could not confirm {operation}. Check the store dashboard before retrying.") from error
        finally:
            connection.close()
        if not isinstance(data, dict) or data.get("name") != self.name or data.get("itemId") != ITEM:
            raise StoreError(f"Unexpected Xpert identity in {operation} response")
        return data

    def status(self):
        return self._request("fetchStatus")

    def upload(self, archive):
        return self._request("upload", archive.read_bytes())

    def publish(self):
        return self._request("publish", json.dumps({
            "publishType": "DEFAULT_PUBLISH", "skipReview": False, "blockOnWarnings": True
        }).encode())


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", value):
        raise StoreError("Expected an Xpert version in MAJOR.MINOR.PATCH format")
    return tuple(map(int, value.split(".")))


def revision(status, key):
    info = status.get(key + "ItemRevisionStatus")
    if info is None and key == "submitted":
        return None, None
    if not isinstance(info, dict):
        raise StoreError("Expected an existing published Xpert release")
    channels = info.get("distributionChannels")
    if not isinstance(channels, list) or len(channels) != 1 or not isinstance(channels[0], dict):
        raise StoreError("Check the distribution channels in the store dashboard")
    number = channels[0].get("crxVersion")
    version(number)
    return info.get("state"), number


def plan(status, target):
    """Return the current version and whether this exact upload is safe to start."""
    if status.get("warned") or status.get("takenDown"):
        raise StoreError("Resolve the policy notice in the store dashboard")
    state, current = revision(status, "published")
    if state != "PUBLISHED":
        raise StoreError("Expected the public release channel")
    if version(target) < version(current):
        raise StoreError(f"The store already has a newer version ({current})")
    if target == current:
        return current, "PUBLISHED"
    pending, number = revision(status, "submitted")
    if pending == "PENDING_REVIEW" and number == target:
        return current, pending
    if number and not (pending in {"REJECTED", "CANCELLED"} and version(number) < version(target)):
        raise StoreError(f"Resolve the existing submission for {number} before uploading {target}")
    if status.get("lastAsyncUploadState") in IN_PROGRESS:
        raise StoreError("Another upload is processing. Retry after it finishes.")
    return current, "READY"


def submit(store, archive, target, current, *, attempts=18):
    """Write once per operation. Only poll the read endpoint after a write."""
    before = store.status()
    initial, action = plan(before, target)
    if action != "READY":
        return action
    if initial != current:
        raise StoreError("The published version changed during preflight. Retry the checks.")
    result = store.upload(archive)
    upload_state = result.get("uploadState")
    if result.get("crxVersion", target) != target:
        raise StoreError("The uploaded version differs from the requested release. Inspect the draft.")
    if upload_state in IN_PROGRESS:
        # The API retains the last asynchronous result for 24 hours, without a version.
        # A second success must be preceded by an observed state transition.
        previous_success = before.get("lastAsyncUploadState") == "SUCCEEDED"
        for _ in range(attempts):
            time.sleep(5)
            status = store.status()
            upload_state = status.get("lastAsyncUploadState")
            if upload_state in IN_PROGRESS:
                previous_success = False
            if upload_state == "SUCCEEDED" and previous_success:
                raise StoreError("Ambiguous asynchronous upload result. Check the store draft.")
            if upload_state in {"SUCCEEDED", "FAILED"}:
                break
    else:
        if upload_state != "SUCCEEDED" or result.get("crxVersion") != target:
            raise StoreError("The store did not confirm the uploaded version. Inspect the draft.")
        status = store.status()
    if upload_state != "SUCCEEDED":
        raise StoreError("Upload incomplete. Inspect the draft before retrying.")
    if plan(status, target) != (current, "READY"):
        raise StoreError("Store state changed during upload. Inspect the draft.")
    try:
        return publish_and_confirm(store, target, attempts)
    except StoreError as error:
        raise PublishUnconfirmed(str(error)) from error


def publish_and_confirm(store, target, attempts):
    result = store.publish()
    if result.get("state") not in {"PENDING_REVIEW", "PUBLISHED"}:
        raise StoreError("Check the submission outcome in the store dashboard")
    for _ in range(attempts):
        status = store.status()
        _, action = plan(status, target)
        if action in {"PENDING_REVIEW", "PUBLISHED"}:
            return action
        time.sleep(5)
    raise StoreError("Submission sent. Verify the version in the store dashboard before retrying.")
