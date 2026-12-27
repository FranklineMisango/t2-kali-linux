"""T2 APT repository setup, kernel/package installation, and initramfs module config."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Sequence

from .config import (
    GPU_FIRMWARE_PACKAGES,
    LEGACY_BCE_MODULES,
    SPLIT_BCE_MODULES,
    T2_HELPER_PACKAGES,
    T2_REPO_BASE_URL,
    T2_REPO_KEY_URL,
    T2_REPO_RELEASES_URL,
    TARGET_T2_KEY_PATH,
    TARGET_T2_LIST_PATH,
)
from .system import CommandRunner, SystemError


def render_t2_sources_list(codename: str) -> str:
    """Render `/etc/apt/sources.list.d/t2.list` for the given T2 repo codename."""
    key = str(TARGET_T2_KEY_PATH)
    return (
        f"deb [signed-by={key}] {T2_REPO_BASE_URL} ./\n"
        f"deb [signed-by={key}] {T2_REPO_RELEASES_URL}/{codename} ./\n"
    )


def configure_t2_apt_repo(
    target_root: Path,
    *,
    codename: str,
    host_key_path: Path,
    runner: CommandRunner,
) -> None:
    """Install the T2 APT signing key and repository list into `target_root`."""
    dest_key = target_root / TARGET_T2_KEY_PATH.relative_to("/")
    dest_list = target_root / TARGET_T2_LIST_PATH.relative_to("/")

    if runner.dry_run:
        print(f"[dry-run] Install T2 GPG key -> {dest_key}")
        print(f"[dry-run] Write T2 APT sources ({codename}) -> {dest_list}")
        return

    dest_key.parent.mkdir(parents=True, exist_ok=True)
    dest_list.parent.mkdir(parents=True, exist_ok=True)

    if host_key_path.is_file():
        shutil.copy2(host_key_path, dest_key)
    else:
        key_asc = runner.run(
            ["curl", "-fsSL", T2_REPO_KEY_URL],
            capture_output=True,
        ).stdout
        runner.run(
            ["gpg", "--dearmor", "--yes", "-o", str(dest_key)],
            input_text=key_asc,
        )

    dest_list.write_text(render_t2_sources_list(codename), encoding="utf-8")


def install_t2_packages(
    target_root: Path,
    runner: CommandRunner,
    *,
    install_gpu_firmware: bool = True,
    install_t2_helpers: bool = True,
) -> list[str]:
    """Install `linux-t2` plus optional GPU firmware and T2 helper packages in chroot.

    Returns a list of optional packages that failed or were unavailable.
    """
    apt_env = {"DEBIAN_FRONTEND": "noninteractive"}
    runner.chroot(target_root, ["apt-get", "update"], env=apt_env)
    runner.chroot(target_root, ["apt-get", "install", "-y", "linux-t2"], env=apt_env)

    optional_packages: list[str] = []
    if install_gpu_firmware:
        optional_packages.extend(GPU_FIRMWARE_PACKAGES)
    if install_t2_helpers:
        optional_packages.extend(T2_HELPER_PACKAGES)

    skipped: list[str] = []
    for pkg in optional_packages:
        show = runner.chroot(
            target_root,
            ["apt-cache", "show", pkg],
            check=False,
            capture_output=True,
            env=apt_env,
        )
        if show.returncode != 0:
            skipped.append(pkg)
            continue
        install = runner.chroot(
            target_root,
            ["apt-get", "install", "-y", pkg],
            check=False,
            env=apt_env,
        )
        if install.returncode != 0:
            skipped.append(pkg)
    return skipped


def _version_sort_key(version: str) -> list[tuple[int, int | str]]:
    tokens = re.split(r"(\d+)", version)
    return [(0, int(tok)) if tok.isdigit() else (1, tok) for tok in tokens if tok]


def find_latest_t2_kernel(target_root: Path) -> str | None:
    """Return the highest-versioned T2 kernel directory name in `<target_root>/lib/modules`."""
    modules_dir = target_root / "lib" / "modules"
    if not modules_dir.is_dir():
        return None
    candidates = [
        entry.name
        for entry in modules_dir.iterdir()
        if entry.is_dir() and "t2" in entry.name.lower()
    ]
    if not candidates:
        return None
    candidates.sort(key=_version_sort_key)
    return candidates[-1]


def detect_bce_module_family(target_root: Path, kernel_version: str) -> tuple[str, tuple[str, ...]]:
    """Detect whether a T2 kernel uses split `t2bce_*` modules or legacy `apple-bce`.

    Returns `(modules_load_entry, initramfs_modules)`.
    """
    kdir = target_root / "lib" / "modules" / kernel_version
    if not kdir.is_dir():
        raise SystemError(f"Kernel modules directory not found: {kdir}")

    has_split = any(kdir.rglob("t2bce_core.ko*"))
    if has_split:
        return ("t2bce_vhci", SPLIT_BCE_MODULES)

    has_legacy = any(kdir.rglob("apple-bce.ko*")) or any(kdir.rglob("apple_bce.ko*"))
    if has_legacy:
        return ("apple-bce", LEGACY_BCE_MODULES)

    raise SystemError(
        f"Neither t2bce_core nor apple-bce kernel module found in {kdir}."
    )


def merge_initramfs_modules(existing_content: str, required_modules: Sequence[str]) -> str:
    """Append missing modules to `/etc/initramfs-tools/modules` idempotently."""
    lines = existing_content.splitlines()
    present = {line.strip() for line in lines if line.strip() and not line.strip().startswith("#")}
    additions = [mod for mod in required_modules if mod not in present]
    if not additions:
        return existing_content if existing_content.endswith("\n") or not existing_content else existing_content + "\n"

    result = list(lines)
    if result and result[-1].strip():
        result.append("")
    result.extend(additions)
    return "\n".join(result) + "\n"


def configure_t2_modules_and_initramfs(
    target_root: Path,
    runner: CommandRunner,
) -> tuple[str, str, tuple[str, ...]]:
    """Configure T2 early-boot modules and rebuild the initramfs for the latest T2 kernel.

    Returns `(kernel_version, modules_load_entry, initramfs_modules)`.
    """
    if runner.dry_run:
        print("[dry-run] Detect T2 kernel in /lib/modules and configure t2bce/apple-bce modules")
        print("[dry-run] chroot update-initramfs -u -k <latest-t2-kernel>")
        return ("<dry-run>", "t2bce_vhci", SPLIT_BCE_MODULES)

    kver = find_latest_t2_kernel(target_root)
    if not kver:
        raise SystemError("No T2 kernel found in target /lib/modules after installation.")

    load_mod, initrd_mods = detect_bce_module_family(target_root, kver)

    modules_load_conf = target_root / "etc" / "modules-load.d" / "t2.conf"
    modules_load_conf.parent.mkdir(parents=True, exist_ok=True)
    modules_load_conf.write_text(f"{load_mod}\n", encoding="utf-8")

    initrd_modules_file = target_root / "etc" / "initramfs-tools" / "modules"
    initrd_modules_file.parent.mkdir(parents=True, exist_ok=True)
    existing = initrd_modules_file.read_text(encoding="utf-8") if initrd_modules_file.is_file() else ""
    updated = merge_initramfs_modules(existing, initrd_mods)
    initrd_modules_file.write_text(updated, encoding="utf-8")

    runner.chroot(target_root, ["update-initramfs", "-u", "-k", kver])
    return (kver, load_mod, initrd_mods)
