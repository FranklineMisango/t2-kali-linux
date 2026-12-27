"""GRUB and rEFInd bootloader configuration for Apple T2 Macs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Sequence

from .system import CommandRunner

GRUB_CMDLINE_RE = re.compile(r'^(GRUB_CMDLINE_LINUX_DEFAULT=)"([^"]*)"(.*)$', re.MULTILINE)


def merge_grub_cmdline(grub_content: str, required_params: Sequence[str]) -> str:
    """Idempotently add kernel boot parameters to `GRUB_CMDLINE_LINUX_DEFAULT`."""
    match = GRUB_CMDLINE_RE.search(grub_content)
    if not match:
        joined = " ".join(required_params)
        suffix = "" if not grub_content or grub_content.endswith("\n") else "\n"
        return f'{grub_content}{suffix}GRUB_CMDLINE_LINUX_DEFAULT="{joined}"\n'

    prefix, existing_val, trailing = match.groups()
    tokens = existing_val.split()
    for param in required_params:
        if param not in tokens:
            tokens.append(param)
    new_line = f'{prefix}"{" ".join(tokens)}"{trailing}'
    return grub_content[: match.start()] + new_line + grub_content[match.end() :]


def render_refind_linux_conf(root_uuid: str, boot_params: Sequence[str]) -> str:
    """Render `/boot/refind_linux.conf` with T2 boot options for direct kernel loading."""
    params_str = " ".join(boot_params)
    extra = f" {params_str}" if params_str else ""
    return (
        f'"Boot Kali T2"          "root=UUID={root_uuid} ro quiet{extra}"\n'
        f'"Boot Kali T2 verbose"  "root=UUID={root_uuid} ro{extra}"\n'
        f'"Boot Kali T2 single"   "root=UUID={root_uuid} ro single{extra}"\n'
    )


def configure_bootloaders(
    target_root: Path,
    *,
    root_uuid: str,
    boot_params: Sequence[str],
    runner: CommandRunner,
) -> bool:
    """Update `/etc/default/grub` (`update-grub`) and write `/boot/refind_linux.conf`.

    Returns True if `update-grub` succeeded (or was skipped cleanly in dry-run).
    """
    grub_ok = True
    grub_file = target_root / "etc" / "default" / "grub"
    refind_file = target_root / "boot" / "refind_linux.conf"

    if runner.dry_run:
        print(f"[dry-run] Update {grub_file} with: {' '.join(boot_params)}")
        print("[dry-run] chroot update-grub")
        print(f"[dry-run] Write {refind_file} for UUID={root_uuid}")
        return True

    if grub_file.is_file():
        original = grub_file.read_text(encoding="utf-8")
        updated = merge_grub_cmdline(original, boot_params)
        grub_file.write_text(updated, encoding="utf-8")
        proc = runner.chroot(target_root, ["update-grub"], check=False)
        grub_ok = proc.returncode == 0

    refind_file.parent.mkdir(parents=True, exist_ok=True)
    refind_file.write_text(
        render_refind_linux_conf(root_uuid, boot_params),
        encoding="utf-8",
    )
    return grub_ok
