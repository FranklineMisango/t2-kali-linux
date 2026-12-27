"""Broadcom Apple Wi-Fi and Bluetooth firmware synchronization."""

from __future__ import annotations

import shutil
import tarfile
from pathlib import Path

from .system import SystemError


def sync_broadcom_firmware(
    source: Path,
    target_root: Path,
    *,
    dry_run: bool = False,
) -> tuple[int, int]:
    """Copy Apple Broadcom firmware into `<target_root>/lib/firmware/brcm`.

    Accepts either a directory (for example `/lib/firmware/brcm` on a running T2 Linux
    host) or a `.tar`/`.tar.gz` archive. Existing files in the target directory are
    preserved (skip-old-files semantics).

    Returns a tuple of `(copied_count, total_apple_firmware_files)`.
    """
    dest_dir = target_root / "lib" / "firmware" / "brcm"
    if not source.exists():
        raise SystemError(f"Firmware source not found: {source}")

    if dry_run:
        print(f"[dry-run] Sync Broadcom firmware from {source} -> {dest_dir}")
        return (0, 0)

    dest_dir.mkdir(parents=True, exist_ok=True)
    copied = 0

    if source.is_dir():
        copied = _copy_directory_skip_existing(source, dest_dir)
    elif tarfile.is_tarfile(source):
        copied = _extract_tar_skip_existing(source, dest_dir)
    else:
        raise SystemError(
            f"Unsupported firmware source (expected directory or tar archive): {source}"
        )

    apple_total = count_apple_firmware(target_root)
    return (copied, apple_total)


def count_apple_firmware(target_root: Path) -> int:
    """Count Apple-specific Broadcom firmware files present in `<target_root>/lib/firmware/brcm`."""
    brcm_dir = target_root / "lib" / "firmware" / "brcm"
    if not brcm_dir.is_dir():
        return 0
    return sum(
        1
        for entry in brcm_dir.iterdir()
        if entry.is_file() or entry.is_symlink()
        if "apple" in entry.name.lower()
    )


def _copy_directory_skip_existing(src_dir: Path, dest_dir: Path) -> int:
    copied = 0
    for src_path in src_dir.rglob("*"):
        rel = src_path.relative_to(src_dir)
        dst_path = dest_dir / rel
        if src_path.is_dir() and not src_path.is_symlink():
            dst_path.mkdir(parents=True, exist_ok=True)
            continue
        if dst_path.exists() or dst_path.is_symlink():
            continue
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        if src_path.is_symlink():
            dst_path.symlink_to(src_path.readlink())
        else:
            shutil.copy2(src_path, dst_path)
        copied += 1
    return copied


def _extract_tar_skip_existing(archive_path: Path, dest_dir: Path) -> int:
    copied = 0
    dest_resolved = dest_dir.resolve()
    with tarfile.open(archive_path, "r:*") as tar:
        for member in tar.getmembers():
            rel = Path(member.name.lstrip("./"))
            if not rel.parts:
                continue
            dst_path = (dest_dir / rel).resolve()
            if not str(dst_path).startswith(str(dest_resolved)):
                raise SystemError(f"Unsafe path in firmware archive: {member.name}")
            if member.isdir():
                dst_path.mkdir(parents=True, exist_ok=True)
                continue
            if dst_path.exists() or dst_path.is_symlink():
                continue
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            if member.issym():
                dst_path.symlink_to(member.linkname)
                copied += 1
            elif member.isfile():
                extracted = tar.extractfile(member)
                if extracted is not None:
                    with extracted, dst_path.open("wb") as out_f:
                        shutil.copyfileobj(extracted, out_f)
                    copied += 1
    return copied
