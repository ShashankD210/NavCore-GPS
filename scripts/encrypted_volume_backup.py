#!/usr/bin/env python3
"""Create and restore age-encrypted NavCore Compose volume backups."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
PLAIN_HELPER = ROOT / "scripts" / "volume_backup.py"


def run(args):
    subprocess.run(args, check=True)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def prune(destination, retention_days, now=None):
    if retention_days < 1:
        raise ValueError("Retention must be at least one day.")
    cutoff = (now or datetime.now(timezone.utc)).timestamp() - retention_days * 86400
    removed = []
    for candidate in destination.glob("navcore-encrypted-*"):
        if candidate.is_symlink() or not candidate.is_dir():
            continue
        if candidate.stat().st_mtime < cutoff:
            shutil.rmtree(candidate)
            removed.append(candidate.name)
    return removed


def create_backup(destination, recipient, retention_days):
    if not shutil.which("age"):
        raise RuntimeError("The age executable is required on the backup host.")
    if not recipient or not recipient.startswith("age1"):
        raise ValueError("Set AGE_RECIPIENT to a valid age public recipient.")
    destination = Path(destination).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(destination, 0o700)
    with tempfile.TemporaryDirectory(prefix="navcore-plain-") as temp:
        run([sys.executable, str(PLAIN_HELPER), "backup", "--destination", temp])
        candidates = sorted(Path(temp).glob("navcore-*"))
        if len(candidates) != 1:
            raise RuntimeError("The volume backup helper did not create exactly one backup.")
        plain_dir = candidates[0]
        source_manifest = json.loads((plain_dir / "manifest.json").read_text(encoding="utf-8"))
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        target = destination / f"navcore-encrypted-{stamp}"
        target.mkdir(mode=0o700)
        files = []
        try:
            for entry in source_manifest["volumes"]:
                source = plain_dir / entry["archive"]
                encrypted_name = entry["archive"] + ".age"
                temporary = target / (encrypted_name + ".tmp")
                final = target / encrypted_name
                run(["age", "-r", recipient, "-o", str(temporary), str(source)])
                os.chmod(temporary, 0o600)
                os.replace(temporary, final)
                files.append({
                    "volume": entry["volume"],
                    "archive": encrypted_name,
                    "ciphertext_sha256": digest(final),
                    "plaintext_sha256": entry["sha256"],
                })
            manifest = {
                "format": 1,
                "encryption": "age",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "source_manifest": source_manifest,
                "files": files,
            }
            write_json(target / "manifest.json", manifest)
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise
    removed = prune(destination, retention_days)
    print(f"Encrypted backup created: {target}")
    if removed:
        print("Expired backups removed: " + ", ".join(removed))
    return target


def restore_backup(source, identity_file):
    if not shutil.which("age"):
        raise RuntimeError("The age executable is required on the restore host.")
    source = Path(source).expanduser().resolve()
    identity = Path(identity_file).expanduser().resolve()
    if identity.is_symlink() or not identity.is_file():
        raise ValueError("AGE_IDENTITY_FILE must point to a regular private identity file.")
    if source.is_symlink() or not source.is_dir():
        raise ValueError("Backup directory must be a regular directory.")
    manifest_path = source / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("Encrypted backup manifest is missing or unsafe.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("format") != 1 or manifest.get("encryption") != "age":
        raise ValueError("Unsupported encrypted backup manifest.")
    original = manifest.get("source_manifest")
    files = manifest.get("files")
    if not isinstance(original, dict) or original.get("format") != 1 or not isinstance(files, list):
        raise ValueError("Encrypted backup manifest is incomplete.")
    original_entries = original.get("volumes")
    if not isinstance(original_entries, list) or not original_entries or len(files) != len(original_entries):
        raise ValueError("Encrypted backup volume list is inconsistent.")
    by_volume = {item.get("volume"): item for item in files if isinstance(item, dict)}
    if len(by_volume) != len(files):
        raise ValueError("Duplicate or invalid encrypted volume entries.")
    with tempfile.TemporaryDirectory(prefix="navcore-restore-") as temp:
        staging = Path(temp)
        write_json(staging / "manifest.json", original)
        for entry in original_entries:
            volume = entry.get("volume")
            encrypted_entry = by_volume.get(volume)
            if not encrypted_entry:
                raise ValueError(f"Missing encrypted archive for volume {volume}.")
            name = encrypted_entry.get("archive", "")
            expected_name = entry.get("archive", "") + ".age"
            if name != expected_name or Path(name).name != name:
                raise ValueError("Encrypted archive filename is invalid.")
            ciphertext = source / name
            if ciphertext.is_symlink() or not ciphertext.is_file():
                raise ValueError(f"Encrypted archive is missing or unsafe: {name}")
            if digest(ciphertext) != encrypted_entry.get("ciphertext_sha256"):
                raise ValueError(f"Encrypted archive checksum mismatch: {name}")
            output = staging / entry["archive"]
            run(["age", "--decrypt", "-i", str(identity), "-o", str(output), str(ciphertext)])
            if digest(output) != entry.get("sha256") or digest(output) != encrypted_entry.get("plaintext_sha256"):
                raise ValueError(f"Decrypted archive checksum mismatch: {name}")
            os.chmod(output, 0o600)
        # Existing restore helper performs archive traversal/link checks and
        # validates that every volume belongs to the current Compose project.
        run([sys.executable, str(PLAIN_HELPER), "restore", str(staging), "--confirm-restore", "YES"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="Create age-encrypted volume archives.")
    backup.add_argument("--destination", default="/var/backups/navcore")
    backup.add_argument("--retention-days", type=int, default=30)
    restore = commands.add_parser("restore", help="Decrypt, verify, and restore an encrypted backup.")
    restore.add_argument("backup_directory")
    restore.add_argument("--identity-file", default=os.environ.get("AGE_IDENTITY_FILE", ""))
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            create_backup(args.destination, os.environ.get("AGE_RECIPIENT", ""), args.retention_days)
        else:
            if not args.identity_file:
                raise ValueError("Set AGE_IDENTITY_FILE or pass --identity-file.")
            restore_backup(args.backup_directory, args.identity_file)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
