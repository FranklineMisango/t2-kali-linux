"""Managed mount and chroot lifecycle for target Kali root filesystems."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from .system import CommandRunner, PartitionInfo, SystemError, is_mountpoint, parse_os_release

CHROOT_BIND_MOUNTS: tuple[tuple[str, str, list[str]], ...] = (
    ("/dev", "dev", ["--bind"]),
    ("/dev/pts", "dev/pts", ["--bind"]),
    ("proc", "proc", ["-t", "proc"]),
    ("sysfs", "sys", ["-t", "sysfs"]),
)


class ChrootSession:
    """Context manager that mounts a Kali root partition and prepares a chroot."""

    def __init__(
        self,
        partition: PartitionInfo,
        mount_point: Path,
        runner: CommandRunner,
        *,
        read_only: bool = False,
        prepare_chroot: bool = True,
    ) -> None:
        self.partition = partition
        self.mount_point = mount_point
        self.runner = runner
        self.read_only = read_only
        self.prepare_chroot = prepare_chroot and not read_only
        self._resolv_backup: Path | None = None
        self._mounted_root = False
        self._mounted_subs: list[Path] = []

    def __enter__(self) -> ChrootSession:
        if self.partition.mountpoint and not self.read_only:
            print(f"[*] Unmounting {self.partition.device} from {self.partition.mountpoint}...")
            self.runner.run(["umount", str(self.partition.device)])

        if self.read_only and self.partition.mountpoint:
            self.mount_point = self.partition.mountpoint
            return self

        if not self.runner.dry_run:
            self.mount_point.mkdir(parents=True, exist_ok=True)

        mount_cmd = ["mount"]
        if self.read_only:
            mount_cmd.extend(["-o", "ro"])
        mount_cmd.extend([str(self.partition.device), str(self.mount_point)])
        self.runner.run(mount_cmd)
        self._mounted_root = True

        if not self.runner.dry_run:
            os_info = parse_os_release(self.mount_point)
            if os_info.get("ID", "").lower() != "kali":
                self.close()
                raise SystemError(
                    f"{self.partition.device} does not look like a Kali Linux root "
                    f"(found ID={os_info.get('ID', 'unknown')!r})."
                )

        if self.prepare_chroot:
            self._setup_chroot_env()

        return self

    def _setup_chroot_env(self) -> None:
        for source, rel_target, flags in CHROOT_BIND_MOUNTS:
            target = self.mount_point / rel_target
            self.runner.run(["mount", *flags, source, str(target)])
            self._mounted_subs.append(target)

        resolv = self.mount_point / "etc" / "resolv.conf"
        if self.runner.dry_run:
            print(f"[dry-run] Configure temporary DNS in {resolv}")
            return

        if resolv.exists() or resolv.is_symlink():
            backup = self.mount_point / "etc" / f"resolv.conf.t2bak.{os.getpid()}"
            resolv.rename(backup)
            self._resolv_backup = backup

        host_resolv = Path("/etc/resolv.conf")
        if host_resolv.exists():
            shutil.copyfile(host_resolv, resolv, follow_symlinks=True)
        else:
            resolv.write_text("nameserver 1.1.1.1\nnameserver 8.8.8.8\n", encoding="utf-8")

    def close(self) -> None:
        """Restore resolv.conf and cleanly unmount all virtual and root filesystems."""
        if self._resolv_backup and self._resolv_backup.exists() and not self.runner.dry_run:
            resolv = self.mount_point / "etc" / "resolv.conf"
            if resolv.exists() or resolv.is_symlink():
                resolv.unlink()
            self._resolv_backup.rename(resolv)
            self._resolv_backup = None

        for sub in reversed(self._mounted_subs):
            if self.runner.dry_run or is_mountpoint(sub, self.runner):
                self.runner.run(["umount", "-lf", str(sub)], check=False)
        self._mounted_subs.clear()

        if self._mounted_root:
            if not self.read_only:
                self.runner.run(["sync"], check=False)
            if self.runner.dry_run or is_mountpoint(self.mount_point, self.runner):
                self.runner.run(["umount", str(self.mount_point)], check=False)
            self._mounted_root = False

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
