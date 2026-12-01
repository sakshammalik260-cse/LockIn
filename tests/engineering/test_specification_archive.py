"""Malicious archive names must never reach specification extraction."""

import stat
import zipfile

import pytest

from scripts.specification_audit import archive_entries


@pytest.mark.parametrize(
    "name",
    [
        "../escape.md",
        "/absolute.md",
        "C:/drive.md",
        "dir\\escape.md",
        "NUL.txt",
        "dir/trailing.",
        "dir/file:stream",
    ],
)
def test_rejects_unsafe_archive_member(tmp_path, name):
    path = tmp_path / "unsafe.zip"
    info = zipfile.ZipInfo("unsafe")
    # ZipInfo normally normalizes Windows separators on construction. Preserve
    # the malicious on-disk name to test archives created on another platform.
    info.filename = name
    info.orig_filename = name
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("safe.md", "safe reference")
        archive.writestr(info, "unsafe reference")
    # No initial safe entry is yielded before rejecting a later unsafe entry.
    with pytest.raises(ValueError, match="Unsafe archive member"):
        next(archive_entries(path))


def test_rejects_case_insensitive_collision(tmp_path):
    path = tmp_path / "collision.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Design.md", "first")
        archive.writestr("design.md", "second")
    with pytest.raises(ValueError, match="Unsafe archive member"):
        list(archive_entries(path))


def test_rejects_symlink(tmp_path):
    path = tmp_path / "symlink.zip"
    info = zipfile.ZipInfo("link")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(info, "../outside")
    with pytest.raises(ValueError, match="Unsafe archive member"):
        list(archive_entries(path))


def test_rejects_file_directory_collision(tmp_path):
    path = tmp_path / "prefix.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("design", "file")
        archive.writestr("design/token.json", "{}")
    with pytest.raises(ValueError, match="file/directory collision"):
        list(archive_entries(path))
