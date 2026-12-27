# t2-kali-linux

In-place Apple T2 hardware patcher, inspector, and pre-boot verifier for Kali Linux USB installations.

## Overview

Stock Kali Linux kernels do not include the Apple T2 Security Chip drivers (`t2bce_*` / `apple-bce`), Apple's proprietary Broadcom Wi-Fi/Bluetooth firmware, or the GPU firmware and boot parameters required on Intel T2 Macs (2018-2020).

`t2-kali-linux` patches an existing persistent Kali Linux `ext4` installation on a USB drive in-place via `chroot` from a running T2 Linux host (such as Ubuntu T2) without rebuilding or re-flashing an ISO image. It is written in pure Bash with zero third-party runtime dependencies.

### Verified Hardware

- MacBook Pro 16-inch, 2019 (`MacBookPro16,1`, Apple T2 Security Chip)
- Dual GPU: Intel UHD Graphics 630 (`i915`) + AMD Radeon Pro 5300M/5500M (`amdgpu`, Navi 14)
- Broadcom BCM4364 Wi-Fi / Bluetooth (`brcmfmac`)
- Kali GNU/Linux Rolling (`kali-rolling`) installed on external USB `ext4` root
- Booted via rEFInd (direct EFI kernel stub) and GRUB

## Features

- **In-place chroot patching:** Mounts the target `ext4` partition safely with automatic `trap`-based cleanup, temporary DNS forwarding, and refusal to operate on the active host root filesystem.
- **Broadcom Wi-Fi/Bluetooth firmware sync:** Copies proprietary Apple Broadcom firmware from a working T2 Linux host (`/lib/firmware/brcm`) or a `.tar` archive while preserving existing Kali firmware files.
- **T2 kernel and APT repository setup:** Configures `AdityaGarg8/t2-ubuntu-repo` (defaulting to the `testing` branch for Kali Rolling) and installs `linux-t2`.
- **Automatic BCE module detection:** Detects whether the installed T2 kernel uses the split `t2bce_dma` / `t2bce_core` / `t2bce_vhci` modules (kernel 7.2+) or the legacy `apple-bce` module, updates `/etc/modules-load.d/t2.conf` and `/etc/initramfs-tools/modules` idempotently, and rebuilds the initramfs.
- **Dual-GPU firmware support:** Installs `firmware-amd-graphics` and `firmware-intel-graphics` so `amdgpu` and `i915` initialize cleanly on dual-GPU T2 MacBook Pros (preventing LightDM/Xorg framebuffer failures).
- **GRUB and rEFInd configuration:** Idempotently adds `intel_iommu=on iommu=pt pm_async=off` to `/etc/default/grub` (`update-grub`) and writes `/boot/refind_linux.conf` with the target partition UUID for direct rEFInd kernel loading.
- **Offline pre-boot verification:** Inspects the patched filesystem and `lsinitramfs` output before rebooting to confirm the T2 kernel, BCE modules, Broadcom firmware, AMD GPU firmware, and bootloader configs are all in place.

## Project Structure

```text
t2-kali-linux/
├── bin/
│   └── t2-kali                  Zero-install Bash CLI (inspect, patch, verify)
├── lib/
│   ├── config.sh                Default constants and version metadata
│   ├── system.sh                Command runner, dry-run, and block-device checks
│   ├── chroot.sh                Managed mount, bind-mount, DNS, and trap cleanup
│   ├── firmware.sh              Broadcom firmware directory/tar synchronization
│   ├── kernel.sh                T2 APT repo, kernel/package install, and initramfs setup
│   ├── bootloader.sh            GRUB and rEFInd configuration writers
│   └── verify.sh                Offline pre-boot verification checks and report formatter
├── tests/
│   └── run_tests.sh             Pure-Bash unit and CLI test suite
└── LICENSE                      MIT License
```

## Prerequisites

1. **Host environment:** A Linux host with internet access (ideally an already-working T2 Linux install such as Ubuntu T2 so `/lib/firmware/brcm` and `/etc/apt/trusted.gpg.d/t2-ubuntu-repo.gpg` can be reused directly).
2. **Target USB drive:** A persistent Kali Linux installation with a writable `ext4` root partition (e.g., `/dev/sda1`). Read-only ISO9660 Live USBs cannot be patched in-place.
3. **Host tools:** Bash 4+, GNU coreutils/findutils/awk, `mount`, `umount`, `chroot`, `blkid`, `findmnt`, `mountpoint`, `tar`, `curl`, `gpg`, and `lsinitramfs` (optional, for initrd inspection).
4. **Secure Boot:** Disabled in macOS Startup Security Utility (`No Security` + `Allow booting from external or removable media`).

## Installation

Run directly from a clone with zero installation:

```bash
git clone https://github.com/FranklineMisango/t2-kali-linux.git
cd t2-kali-linux
./bin/t2-kali --help
```

Optionally, symlink it into `/usr/local/bin`:

```bash
sudo ln -sf "$(pwd)/bin/t2-kali" /usr/local/bin/t2-kali
```

## Usage

First, identify your Kali USB `ext4` root partition:

```bash
lsblk -o NAME,SIZE,FSTYPE,LABEL,UUID,TRAN,MOUNTPOINTS
```

### 1. Inspect the USB Partition (Read-Only)

```bash
sudo ./bin/t2-kali inspect /dev/sda1
```

If the partition is already mounted (for example via `udisksctl mount -b /dev/sda1 -o ro`), you can inspect the mount directory without `sudo`:

```bash
./bin/t2-kali inspect /run/media/$USER/<uuid>
```

### 2. Patch Kali In-Place for Apple T2

Preview the exact operations without modifying the disk:

```bash
./bin/t2-kali patch /dev/sda1 --dry-run
```

Apply the patch:

```bash
sudo ./bin/t2-kali patch /dev/sda1
```

#### Common Options

| Flag | Default | Description |
| --- | --- | --- |
| `--codename` | `testing` | T2 APT repository branch (`testing` for Kali Rolling, or `trixie`, `resolute`). |
| `--firmware-source` | `/lib/firmware/brcm` | Host firmware directory or `.tar` archive containing Apple Broadcom files. |
| `--host-key` | `/etc/apt/trusted.gpg.d/t2-ubuntu-repo.gpg` | Local T2 APT keyring to copy (falls back to downloading `KEY.gpg`). |
| `--boot-params` | `intel_iommu=on iommu=pt pm_async=off` | Kernel parameters written to GRUB and `/boot/refind_linux.conf`. |
| `--skip-gpu-firmware` | off | Skip installing `firmware-amd-graphics` and `firmware-intel-graphics`. |
| `--skip-t2-helpers` | off | Skip installing `apple-t2-audio-config` and `t2-ncm`. |
| `--mount-point` | `/mnt/kali-t2` | Temporary chroot mount point. |
| `--dry-run` | off | Print planned commands without touching the target partition. |

### 3. Verify Before Rebooting

```bash
sudo ./bin/t2-kali verify /dev/sda1
```

Example output:

```text
Verification Report:
------------------------------------------------------------------------
[PASS] Kali OS release              Kali GNU/Linux Rolling
[PASS] T2 kernel installed          7.4.0-1-t2-forky
[PASS] Kernel & initramfs images    vmlinuz-7.4.0-1-t2-forky, initrd.img-7.4.0-1-t2-forky
[PASS] T2 modules-load config       t2bce_vhci
[PASS] Broadcom Apple firmware      148 Apple firmware files in /lib/firmware/brcm
[PASS] AMD GPU firmware             857 files in /lib/firmware/amdgpu
[PASS] Initramfs T2 BCE module      present in initrd
[PASS] Initramfs AMD GPU firmware   present in initrd
[PASS] rEFInd boot parameters       /boot/refind_linux.conf valid
[PASS] GRUB boot parameters         /etc/default/grub valid
------------------------------------------------------------------------
Result: 10/10 checks passed
```

## First Boot Into Kali

1. Reboot with the USB connected and select the **`vmlinuz-*-t2*`** entry in rEFInd (not the stock `*-kali-amd64` kernel).
2. Finish configuring `t2-ncm` (its post-install script requires a live NetworkManager daemon, so it defers during chroot):

   ```bash
   sudo dpkg --configure -a
   ```

3. Verify the running kernel and T2 drivers:

   ```bash
   uname -r
   lsmod | grep -E 't2bce|apple_bce|brcmfmac|amdgpu'
   ```

## Troubleshooting

### LightDM fails to start (`Cannot run in framebuffer mode`)

On dual-GPU T2 MacBook Pros (such as the 2019 16-inch MacBook Pro with AMD Radeon Navi 14), the internal display is wired to the AMD GPU at boot. If `firmware-amd-graphics` is missing, `amdgpu` aborts during initialization (`Direct firmware load for amdgpu/navi14_sos.bin failed with error -2`) and Xorg exits.

Re-run `sudo ./bin/t2-kali patch /dev/sda1` (without `--skip-gpu-firmware`) and confirm `[PASS] Initramfs AMD GPU firmware` in `t2-kali verify`.

### `t2-ncm` post-install error during chroot

During chroot installation, `t2-ncm` prints `Could not create NMClient object` because NetworkManager is not running inside the chroot. This is harmless and does not block booting. Run `sudo dpkg --configure -a` once booted into Kali to finish configuring the Apple T2 Bridge network profile.

### Black screen when selecting macOS in rEFInd

On T2 Macs, a prior hard/force shutdown can cause macOS to hang on a black screen when launched from rEFInd. Power off completely, boot once while holding `Option` (`Alt`), select **Macintosh HD** from Apple's native Startup Manager, and reboot normally. Subsequent boots from rEFInd will work again.

## Development and Testing

Run the pure-Bash test suite:

```bash
./tests/run_tests.sh
```

## License

MIT License. See [LICENSE](LICENSE).
