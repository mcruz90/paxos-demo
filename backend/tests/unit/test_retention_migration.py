"""Verify the retention migration is packaged after the immutable T-36 migration."""

from pathlib import Path

from storage.migration_files import load_migrations


def test_retention_migration_is_packaged():
    migrations = load_migrations(Path(__file__).parents[2] / "storage/sql")
    assert [m.version for m in migrations][:9][-2:] == ["0008", "0009"]
