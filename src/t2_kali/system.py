"""Subprocess execution and Linux block-device helpers."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence


class SystemError(RuntimeError):
    """Raised when a system prerequisite or command fails."""


@dataclass(frozen=True)
class PartitionInfo:
    """Metadata describing a target Linux root partition."""

    device: Path
    fstype: str
    uuid: str
    mountpoint: Path | None


class CommandRunner:
    """Thin wrapper around subprocess.run supporting dry-run and chroot execution."""

    def __init__(self, *, dry_run: bool = False) -> None:
        self.dry_run = dry_run

    def run(
        self,
        cmd: Sequence[str],
        *,
        check: bool = True,
        capture_output: bool = False,
        input_text: str | None = None,
        env: Mapping[str, str] | None = None,
        allow_in_dry_run: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        """Run a host command, or print it when dry_run is active."""
        cmd_list = [str(part) for part in cmd]
        if self.dry_run and not allow_in_dry_run:
            print(f"[dry-run] {' '.join(cmd_list)}")
            return subprocess.CompletedProcess(cmd_list, 0, stdout="", stderr="")

        merged_env = dict(os.environ)
        if env:
            merged_env.update(env)

        try:
            return subprocess.run(
                cmd_list,
                check=check,
                capture_output=capture_output,
                text=True,
                input=input_text,
                env=merged_env,
            )
        except FileNotFoundError as exc:
            raise SystemError(f"Required executable not found: {cmd_list[0]}") from exc
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            detail = f": {stderr}" if stderr else ""
            raise SystemError(
                f"Command failed (exit {exc.returncode}): {' '.join(cmd_list)}{detail}"
            ) from exc

    def chroot(
        self,
        root: Path,
        cmd: Sequence[str],
        *,
        check: bool = True,
        capture_output: bool = False,
        env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run a command inside a chroot rooted at `root`."""
        full_cmd = ["chroot", str(root), "/usr/bin/env"]
        if env:
            for key, value in env.items():
                full_cmd.append(f"{key}={value}")
        full_cmd.extend(str(part) for part in cmd)
        return self.run(full_cmd, check=check, capture_output=capture_output)


def require_root() -> None:
    """Abort if the current process is not running as root."""
    if os.geteuid() != 0:
        raise SystemError("This operation requires root privileges. Re-run with sudo.")


def inspect_partition(device: Path, runner: CommandRunner) -> PartitionInfo:
    """Validate a block device and read its filesystem type, UUID, and mountpoint."""
    if not device.exists():
        raise SystemError(f"Device does not exist: {device}")

    stat_mode = device.stat().st_mode
    import stat

    if not stat.S_ISBLK(stat_mode):
        raise SystemError(f"Not a block device: {device}")

    host_root = runner.run(
        ["findmnt", "-no", "SOURCE", "/"],
        check=False,
        capture_output=True,
        allow_in_dry_run=True,
    ).stdout.strip()
    if host_root and Path(host_root).resolve() == device.resolve():
        raise SystemError(
            f"Refusing to operate on {device}: it is the active host root filesystem."
        )

    fstype = runner.run(
        ["blkid", "-s", "TYPE", "-o", "value", str(device)],
        check=False,
        capture_output=True,
        allow_in_dry_run=True,
    ).stdout.strip()
    uuid = runner.run(
        ["blkid", "-s", "UUID", "-o", "value", str(device)],
        check=False,
        capture_output=True,
        allow_in_dry_run=True,
    ).stdout.strip()
    mnt = runner.run(
        ["findmnt", "-no", "TARGET", str(device)],
        check=False,
        capture_output=True,
        allow_in_dry_run=True,
    ).stdout.strip()

    return PartitionInfo(
        device=device,
        fstype=fstype,
        uuid=uuid,
        mountpoint=Path(mnt) if mnt else None,
    )


def parse_os_release(root: Path) -> dict[str, str]:
    """Parse `<root>/etc/os-release` into a dictionary."""
    os_release = root / "etc" / "os-release"
    if not os_release.is_file():
        return {}
    result: dict[str, str] = {}
    for raw_line in os_release.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip().strip('"').strip("'")
    return result


def is_mountpoint(path: Path, runner: CommandRunner) -> bool:
    """Return True if `path` is currently a mountpoint."""
    proc = runner.run(
        ["mountpoint", "-q", str(path)],
        check=False,
        allow_in_dry_run=True,
    )
    return proc.returncode == 0
