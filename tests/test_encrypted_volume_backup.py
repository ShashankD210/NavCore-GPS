import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import encrypted_volume_backup as backup


class EncryptedBackupTests(unittest.TestCase):
    def test_digest_matches_sha256(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "payload"
            path.write_bytes(b"navcore-backup")
            self.assertEqual(backup.digest(path), hashlib.sha256(b"navcore-backup").hexdigest())

    def test_prune_removes_only_expired_encrypted_backup_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / "navcore-encrypted-old"
            keep = root / "navcore-encrypted-new"
            unrelated = root / "other-backup"
            for path in (old, keep, unrelated):
                path.mkdir()
            os.utime(old, (1, 1))
            removed = backup.prune(root, 30)
            self.assertEqual(removed, [old.name])
            self.assertTrue(keep.exists())
            self.assertTrue(unrelated.exists())

    def test_restore_rejects_ciphertext_tampering_before_decrypt_or_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            identity = root / "identity.txt"
            identity.write_text("not-a-real-key")
            # Match the manifest-derived filename so the test reaches digest validation.
            archive = root / "project_data.tar.gz.age"
            archive.write_bytes(b"ciphertext")
            source_manifest = {
                "format": 1,
                "volumes": [{
                    "volume": "project_data",
                    "archive": "project_data.tar.gz",
                    "sha256": "0" * 64,
                }],
            }
            manifest = {
                "format": 1,
                "encryption": "age",
                "source_manifest": source_manifest,
                "files": [{
                    "volume": "project_data",
                    "archive": "project_data.tar.gz.age",
                    "ciphertext_sha256": "f" * 64,
                    "plaintext_sha256": "0" * 64,
                }],
            }
            (root / "manifest.json").write_text(json.dumps(manifest))
            with (
                patch.object(backup.shutil, "which", return_value="/usr/bin/age"),
                patch.object(backup, "run") as run,
            ):
                with self.assertRaisesRegex(ValueError, "Encrypted archive checksum mismatch"):
                    backup.restore_backup(root, identity)
                run.assert_not_called()

    def test_restore_rejects_symlink_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real_identity = root / "real-identity"
            real_identity.write_text("identity")
            link = root / "identity-link"
            link.symlink_to(real_identity)
            source = root / "backup"
            source.mkdir()
            with patch.object(backup.shutil, "which", return_value="/usr/bin/age"):
                with self.assertRaisesRegex(ValueError, "not a symlink"):
                    backup.restore_backup(source, link)

    def test_restore_rejects_traversal_archive_name_before_decrypt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            identity = root / "identity"
            identity.write_text("identity")
            source = root / "backup"
            source.mkdir()
            manifest = {
                "format": 1,
                "encryption": "age",
                "source_manifest": {
                    "format": 1,
                    "volumes": [{
                        "volume": "project_data",
                        "archive": "../escape.tar.gz",
                        "sha256": "0" * 64,
                    }],
                },
                "files": [{
                    "volume": "project_data",
                    "archive": "../escape.tar.gz.age",
                    "ciphertext_sha256": "f" * 64,
                    "plaintext_sha256": "0" * 64,
                }],
            }
            (source / "manifest.json").write_text(json.dumps(manifest))
            with (
                patch.object(backup.shutil, "which", return_value="/usr/bin/age"),
                patch.object(backup, "run") as run,
            ):
                with self.assertRaisesRegex(ValueError, "invalid archive filename"):
                    backup.restore_backup(source, identity)
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
