"""Submit the tested Xpert GitHub release and track its Chrome Web Store review."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from scripts.chrome_store import PublishUnconfirmed, Store, StoreError, plan, revision, submit, version
from scripts.store_package import package_files, verify_package


REPO = "timerring/Xpert"
CONTEXT = "Chrome Web Store / review"


def command(*args):
    env = os.environ.copy()
    env.pop("CWS_TOKEN", None)
    return subprocess.check_output(args, env=env, text=True).strip()


def commit(tag):
    if not tag.startswith("v"):
        raise StoreError("Use a tag such as v0.4.1")
    version(tag[1:])
    sha = command("git", "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}")
    command("git", "merge-base", "--is-ancestor", sha, "HEAD")
    return sha


def release_files(root, tag, sha):
    directory = root / tag
    name = f"xpert-{tag}-chrome-web-store.zip"
    command("gh", "release", "download", tag, "--repo", REPO, "--dir", str(directory),
            "--pattern", name, "--pattern", "SHA256SUMS")
    archive, checksums = directory / name, directory / "SHA256SUMS"
    verify_package(tag, archive, checksums)
    # Verify the contents against Git as well as the two replaceable release assets.
    with ZipFile(archive) as package:
        paths = command("git", "ls-tree", "-r", "--name-only", sha).splitlines()
        expected = package_files(paths)
        if sorted(package.namelist()) != expected:
            raise StoreError("Package file list differs from the release commit")
        for path in expected:
            if package.read(path) != subprocess.check_output(["git", "show", f"{sha}:{path}"]):
                raise StoreError("Package contents differ from the release commit")
    return archive, checksums


def report(sha, number, state, *, tracking=False):
    """Record the transition once on the release commit, including delayed reviews."""
    api = ("gh", "api", f"repos/{REPO}/commits/{sha}/status")
    prior = command(*api, "--jq", f'.statuses[] | select(.context == "{CONTEXT}") | .state')
    outcome = {"PUBLISHED": "success", "PENDING_REVIEW": "pending", "UNCONFIRMED": "pending",
               "STAGED": "success", "REJECTED": "failure", "CANCELLED": "failure"}.get(state)
    if not outcome:
        raise StoreError("Inspect the review status in the Chrome Web Store dashboard")
    if prior == outcome or (tracking and prior != "pending"):
        return
    command("gh", "api", f"repos/{REPO}/statuses/{sha}", "--method", "POST", "--silent",
            "-f", f"context={CONTEXT}", "-f", f"state={outcome}",
            "-f", f"description=Xpert {number} • {state}",
            "-f", f"target_url=https://github.com/{REPO}/actions/runs/{os.environ['GITHUB_RUN_ID']}")
    if outcome == "failure":
        raise StoreError(f"Xpert {number} review ended with {state}. Check the store dashboard.")


def log(message):
    print(message, flush=True)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as summary:
            print(message, file=summary)


def reconcile(status):
    for key in ("published", "submitted"):
        state, number = revision(status, key)
        if number:
            report(commit("v" + number), number, state, tracking=True)
            log(f"Xpert {number} • {state}")


def run(store, mode, tag, expected_sha=""):
    if mode == "monitor":
        reconcile(store.status())
        return
    sha = commit(tag)
    if expected_sha and sha != expected_sha:
        raise StoreError("Release tag changed after testing")
    latest = json.loads(command("gh", "release", "view", "--repo", REPO,
                                "--json", "tagName,isDraft,isPrerelease"))
    if latest != {"tagName": tag, "isDraft": False, "isPrerelease": False}:
        raise StoreError("Select the latest published stable GitHub release")
    target = tag[1:]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive, checksums = release_files(root, tag, sha)
        log(f"Verified {tag} at {sha}, SHA-256 " + hashlib.sha256(archive.read_bytes()).hexdigest())
        status = store.status()
        if mode == "submit":
            reconcile(status)
        current, action = plan(status, target)
        if action == "READY":
            prior = "v" + current
            baseline = release_files(root, prior, commit(prior))
            verify_package(tag, archive, checksums, *baseline, prior)
        log(f"Public version {current}. Xpert {target} • {action}")
        if mode == "check":
            return
        if mode == "submit" and action == "READY":
            try:
                action = submit(store, archive, target, current)
            except PublishUnconfirmed:
                report(sha, target, "UNCONFIRMED")
                raise
        log(f"Store result for {tag} • {action}")
        report(sha, target, action)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("check", "submit", "monitor"), required=True)
    parser.add_argument("--tag", default="")
    parser.add_argument("--sha", default="")
    args = parser.parse_args()
    try:
        store = Store(os.environ.get("CWS_PUBLISHER_ID", ""), os.environ.get("CWS_TOKEN", ""))
        run(store, args.mode, args.tag, args.sha)
    except (OSError, StoreError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Chrome Web Store workflow stopped. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
