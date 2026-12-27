"""Configuration dataclasses and constants for t2-kali-linux."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_MOUNT_POINT = Path("/mnt/kali-t2")
DEFAULT_T2_CODENAME = "testing"
DEFAULT_HOST_BRCM_DIR = Path("/lib/firmware/brcm")
DEFAULT_HOST_T2_KEY = Path("/etc/apt/trusted.gpg.d/t2-ubuntu-repo.gpg")

T2_REPO_BASE_URL = "https://adityagarg8.github.io/t2-ubuntu-repo"
T2_REPO_KEY_URL = f"{T2_REPO_BASE_URL}/KEY.gpg"
T2_REPO_RELEASES_URL = "https://github.com/AdityaGarg8/t2-ubuntu-repo/releases/download"
TARGET_T2_KEY_PATH = Path("/etc/apt/trusted.gpg.d/t2-ubuntu-repo.gpg")
TARGET_T2_LIST_PATH = Path("/etc/apt/sources.list.d/t2.list")

DEFAULT_BOOT_PARAMS: tuple[str, ...] = (
    "intel_iommu=on",
    "iommu=pt",
    "pm_async=off",
)

GPU_FIRMWARE_PACKAGES: tuple[str, ...] = (
    "firmware-amd-graphics",
    "firmware-intel-graphics",
)

T2_HELPER_PACKAGES: tuple[str, ...] = (
    "apple-t2-audio-config",
    "t2-ncm",
)

SPLIT_BCE_MODULES: tuple[str, ...] = (
    "t2bce_dma",
    "t2bce_core",
    "t2bce_vhci",
)

LEGACY_BCE_MODULES: tuple[str, ...] = ("apple-bce",)


@dataclass(frozen=True)
class PatchConfig:
    """Runtime configuration for an in-place Kali T2 patch run."""

    target_partition: Path
    codename: str = DEFAULT_T2_CODENAME
    mount_point: Path = DEFAULT_MOUNT_POINT
    firmware_source: Path = DEFAULT_HOST_BRCM_DIR
    host_t2_key: Path = DEFAULT_HOST_T2_KEY
    boot_params: tuple[str, ...] = field(default_factory=lambda: DEFAULT_BOOT_PARAMS)
    install_gpu_firmware: bool = True
    install_t2_helpers: bool = True
    dry_run: bool = False
