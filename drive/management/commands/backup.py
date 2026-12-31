"""One backup is a copy of the database and a list of the files it speaks of. The files themselves
are kept once in `files/` and shared by all the backups, because a file never changes.

backups/files/<id>
backups/2026-12-31T031500Z/heaven.sqlite3
backups/2026-12-31T031500Z/files.json
"""

import hashlib
import json
import os
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from drive import storage


class Command(BaseCommand):
    help = "Saves the database and all files together. Heaven keeps running meanwhile."

    def add_arguments(self, parser):
        parser.add_argument("to", type=Path, help="a folder, best on another disk")
        parser.add_argument("--keep", type=int, default=30, help="how many backups to keep")

    def handle(self, *args, to, keep, **options):
        to = to.absolute()
        if to.resolve().is_relative_to(settings.DATA_DIR.resolve()):
            raise CommandError("Keep backups outside the data folder.")
        if keep < 1:
            raise CommandError("Keep at least one.")
        os.umask(0o077)
        (to / "files").mkdir(parents=True, exist_ok=True)
        name = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
        if (to / name).exists():
            raise CommandError(f"{to / name} exists already.")
        making = to / f".making-{name}"
        # Trash is not emptied meanwhile, so every file the database speaks of is still there.
        with storage.nothing_is_deleted(wait=True):
            making.mkdir()
            try:
                rows = copy_database(settings.DATA_DIR / "heaven.sqlite3", making)
                files, bad = [], []
                for id, size, sha256 in rows:
                    try:
                        files.append([id, size, keep_file(UUID(id), size, sha256, to / "files")])
                    except (OSError, ValueError) as error:
                        bad.append(f"{id}: {error}")
                (making / "files.json").write_text(json.dumps({"files": files, "missing": bad}))
                making.rename(to / name)
                storage.sync_folder(to)
            finally:
                shutil.rmtree(making, ignore_errors=True)
        if bad:
            # Nothing older is deleted: it may hold the only good copy.
            raise CommandError(
                f"Saved {to / name}, but {len(bad)} files could not be copied:\n" + "\n".join(bad)
            )
        forget_old(to, keep)
        self.stdout.write(f"Saved {to / name}: the database and {len(files)} files.")


def copy_database(source, making):
    target = making / "heaven.sqlite3"
    with closing(sqlite3.connect(source)) as live, closing(sqlite3.connect(target)) as copy:
        live.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise CommandError("The database is damaged. Keep your older backups.")
        return copy.execute("SELECT id, size, sha256 FROM drive_item ORDER BY id").fetchall()


def keep_file(id, size, sha256, folder):
    """Copies it unless it is there. Returns the SHA-256 of the copy."""
    target = folder / id.hex
    if target.exists() and target.stat().st_size == size and sha256:
        return sha256
    part = folder / f"{id.hex}.part"
    try:
        found = copy_file(storage.file_path(id), part, size, sha256)
        part.rename(target)
    finally:
        part.unlink(missing_ok=True)
    return found


def copy_file(source, target, size, sha256):
    digest = hashlib.sha256()
    with source.open("rb") as old, target.open("wb") as new:
        while data := old.read(1024 * 1024):
            digest.update(data)
            new.write(data)
        new.flush()
        os.fsync(new.fileno())
    if target.stat().st_size != size or (sha256 and digest.hexdigest() != sha256):
        raise ValueError("it is not what was uploaded")
    return digest.hexdigest()


def forget_old(to, keep):
    backups = sorted(p.parent for p in to.glob("*Z/files.json"))
    for old in backups[:-keep]:
        shutil.rmtree(old)
    needed = set()
    for one in backups[-keep:]:
        needed |= {
            UUID(row[0]).hex for row in json.loads((one / "files.json").read_text())["files"]
        }
    for path in (to / "files").iterdir():
        if path.name not in needed:
            path.unlink()
