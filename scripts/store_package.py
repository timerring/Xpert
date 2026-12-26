"""Check a released Xpert ZIP and its access requirements before store submission."""

from __future__ import annotations

import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import stat
from zipfile import BadZipFile, ZipFile
import zlib


_HOSTS = {"https://x.com/*", "https://twitter.com/*"}
_PERMISSIONS = {
    "permissions": {"alarms", "storage"},
    "host_permissions": _HOSTS,
    "optional_permissions": set(),
    "optional_host_permissions": set(),
}
_SCRIPT_MATCHES = {
    "ISOLATED": _HOSTS,
    "MAIN": {"https://x.com/settings/*", "https://twitter.com/settings/*"},
}


def package_files(tracked):
    docs = {"manifest.json", "README.md", "LICENSE", "PRIVACY.md",
            "docs/online-posts-investigation.md"}
    return sorted(p for p in tracked if p in docs or p.startswith(("src/", "assets/icons/")))


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Manifest contains duplicate fields")
    return result


def _read_manifest(data):
    with ZipFile(BytesIO(data)) as package:
        seen = set()
        for entry in package.infolist():
            name = entry.orig_filename
            if (name.casefold() in seen or name != entry.filename or ":" in name or "\\" in name
                    or any(part in ("", ".", "..") for part in name.split("/"))
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)):
                raise ValueError("Expected unique, relative regular files in the release ZIP")
            seen.add(name.casefold())
        if package.testzip() or "manifest.json" not in package.namelist():
            raise ValueError("Expected an intact release ZIP with a root manifest.json")
        return json.loads(package.read("manifest.json"), object_pairs_hook=_unique_keys)


def _strings(value):
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return set(value)
    raise ValueError("Expected a list of strings for permissions and matches")


def _access(manifest):
    access = {key: _strings(manifest.get(key, [])) for key in _PERMISSIONS}
    scripts = manifest.get("content_scripts", [])
    if not isinstance(scripts, list):
        raise ValueError("Expected a list of content scripts")
    for script in scripts:
        if not isinstance(script, dict):
            raise ValueError("Expected a content script definition")
        world = script.get("world", "ISOLATED")
        if not isinstance(world, str) or world not in _SCRIPT_MATCHES:
            raise ValueError("Expected a valid content script world")
        if any(script.get(key) for key in ("all_frames", "match_about_blank", "match_origin_as_fallback")):
            raise ValueError("Additional frame access requires manual review")
        access.setdefault(world, set()).update(_strings(script.get("matches")))
    allowed = _PERMISSIONS | _SCRIPT_MATCHES
    if any(values - allowed[key] for key, values in access.items()):
        raise ValueError("Additional permissions or content script access require manual review")
    return access


def _verified_access(tag, archive, checksums):
    if not isinstance(tag, str) or not re.fullmatch(r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", tag):
        raise ValueError("Expected a release tag in vMAJOR.MINOR.PATCH format")
    if not isinstance(archive, Path) or not isinstance(checksums, Path):
        raise ValueError("Expected paths to the release ZIP and SHA256SUMS")
    if archive.name != f"xpert-{tag}-chrome-web-store.zip":
        raise ValueError("Release ZIP filename must match the tag")
    try:
        data = archive.read_bytes()
        if checksums.read_text(encoding="ascii").split() != [hashlib.sha256(data).hexdigest(), archive.name]:
            raise ValueError("SHA256SUMS must identify the exact release ZIP and digest")
        manifest = _read_manifest(data)
    except (OSError, BadZipFile, RuntimeError, EOFError, zlib.error) as exc:
        raise ValueError("Expected a readable release ZIP and SHA256SUMS") from exc
    if (not isinstance(manifest, dict) or manifest.get("name") != "Xpert"
            or manifest.get("manifest_version") != 3 or manifest.get("version") != tag[1:]):
        raise ValueError("Expected an Xpert Manifest V3 package matching the tag")
    return _access(manifest)


def verify_package(tag: str, archive: Path, checksums: Path, previous_archive: Path | None = None,
                   previous_checksums: Path | None = None, previous_tag: str | None = None) -> None:
    """Validate release assets and, if supplied, compare access with the published release."""
    current = _verified_access(tag, archive, checksums)
    baseline = (previous_tag, previous_archive, previous_checksums)
    if all(value is None for value in baseline):
        return
    if None in baseline:
        raise ValueError("Provide the published tag, ZIP and checksums together")
    previous = _verified_access(*baseline)
    if any(values - previous.get(key, set()) for key, values in current.items()):
        raise ValueError("An increase in access over the published release requires manual review")
