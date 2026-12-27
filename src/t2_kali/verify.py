"""Offline pre-boot verification for a T2-patched Kali Linux root filesystem."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .config import DEFAULT_BOOT_PARAMS
from .firmware import count_apple_firmware
from .kernel import find_latest_t2_kernel
from .system import CommandRunner, parse_os_release


@dataclass(frozen=True)
class CheckResult:
    """Result of a single verification check."""

    name: str
    passed: bool
    detail: str


def verify_target_root(
    target_root: Path,
    runner: CommandRunner,
    *,
    required_boot_params: Sequence[str] = DEFAULT_BOOT_PARAMS,
) -> list[CheckResult]:
    """Run read-only pre-boot verification checks against a mounted Kali root."""
    checks: list[CheckResult] = []

    os_info = parse_os_release(target_root)
    is_kali = os_info.get("ID", "").lower() == "kali"
    checks.append(
        CheckResult(
            name="Kali OS release",
            passed=is_kali,
            detail=os_info.get("PRETTY_NAME", "missing /etc/os-release"),
        )
    )

    kver = find_latest_t2_kernel(target_root)
    checks.append(
        CheckResult(
            name="T2 kernel installed",
            passed=kver is not None,
            detail=kver or "no T2 kernel directory found in /lib/modules",
        )
    )

    initrd_path = target_root / "boot" / f"initrd.img-{kver}" if kver else None
    vmlinuz_path = target_root / "boot" / f"vmlinuz-{kver}" if kver else None
    boot_files_ok = bool(
        initrd_path and initrd_path.is_file() and vmlinuz_path and vmlinuz_path.is_file()
    )
    checks.append(
        CheckResult(
            name="Kernel & initramfs images",
            passed=boot_files_ok,
            detail=(
                f"{vmlinuz_path.name}, {initrd_path.name}"
                if boot_files_ok and vmlinuz_path and initrd_path
                else "missing vmlinuz or initrd.img for T2 kernel"
            ),
        )
    )

    t2_conf = target_root / "etc" / "modules-load.d" / "t2.conf"
    t2_conf_text = t2_conf.read_text(encoding="utf-8").strip() if t2_conf.is_file() else ""
    checks.append(
        CheckResult(
            name="T2 modules-load config",
            passed=bool(t2_conf_text),
            detail=t2_conf_text or "missing /etc/modules-load.d/t2.conf",
        )
    )

    apple_fw_count = count_apple_firmware(target_root)
    checks.append(
        CheckResult(
            name="Broadcom Apple firmware",
            passed=apple_fw_count > 0,
            detail=f"{apple_fw_count} Apple firmware files in /lib/firmware/brcm",
        )
    )

    amd_fw_dir = target_root / "lib" / "firmware" / "amdgpu"
    amd_fw_count = len(list(amd_fw_dir.glob("*"))) if amd_fw_dir.is_dir() else 0
    checks.append(
        CheckResult(
            name="AMD GPU firmware",
            passed=amd_fw_count > 0,
            detail=f"{amd_fw_count} files in /lib/firmware/amdgpu",
        )
    )

    if initrd_path and initrd_path.is_file():
        lsinitrd = runner.run(
            ["lsinitramfs", str(initrd_path)],
            check=False,
            capture_output=True,
            allow_in_dry_run=True,
        )
        if lsinitrd.returncode == 0:
            entries = lsinitrd.stdout.splitlines()
            has_bce = any("t2bce" in line or "apple-bce" in line or "apple_bce" in line for line in entries)
            has_amdgpu = any("firmware/amdgpu/" in line for line in entries)
            checks.append(
                CheckResult(
                    name="Initramfs T2 BCE module",
                    passed=has_bce,
                    detail="present in initrd" if has_bce else "not found in initrd",
                )
            )
            checks.append(
                CheckResult(
                    name="Initramfs AMD GPU firmware",
                    passed=has_amdgpu,
                    detail="present in initrd" if has_amdgpu else "not found in initrd",
                )
            )

    refind_conf = target_root / "boot" / "refind_linux.conf"
    refind_text = refind_conf.read_text(encoding="utf-8") if refind_conf.is_file() else ""
    refind_ok = bool(refind_text) and all(p in refind_text for p in required_boot_params)
    checks.append(
        CheckResult(
            name="rEFInd boot parameters",
            passed=refind_ok,
            detail="/boot/refind_linux.conf valid" if refind_ok else "missing or incomplete /boot/refind_linux.conf",
        )
    )

    grub_conf = target_root / "etc" / "default" / "grub"
    grub_text = grub_conf.read_text(encoding="utf-8") if grub_conf.is_file() else ""
    grub_ok = bool(grub_text) and all(p in grub_text for p in required_boot_params)
    checks.append(
        CheckResult(
            name="GRUB boot parameters",
            passed=grub_ok,
            detail="/etc/default/grub valid" if grub_ok else "missing or incomplete T2 params in /etc/default/grub",
        )
    )

    return checks


def format_verification_report(checks: Sequence[CheckResult]) -> str:
    """Format verification results as a plain-text table."""
    lines = ["Verification Report:", "-" * 72]
    for check in checks:
        status = "PASS" if check.passed else "FAIL"
        lines.append(f"[{status}] {check.name:<28} {check.detail}")
    passed = sum(1 for c in checks if c.passed)
    lines.append("-" * 72)
    lines.append(f"Result: {passed}/{len(checks)} checks passed")
    return "\n".join(lines)
