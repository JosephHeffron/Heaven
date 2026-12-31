import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from drive import storage
from drive.management.commands.backup import copy_file


class Command(BaseCommand):
    help = "Makes a new data folder from a backup. Never touches one that is in use."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument(
            "backup", type=Path, help="such as /mnt/backup/heaven/2026-12-31T031500Z"
        )
        parser.add_argument("--to", type=Path, required=True, help="a folder that is new or empty")

    def handle(self, *args, backup, to, **options):
        if not (backup / "files.json").is_file() or not (backup / "heaven.sqlite3").is_file():
            raise CommandError(f"{backup} is not a backup.")
        if to.exists() and (not to.is_dir() or any(to.iterdir())):
            raise CommandError(f"{to} is not empty. Nothing was changed.")
        saved = json.loads((backup / "files.json").read_text())
        os.umask(0o077)
        to.mkdir(parents=True, exist_ok=True)
        for name in storage.FOLDERS:
            (to / name).mkdir()
        for id, size, sha256 in saved["files"]:
            name = UUID(id).hex
            try:
                copy_file(backup.parent / "files" / name, to / "files" / name, size, sha256)
            except (OSError, ValueError) as error:
                raise CommandError(f"File {name} in the backup is not good: {error}") from None
        database = to / "heaven.sqlite3"
        database.write_bytes((backup / "heaven.sqlite3").read_bytes())
        with closing(sqlite3.connect(database)) as copy:
            if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise CommandError("The database in this backup is damaged. Use another one.")
            # What was still on its way when the backup was made is not in it.
            copy.execute("DELETE FROM drive_upload")
            copy.commit()
        # Last, because Heaven does not start without it.
        storage.prepare(to)
        self.stdout.write(f"Restored {len(saved['files'])} files and the database to {to}.")
        if saved["missing"]:
            self.stderr.write(f"{len(saved['missing'])} files were missing already back then.")
