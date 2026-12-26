import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.volume_backup import validate_archive, restore


class VolumeBackupTests(unittest.TestCase):
    def make_archive(self, member_name, *, symlink=False, linkname=""):
        temp = tempfile.TemporaryDirectory()
        path = Path(temp.name) / "sample.tar.gz"
        with tarfile.open(path, "w:gz") as archive:
            info = tarfile.TarInfo(member_name)
            if symlink:
                info.type = tarfile.SYMTYPE
                info.linkname = linkname
                archive.addfile(info)
            else:
                info.size = 1
                import io
                archive.addfile(info, io.BytesIO(b"x"))
        return temp, path

    def test_accepts_normal_relative_archive_paths(self):
        temp, path = self.make_archive("./data/appendonly.aof")
        with temp:
            validate_archive(path)

    def test_rejects_parent_traversal(self):
        temp, path = self.make_archive("../outside")
        with temp:
            with self.assertRaisesRegex(ValueError, "Unsafe path"):
                validate_archive(path)

    def test_rejects_absolute_paths(self):
        temp, path = self.make_archive("/etc/passwd")
        with temp:
            with self.assertRaisesRegex(ValueError, "Unsafe path"):
                validate_archive(path)

    def test_rejects_symlinks_with_unsafe_targets(self):
        temp, path = self.make_archive("data/link", symlink=True, linkname="../../outside")
        with temp:
            with self.assertRaisesRegex(ValueError, "Unsafe link"):
                validate_archive(path)


    def test_restore_rejects_manifest_archive_path_traversal_before_docker(self):
        import json
        with tempfile.TemporaryDirectory() as temp:
            manifest = {
                "format": 1,
                "volumes": [{"volume": "safe_volume", "archive": "../outside.tar.gz", "sha256": "0" * 64}],
            }
            (Path(temp) / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid archive filename"):
                restore(temp, "YES")

    def test_restore_rejects_invalid_volume_name_before_docker(self):
        import json
        with tempfile.TemporaryDirectory() as temp:
            manifest = {
                "format": 1,
                "volumes": [{"volume": "../outside", "archive": "safe.tar.gz", "sha256": "0" * 64}],
            }
            (Path(temp) / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid Docker volume"):
                restore(temp, "YES")

    def test_restore_requires_explicit_confirmation_before_docker(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "Restore is destructive"):
                restore(temp, "")


if __name__ == "__main__":
    unittest.main()
