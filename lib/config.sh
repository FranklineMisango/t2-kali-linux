# Default constants and metadata for t2-kali-linux.
# shellcheck shell=bash

T2_KALI_VERSION="0.1.0"

DEFAULT_MOUNT_POINT="/mnt/kali-t2"
DEFAULT_T2_CODENAME="testing"
DEFAULT_HOST_BRCM_DIR="/lib/firmware/brcm"
DEFAULT_HOST_T2_KEY="/etc/apt/trusted.gpg.d/t2-ubuntu-repo.gpg"

T2_REPO_BASE_URL="https://adityagarg8.github.io/t2-ubuntu-repo"
T2_REPO_KEY_URL="${T2_REPO_BASE_URL}/KEY.gpg"
T2_REPO_RELEASES_URL="https://github.com/AdityaGarg8/t2-ubuntu-repo/releases/download"
TARGET_T2_KEY_PATH="/etc/apt/trusted.gpg.d/t2-ubuntu-repo.gpg"
TARGET_T2_LIST_PATH="/etc/apt/sources.list.d/t2.list"

DEFAULT_BOOT_PARAMS=("intel_iommu=on" "iommu=pt" "pm_async=off")
GPU_FIRMWARE_PACKAGES=("firmware-amd-graphics" "firmware-intel-graphics")
T2_HELPER_PACKAGES=("apple-t2-audio-config" "t2-ncm")

SPLIT_BCE_MODULES=("t2bce_dma" "t2bce_core" "t2bce_vhci")
LEGACY_BCE_MODULES=("apple-bce")
