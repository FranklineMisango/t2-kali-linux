#!/usr/bin/env bash
# Pure-Bash unit and CLI test suite for t2-kali-linux.

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
LIB_DIR="${ROOT_DIR}/lib"
CLI="${ROOT_DIR}/bin/t2-kali"

# shellcheck source=../lib/config.sh
source "${LIB_DIR}/config.sh"
# shellcheck source=../lib/system.sh
source "${LIB_DIR}/system.sh"
# shellcheck source=../lib/firmware.sh
source "${LIB_DIR}/firmware.sh"
# shellcheck source=../lib/kernel.sh
source "${LIB_DIR}/kernel.sh"
# shellcheck source=../lib/bootloader.sh
source "${LIB_DIR}/bootloader.sh"
# shellcheck source=../lib/verify.sh
source "${LIB_DIR}/verify.sh"

TESTS_RUN=0
TESTS_PASSED=0
TESTS_FAILED=0

TMP_BASE="$(mktemp -d)"
trap 'rm -rf "${TMP_BASE}"' EXIT

fail() {
    printf '  FAIL: %s\n' "$*" >&2
    return 1
}

assert_eq() {
    local actual="$1"
    local expected="$2"
    local msg="${3:-expected equality}"
    if [[ "${actual}" != "${expected}" ]]; then
        fail "${msg}: expected '${expected}', got '${actual}'"
    fi
}

assert_contains() {
    local haystack="$1"
    local needle="$2"
    local msg="${3:-expected substring}"
    if [[ "${haystack}" != *"${needle}"* ]]; then
        fail "${msg}: '${needle}' not found in output"
    fi
}

run_test() {
    local name="$1"
    TESTS_RUN=$((TESTS_RUN + 1))
    if ("${name}"); then
        TESTS_PASSED=$((TESTS_PASSED + 1))
        printf '[PASS] %s\n' "${name}"
    else
        TESTS_FAILED=$((TESTS_FAILED + 1))
        printf '[FAIL] %s\n' "${name}"
    fi
}

# --- Bootloader tests ---

test_merge_grub_cmdline_appends_missing_params() {
    local original updated
    original=$'GRUB_DEFAULT=0\nGRUB_CMDLINE_LINUX_DEFAULT="quiet"\nGRUB_CMDLINE_LINUX=""\n'
    updated="$(printf '%s' "${original}" | merge_grub_cmdline_content "${DEFAULT_BOOT_PARAMS[@]}")"
    assert_contains "${updated}" 'GRUB_CMDLINE_LINUX_DEFAULT="quiet intel_iommu=on iommu=pt pm_async=off"'
}

test_merge_grub_cmdline_is_idempotent() {
    local original updated
    original='GRUB_CMDLINE_LINUX_DEFAULT="quiet intel_iommu=on iommu=pt pm_async=off"'
    updated="$(printf '%s\n' "${original}" | merge_grub_cmdline_content "${DEFAULT_BOOT_PARAMS[@]}")"
    assert_eq "${updated}" "${original}" "idempotent GRUB cmdline"
}

test_merge_grub_cmdline_adds_missing_key() {
    local original updated
    original="GRUB_TIMEOUT=5"
    updated="$(printf '%s\n' "${original}" | merge_grub_cmdline_content "${DEFAULT_BOOT_PARAMS[@]}")"
    assert_contains "${updated}" 'GRUB_CMDLINE_LINUX_DEFAULT="intel_iommu=on iommu=pt pm_async=off"'
}

test_render_refind_linux_conf() {
    local uuid="e307d806-03c7-4816-a8be-5092fb2d91ac"
    local conf
    conf="$(render_refind_linux_conf "${uuid}" "${DEFAULT_BOOT_PARAMS[@]}")"
    assert_contains "${conf}" "root=UUID=${uuid} ro quiet intel_iommu=on iommu=pt pm_async=off"
    assert_contains "${conf}" "root=UUID=${uuid} ro single intel_iommu=on iommu=pt pm_async=off"
}

# --- Firmware tests ---

test_sync_from_directory_skips_existing_files() {
    local work="${TMP_BASE}/fw_dir"
    local src="${work}/src_brcm"
    local root="${work}/kali_root"
    local dest="${root}/lib/firmware/brcm"
    mkdir -p "${src}" "${dest}"

    printf 'new-apple' > "${src}/brcmfmac4364b3-pcie.apple,bali.bin"
    printf 'from-host' > "${src}/existing.bin"
    printf 'original-kali' > "${dest}/existing.bin"

    sync_broadcom_firmware "${src}" "${root}"
    assert_eq "${FW_COPIED}" "1" "copied count"
    assert_eq "${FW_APPLE_TOTAL}" "1" "apple firmware total"
    assert_eq "$(cat "${dest}/existing.bin")" "original-kali" "existing file preserved"
    assert_eq "$(count_apple_firmware "${root}")" "1" "count_apple_firmware"
}

test_sync_from_tar_archive_skips_existing_files() {
    local work="${TMP_BASE}/fw_tar"
    local src="${work}/src_files"
    local root="${work}/kali_root"
    local dest="${root}/lib/firmware/brcm"
    mkdir -p "${src}" "${dest}"

    printf 'bt-fw' > "${src}/brcmbt4377b3-apple,formosa.bin"
    printf 'tar-copy' > "${src}/keep.bin"
    printf 'kali-copy' > "${dest}/keep.bin"

    local archive="${work}/brcm.tar"
    tar -cf "${archive}" -C "${src}" brcmbt4377b3-apple,formosa.bin keep.bin

    sync_broadcom_firmware "${archive}" "${root}"
    assert_eq "${FW_COPIED}" "1" "copied count from tar"
    assert_eq "${FW_APPLE_TOTAL}" "1" "apple total from tar"
    assert_eq "$(cat "${dest}/keep.bin")" "kali-copy" "existing file preserved from tar"
}

# --- Kernel tests ---

test_render_t2_sources_list() {
    local content
    content="$(render_t2_sources_list "testing")"
    assert_contains "${content}" "https://adityagarg8.github.io/t2-ubuntu-repo ./"
    assert_contains "${content}" "https://github.com/AdityaGarg8/t2-ubuntu-repo/releases/download/testing ./"
}

test_find_latest_t2_kernel_uses_version_order() {
    local root="${TMP_BASE}/kver_root"
    mkdir -p \
        "${root}/lib/modules/7.1.5+kali-amd64" \
        "${root}/lib/modules/6.18.2-1-t2-trixie" \
        "${root}/lib/modules/7.4.0-1-t2-forky" \
        "${root}/lib/modules/7.10.0-1-t2-forky"

    local latest
    latest="$(find_latest_t2_kernel "${root}")"
    assert_eq "${latest}" "7.10.0-1-t2-forky" "version-sorted T2 kernel"
}

test_detect_split_t2bce_modules() {
    local root="${TMP_BASE}/bce_split"
    local kdir="${root}/lib/modules/7.4.0-1-t2-forky/kernel/drivers/staging"
    mkdir -p "${kdir}"
    touch "${kdir}/t2bce_core.ko.zst"

    detect_bce_module_family "${root}" "7.4.0-1-t2-forky"
    assert_eq "${BCE_LOAD_MOD}" "t2bce_vhci" "split load mod"
    assert_eq "${BCE_INITRD_MODS[*]}" "${SPLIT_BCE_MODULES[*]}" "split initrd mods"
}

test_detect_legacy_apple_bce_module() {
    local root="${TMP_BASE}/bce_legacy"
    local kdir="${root}/lib/modules/6.18.0-1-t2-trixie/updates"
    mkdir -p "${kdir}"
    touch "${kdir}/apple-bce.ko"

    detect_bce_module_family "${root}" "6.18.0-1-t2-trixie"
    assert_eq "${BCE_LOAD_MOD}" "apple-bce" "legacy load mod"
    assert_eq "${BCE_INITRD_MODS[*]}" "${LEGACY_BCE_MODULES[*]}" "legacy initrd mods"
}

test_detect_missing_bce_fails() {
    local root="${TMP_BASE}/bce_missing"
    mkdir -p "${root}/lib/modules/7.4.0-1-t2-forky"

    if (detect_bce_module_family "${root}" "7.4.0-1-t2-forky" 2>/dev/null); then
        fail "expected detect_bce_module_family to fail when no BCE module is present"
    fi
}

test_merge_initramfs_modules_idempotent() {
    local existing merged merged2 count
    existing=$'# header\nt2bce_dma\n'
    merged="$(printf '%s' "${existing}" | merge_initramfs_modules_content "${SPLIT_BCE_MODULES[@]}")"
    count="$(printf '%s\n' "${merged}" | grep -c '^t2bce_dma$')"
    assert_eq "${count}" "1" "t2bce_dma appears once"
    assert_contains "${merged}" "t2bce_core"
    assert_contains "${merged}" "t2bce_vhci"

    merged2="$(printf '%s\n' "${merged}" | merge_initramfs_modules_content "${SPLIT_BCE_MODULES[@]}")"
    assert_eq "${merged2}" "${merged}" "idempotent initramfs modules merge"
}

# --- Verification and CLI tests ---

_build_mock_kali_root() {
    local root="$1"
    mkdir -p \
        "${root}/etc/modules-load.d" \
        "${root}/etc/default" \
        "${root}/boot" \
        "${root}/lib/modules/7.4.0-1-t2-forky" \
        "${root}/lib/firmware/brcm" \
        "${root}/lib/firmware/amdgpu"

    printf 'ID=kali\nPRETTY_NAME="Kali GNU/Linux Rolling"\n' > "${root}/etc/os-release"
    printf 'kernel' > "${root}/boot/vmlinuz-7.4.0-1-t2-forky"
    printf 'initrd' > "${root}/boot/initrd.img-7.4.0-1-t2-forky"
    printf 't2bce_vhci\n' > "${root}/etc/modules-load.d/t2.conf"
    printf 'fw' > "${root}/lib/firmware/brcm/brcmfmac4364b3-pcie.apple,bali.bin"
    printf 'gpu' > "${root}/lib/firmware/amdgpu/navi14_sos.bin"
    render_refind_linux_conf "1111-2222" "${DEFAULT_BOOT_PARAMS[@]}" > "${root}/boot/refind_linux.conf"
    printf 'GRUB_CMDLINE_LINUX_DEFAULT="quiet intel_iommu=on iommu=pt pm_async=off"\n' > "${root}/etc/default/grub"
}

test_verify_target_root_all_pass() {
    local work="${TMP_BASE}/verify_pass"
    local root="${work}/kali"
    _build_mock_kali_root "${root}"

    local fake_bin="${work}/fake_lsinitramfs"
    cat > "${fake_bin}" <<'EOF'
#!/usr/bin/env bash
printf 'usr/lib/modules/7.4.0-1-t2-forky/kernel/t2bce_core.ko\n'
printf 'usr/lib/firmware/amdgpu/navi14_sos.bin\n'
EOF
    chmod +x "${fake_bin}"

    LSINITRAMFS_CMD="${fake_bin}" verify_target_root "${root}"
    local report
    report="$(format_verification_report)"
    assert_contains "${report}" "[PASS] T2 kernel installed"
    assert_contains "${report}" "[PASS] Initramfs AMD GPU firmware"
    assert_contains "${report}" "Result: 10/10 checks passed"
}

test_cli_version_and_help() {
    local ver help_out
    ver="$("${CLI}" --version)"
    assert_eq "${ver}" "t2-kali ${T2_KALI_VERSION}" "CLI version output"
    help_out="$("${CLI}" --help)"
    assert_contains "${help_out}" "Commands:"
}

test_cli_inspect_and_verify_directory() {
    local work="${TMP_BASE}/cli_dir"
    local root="${work}/kali"
    _build_mock_kali_root "${root}"

    local fake_bin="${work}/fake_lsinitramfs"
    cat > "${fake_bin}" <<'EOF'
#!/usr/bin/env bash
printf 'usr/lib/modules/7.4.0-1-t2-forky/kernel/t2bce_core.ko\n'
printf 'usr/lib/firmware/amdgpu/navi14_sos.bin\n'
EOF
    chmod +x "${fake_bin}"

    local inspect_out verify_out
    inspect_out="$("${CLI}" inspect "${root}")"
    assert_contains "${inspect_out}" "Kali GNU/Linux Rolling"
    assert_contains "${inspect_out}" "Latest T2 kernel: 7.4.0-1-t2-forky"

    verify_out="$(LSINITRAMFS_CMD="${fake_bin}" "${CLI}" verify "${root}")"
    assert_contains "${verify_out}" "Result: 10/10 checks passed"
}

main() {
    run_test test_merge_grub_cmdline_appends_missing_params
    run_test test_merge_grub_cmdline_is_idempotent
    run_test test_merge_grub_cmdline_adds_missing_key
    run_test test_render_refind_linux_conf
    run_test test_sync_from_directory_skips_existing_files
    run_test test_sync_from_tar_archive_skips_existing_files
    run_test test_render_t2_sources_list
    run_test test_find_latest_t2_kernel_uses_version_order
    run_test test_detect_split_t2bce_modules
    run_test test_detect_legacy_apple_bce_module
    run_test test_detect_missing_bce_fails
    run_test test_merge_initramfs_modules_idempotent
    run_test test_verify_target_root_all_pass
    run_test test_cli_version_and_help
    run_test test_cli_inspect_and_verify_directory

    printf '\nSummary: %d/%d tests passed\n' "${TESTS_PASSED}" "${TESTS_RUN}"
    [[ "${TESTS_FAILED}" -eq 0 ]]
}

main "$@"
