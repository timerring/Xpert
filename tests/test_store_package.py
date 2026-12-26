import hashlib
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile, ZipInfo

from scripts.store_package import verify_package


MANIFEST = json.loads((Path(__file__).resolve().parents[1] / "manifest.json").read_bytes())


class StorePackageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def release(self, tag="v0.4.2", *, extra=None, raw=None, **overrides):
        folder = self.root / tag
        folder.mkdir(exist_ok=True)
        archive = folder / f"xpert-{tag}-chrome-web-store.zip"
        manifest = dict(MANIFEST, version=tag[1:]) | overrides
        with ZipFile(archive, "w") as package:
            package.writestr("manifest.json", raw or json.dumps(manifest))
            if extra is not None:
                package.writestr(extra, "data")
        checksums = folder / "SHA256SUMS"
        checksums.write_text(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")
        return tag, archive, checksums

    def test_release_matches_tag_and_optional_baseline(self):
        current = self.release()
        verify_package(*current)
        tag, archive, sums = self.release("v0.4.1")
        verify_package(*current, archive, sums, tag)
        verify_package(*self.release(permissions=["storage"]), archive, sums, tag)

    def test_release_requires_exact_tag_and_archive_name(self):
        for tag in ("0.4.2", "v0.4", "v00.4.2", "v0.4.2-rc1", "v0.4.2.1"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                verify_package(*self.release(tag))
        tag, archive, sums = self.release()
        renamed = archive.rename(archive.with_name("other.zip"))
        sums.write_text(sums.read_text().replace(archive.name, renamed.name))
        with self.assertRaises(ValueError):
            verify_package(tag, renamed, sums)

    def test_checksum_covers_one_exact_asset(self):
        tag, archive, sums = self.release()
        correct = sums.read_text()
        for invalid in (correct * 2, correct.replace(archive.name, "other.zip"), ""):
            sums.write_text(invalid)
            with self.assertRaises(ValueError):
                verify_package(tag, archive, sums)
        sums.write_text(correct)
        archive.write_bytes(archive.read_bytes() + b"changed")
        with self.assertRaises(ValueError):
            verify_package(tag, archive, sums)

    def test_zip_members_are_regular_unique_relative_files(self):
        symlink = ZipInfo("link")
        symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        for extra in ("../file", "src/../file", "/abs", "C:/file", "src\\file", "Manifest.json", symlink):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                verify_package(*self.release(extra=extra))

    def test_damaged_zip_fails_even_with_matching_digest(self):
        tag, archive, sums = self.release()
        damaged = archive.read_bytes().replace(b"Xpert", b"Other", 1)
        for data in (damaged, b"invalid"):
            archive.write_bytes(data)
            sums.write_text(f"{hashlib.sha256(data).hexdigest()}  {archive.name}\n")
            with self.assertRaises(ValueError):
                verify_package(tag, archive, sums)

    def test_manifest_identity_and_format(self):
        for override in ({"name": "Other"}, {"version": "0.4.1"}, {"manifest_version": 2},
                         {"raw": "{"}, {"raw": '{"name":"Other",' + json.dumps(dict(MANIFEST, version="0.4.2"))[1:]},
                         {"permissions": "storage"}, {"content_scripts": [{}]}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                verify_package(*self.release(**override))

    def test_new_permissions_and_broader_injection_require_review(self):
        for override in ({"permissions": ["tabs"]}, {"host_permissions": ["<all_urls>"]},
                         {"optional_permissions": ["cookies"]}, {"optional_host_permissions": ["https://x.com/*"]},
                         {"content_scripts": [{"matches": ["https://example.org/*"]}]},
                         {"content_scripts": [{"world": "MAIN", "matches": ["https://x.com/*"]}]},
                         {"content_scripts": [{"all_frames": True, "matches": ["https://x.com/*"]}]}):
            with self.subTest(override=override), self.assertRaisesRegex(ValueError, "manual review"):
                verify_package(*self.release(**override))

    def test_access_must_fit_the_published_release_even_within_the_allowlist(self):
        for prior in ({"permissions": ["storage"]}, {"host_permissions": ["https://x.com/*"]},
                      {"content_scripts": [{"matches": ["https://x.com/*"]}]}):
            tag, archive, sums = self.release("v0.4.1", **prior)
            with self.subTest(prior=prior), self.assertRaisesRegex(ValueError, "published release"):
                verify_package(*self.release(), archive, sums, tag)

    def test_partial_and_tampered_baselines_are_rejected(self):
        tag, archive, sums = self.release("v0.4.1")
        with self.assertRaises(ValueError):
            verify_package(*self.release(), previous_tag=tag)
        archive.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            verify_package(*self.release(), archive, sums, tag)
