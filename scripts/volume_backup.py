#!/usr/bin/env python3
"""Back up and restore NavCore Compose named volumes using Docker."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
from datetime import datetime, timezone

BACKUP_IMAGE = os.environ.get("NAVCORE_BACKUP_IMAGE", "alpine:3.21")


def run(args, *, capture=False):
    result = subprocess.run(
        args, check=True, text=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout.strip() if capture else ""


def compose_volumes():
    config = json.loads(run(["docker", "compose", "config", "--format", "json"], capture=True))
    project = config.get("name")
    if not project:
        raise RuntimeError("Could not determine the Compose project name.")
    return {
        key: value.get("name") or f"{project}_{key}"
        for key, value in config.get("volumes", {}).items()
    }


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_archive(path):
    with tarfile.open(path, "r:gz") as archive:
        for member in archive.getmembers():
            name = PurePosixPath(member.name)
            if name.is_absolute() or ".." in name.parts:
                raise ValueError(f"Unsafe path in backup archive: {member.name}")
            if member.isdev() or member.isfifo():
                raise ValueError(f"Unsupported special file in backup archive: {member.name}")
            # Refuse all links in restore archives. Even a relative link can
            # escape the extraction root when combined with a crafted path tree.
            if member.type in (tarfile.SYMTYPE, tarfile.LNKTYPE) or member.issym() or member.islnk():
                raise ValueError(f"Unsafe link in backup archive: {member.name}")


def backup(destination):
    destination = Path(destination).expanduser().resolve()
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(destination, 0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = destination / f"navcore-{stamp}"
    target.mkdir(mode=0o700)
    volumes = compose_volumes()
    existing = []
    for volume in volumes.values():
        try:
            run(["docker", "volume", "inspect", volume], capture=True)
            existing.append(volume)
        except subprocess.CalledProcessError:
            continue
    if not existing:
        raise RuntimeError("No configured NavCore Compose volumes exist yet.")

    # Flush Redis' AOF/RDB state before pausing containers for a consistent volume copy.
    redis_id = run(["docker", "compose", "--profile", "redis", "ps", "-q", "redis"], capture=True)
    if redis_id:
        run(["docker", "compose", "--profile", "redis", "exec", "-T", "redis", "sh", "-c", 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli SAVE'])

    containers = set()
    for volume in existing:
        ids = run(["docker", "ps", "-q", "--filter", f"volume={volume}"], capture=True)
        containers.update(ids.split())
    paused = []
    try:
        for container in sorted(containers):
            run(["docker", "pause", container])
            paused.append(container)
        entries = []
        for volume in existing:
            archive = f"{volume}.tar.gz"
            run([
                "docker", "run", "--rm",
                "--mount", f"type=volume,src={volume},dst=/source,readonly",
                "--mount", f"type=bind,src={target},dst=/backup",
                BACKUP_IMAGE, "tar", "-czf", f"/backup/{archive}", "-C", "/source", ".",
            ])
            path = target / archive
            os.chmod(path, 0o600)
            entries.append({"volume": volume, "archive": archive, "sha256": sha256(path)})
        manifest = {
            "format": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "volumes": entries,
        }
        manifest_path = target / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.chmod(manifest_path, 0o600)
    finally:
        for container in reversed(paused):
            run(["docker", "unpause", container])
    print(f"Backup created: {target}")
    return target


def restore(source, confirmation):
    if confirmation != "YES":
        raise ValueError("Restore is destructive. Re-run with --confirm-restore YES.")
    source = Path(source).expanduser().resolve()
    manifest_path = source / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("Backup manifest must be a regular file.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("format") != 1:
        raise ValueError("Unsupported NavCore backup manifest.")
    entries = manifest.get("volumes")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Backup manifest contains no volumes.")
    seen_volumes = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Backup manifest contains an invalid volume entry.")
        volume = entry.get("volume", "")
        archive_name = entry.get("archive", "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", volume):
            raise ValueError("Backup manifest contains an invalid Docker volume name.")
        if volume in seen_volumes:
            raise ValueError("Backup manifest contains a duplicate Compose volume.")
        seen_volumes.add(volume)
        if not archive_name or Path(archive_name).name != archive_name or not archive_name.endswith(".tar.gz"):
            raise ValueError("Backup manifest contains an invalid archive filename.")
        if archive_name != f"{volume}.tar.gz":
            raise ValueError("Backup archive name does not match its Docker volume.")
        digest = entry.get("sha256", "")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Backup manifest contains an invalid SHA-256 digest.")
        archive = source / archive_name
        if archive.is_symlink() or not archive.is_file() or sha256(archive) != digest:
            raise ValueError(f"Backup archive missing or checksum mismatch: {entry['archive']}")
        validate_archive(archive)

    configured_volumes = set(compose_volumes().values())
    if not seen_volumes.issubset(configured_volumes):
        raise ValueError("Backup manifest contains a volume not configured by this Compose project.")

    # Stop all Compose services first; named volumes remain intact.
    run(["docker", "compose", "--profile", "redis", "down"])
    for entry in manifest["volumes"]:
        volume = entry["volume"]
        attached = run(["docker", "ps", "-q", "--filter", f"volume={volume}"], capture=True)
        if attached:
            raise RuntimeError(f"Containers still use volume {volume}; stop them before restoring.")
        try:
            run(["docker", "volume", "inspect", volume], capture=True)
        except subprocess.CalledProcessError:
            run(["docker", "volume", "create", volume], capture=True)
        run([
            "docker", "run", "--rm",
            "--mount", f"type=volume,src={volume},dst=/target",
            "--mount", f"type=bind,src={source},dst=/backup,readonly",
            BACKUP_IMAGE, "sh", "-c",
            "for item in /target/* /target/.[!.]* /target/..?*; do "
            "[ -e \"$item\" ] || [ -L \"$item\" ] || continue; "
            "rm -rf \"$item\"; done; "
            "tar -xzf \"/backup/$1\" -C /target",
            "restore", entry["archive"],
        ])
        print(f"Restored volume: {volume}")
    print("Restore completed. Review .env and start the stack with docker compose up -d.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("backup", help="Create a consistent archive of existing Compose volumes.")
    make.add_argument("--destination", default="./backups")
    put = sub.add_parser("restore", help="Destructively restore a backup into Compose volumes.")
    put.add_argument("backup_directory")
    put.add_argument("--confirm-restore", default="")
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            backup(args.destination)
        else:
            restore(args.backup_directory, args.confirm_restore)
    except (OSError, ValueError, RuntimeError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
