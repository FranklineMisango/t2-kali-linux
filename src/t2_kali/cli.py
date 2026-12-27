"""Command-line interface for t2-kali-linux."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .bootloader import configure_bootloaders
from .chroot import ChrootSession
from .config import (
    DEFAULT_BOOT_PARAMS,
    DEFAULT_HOST_BRCM_DIR,
    DEFAULT_HOST_T2_KEY,
    DEFAULT_MOUNT_POINT,
    DEFAULT_T2_CODENAME,
    PatchConfig,
)
from .firmware import count_apple_firmware, sync_broadcom_firmware
from .kernel import (
    configure_t2_apt_repo,
    configure_t2_modules_and_initramfs,
    find_latest_t2_kernel,
    install_t2_packages,
)
from .system import (
    CommandRunner,
    SystemError,
    inspect_partition,
    parse_os_release,
    require_root,
)
from .verify import format_verification_report, verify_target_root


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="t2-kali",
        description=(
            "Patch, inspect, and verify an installed Kali Linux USB root partition "
            "for Apple T2 Macs."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # inspect
    p_inspect = subparsers.add_parser(
        "inspect",
        help="Read-only inspection of a Kali USB partition or mounted root directory.",
    )
    p_inspect.add_argument(
        "target",
        type=Path,
        help="Target ext4 partition (e.g. /dev/sda1) or mounted root directory.",
    )
    p_inspect.add_argument(
        "--mount-point",
        type=Path,
        default=DEFAULT_MOUNT_POINT,
        help=f"Temporary mount point when mounting a block device (default: {DEFAULT_MOUNT_POINT}).",
    )

    # patch
    p_patch = subparsers.add_parser(
        "patch",
        help="Patch an installed Kali Linux ext4 partition in-place for Apple T2 Macs.",
    )
    p_patch.add_argument(
        "partition",
        type=Path,
        help="Target Kali ext4 partition (e.g. /dev/sda1).",
    )
    p_patch.add_argument(
        "--codename",
        default=DEFAULT_T2_CODENAME,
        help=f"T2 APT repository release codename (default: {DEFAULT_T2_CODENAME}).",
    )
    p_patch.add_argument(
        "--mount-point",
        type=Path,
        default=DEFAULT_MOUNT_POINT,
        help=f"Chroot mount point (default: {DEFAULT_MOUNT_POINT}).",
    )
    p_patch.add_argument(
        "--firmware-source",
        type=Path,
        default=DEFAULT_HOST_BRCM_DIR,
        help=(
            "Directory or .tar archive containing Apple Broadcom Wi-Fi/BT firmware "
            f"(default: {DEFAULT_HOST_BRCM_DIR})."
        ),
    )
    p_patch.add_argument(
        "--host-key",
        type=Path,
        default=DEFAULT_HOST_T2_KEY,
        help=f"Local T2 APT GPG keyring to reuse if present (default: {DEFAULT_HOST_T2_KEY}).",
    )
    p_patch.add_argument(
        "--boot-params",
        nargs="+",
        default=list(DEFAULT_BOOT_PARAMS),
        help="Kernel boot parameters to add to GRUB and rEFInd.",
    )
    p_patch.add_argument(
        "--skip-gpu-firmware",
        action="store_true",
        help="Skip installing firmware-amd-graphics and firmware-intel-graphics.",
    )
    p_patch.add_argument(
        "--skip-t2-helpers",
        action="store_true",
        help="Skip installing apple-t2-audio-config and t2-ncm.",
    )
    p_patch.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned actions without modifying the target partition.",
    )

    # verify
    p_verify = subparsers.add_parser(
        "verify",
        help="Run offline pre-boot verification checks on a patched Kali partition or root directory.",
    )
    p_verify.add_argument(
        "target",
        type=Path,
        help="Target ext4 partition (e.g. /dev/sda1) or mounted root directory.",
    )
    p_verify.add_argument(
        "--mount-point",
        type=Path,
        default=DEFAULT_MOUNT_POINT,
        help=f"Temporary mount point when mounting a block device (default: {DEFAULT_MOUNT_POINT}).",
    )
    p_verify.add_argument(
        "--boot-params",
        nargs="+",
        default=list(DEFAULT_BOOT_PARAMS),
        help="Expected kernel boot parameters in GRUB and rEFInd.",
    )

    return parser


def run_patch(config: PatchConfig) -> int:
    """Execute the full 7-step in-place Kali T2 patch workflow."""
    if not config.dry_run:
        require_root()

    runner = CommandRunner(dry_run=config.dry_run)
    part = inspect_partition(config.target_partition, runner)
    if part.fstype != "ext4":
        raise SystemError(
            f"Expected ext4 filesystem on {part.device}, found {part.fstype or 'unknown'!r}."
        )
    if not part.uuid:
        raise SystemError(f"Could not read UUID for {part.device}.")

    print(f"[1/7] Mounting {part.device} (UUID={part.uuid}) at {config.mount_point}...")
    with ChrootSession(part, config.mount_point, runner) as session:
        root = session.mount_point
        if not config.dry_run:
            os_info = parse_os_release(root)
            print(f"      Detected: {os_info.get('PRETTY_NAME', 'Kali Linux')}")

        print(f"[2/7] Syncing Broadcom Wi-Fi/BT firmware from {config.firmware_source}...")
        if config.firmware_source.exists():
            copied, apple_total = sync_broadcom_firmware(
                config.firmware_source,
                root,
                dry_run=config.dry_run,
            )
            if not config.dry_run:
                print(f"      Copied {copied} new files ({apple_total} Apple firmware files total)")
        else:
            print(f"      Warning: {config.firmware_source} not found; skipping firmware sync.")

        print(f"[3/7] Configuring T2 APT repository ({config.codename})...")
        configure_t2_apt_repo(
            root,
            codename=config.codename,
            host_key_path=config.host_t2_key,
            runner=runner,
        )

        print("[4/7] Installing linux-t2 kernel, GPU firmware, and T2 helpers in chroot...")
        skipped = install_t2_packages(
            root,
            runner,
            install_gpu_firmware=config.install_gpu_firmware,
            install_t2_helpers=config.install_t2_helpers,
        )
        if skipped:
            print(
                "      Note: optional packages skipped or deferred to first boot: "
                + ", ".join(skipped)
            )

        print("[5/7] Configuring T2 early-boot modules and rebuilding initramfs...")
        kver, load_mod, initrd_mods = configure_t2_modules_and_initramfs(root, runner)
        print(f"      Kernel: {kver} | modules-load: {load_mod} | initramfs: {', '.join(initrd_mods)}")

        print("[6/7] Updating GRUB and writing /boot/refind_linux.conf...")
        grub_ok = configure_bootloaders(
            root,
            root_uuid=part.uuid,
            boot_params=config.boot_params,
            runner=runner,
        )
        if not grub_ok:
            print("      Warning: update-grub returned non-zero (rEFInd config was still written).")

        print("[7/7] Running pre-boot verification...")
        if not config.dry_run:
            checks = verify_target_root(root, runner, required_boot_params=config.boot_params)
            print(format_verification_report(checks))

    print(f"Done. {part.device} is patched and cleanly unmounted.")
    return 0


def _inspect_root(root: Path, header: str) -> int:
    os_info = parse_os_release(root)
    kver = find_latest_t2_kernel(root)
    boot_dir = root / "boot"
    kernels = sorted(p.name for p in boot_dir.glob("vmlinuz-*")) if boot_dir.is_dir() else []
    apple_fw = count_apple_firmware(root)
    refind_exists = (boot_dir / "refind_linux.conf").is_file()
    grub_exists = (root / "etc" / "default" / "grub").is_file()

    print(header)
    print(f"  OS:               {os_info.get('PRETTY_NAME', 'unknown')}")
    print(f"  Installed kernels:{' ' + ', '.join(kernels) if kernels else ' none'}")
    print(f"  Latest T2 kernel: {kver or 'none'}")
    print(f"  Apple brcm fw:    {apple_fw} files")
    print(f"  GRUB config:      {'present' if grub_exists else 'missing'}")
    print(f"  rEFInd config:    {'present' if refind_exists else 'missing'}")
    return 0


def run_inspect(target: Path, mount_point: Path) -> int:
    """Inspect a mounted root directory or block device read-only."""
    if target.is_dir():
        return _inspect_root(target, f"Target directory: {target}")

    runner = CommandRunner(dry_run=False)
    part = inspect_partition(target, runner)
    if not part.mountpoint:
        require_root()
    with ChrootSession(part, mount_point, runner, read_only=True, prepare_chroot=False) as session:
        return _inspect_root(
            session.mount_point,
            f"Partition: {part.device} (fstype={part.fstype}, UUID={part.uuid})",
        )


def run_verify(target: Path, mount_point: Path, boot_params: Sequence[str]) -> int:
    """Run offline pre-boot verification on a mounted root or block device."""
    runner = CommandRunner(dry_run=False)
    if target.is_dir():
        checks = verify_target_root(target, runner, required_boot_params=boot_params)
        print(format_verification_report(checks))
        return 0 if all(c.passed for c in checks) else 1

    part = inspect_partition(target, runner)
    if not part.mountpoint:
        require_root()
    with ChrootSession(part, mount_point, runner, read_only=True, prepare_chroot=False) as session:
        checks = verify_target_root(session.mount_point, runner, required_boot_params=boot_params)
        print(format_verification_report(checks))
        return 0 if all(c.passed for c in checks) else 1


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "inspect":
            return run_inspect(args.target, args.mount_point)
        if args.command == "verify":
            return run_verify(args.target, args.mount_point, args.boot_params)
        if args.command == "patch":
            cfg = PatchConfig(
                target_partition=args.partition,
                codename=args.codename,
                mount_point=args.mount_point,
                firmware_source=args.firmware_source,
                host_t2_key=args.host_key,
                boot_params=tuple(args.boot_params),
                install_gpu_firmware=not args.skip_gpu_firmware,
                install_t2_helpers=not args.skip_t2_helpers,
                dry_run=args.dry_run,
            )
            return run_patch(cfg)
    except SystemError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    parser.error(f"Unknown command: {args.command}")
    return 2
