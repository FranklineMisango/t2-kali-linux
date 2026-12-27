# Offline pre-boot verification for a T2-patched Kali Linux root filesystem.
# shellcheck shell=bash

LSINITRAMFS_CMD="${LSINITRAMFS_CMD:-lsinitramfs}"

VERIFY_NAMES=()
VERIFY_PASSED=()
VERIFY_DETAILS=()

_record_check() {
    VERIFY_NAMES+=("$1")
    VERIFY_PASSED+=("$2")
    VERIFY_DETAILS+=("$3")
}

verify_target_root() {
    local target_root="$1"
    shift
    local required_boot_params=("$@")
    if [[ "${#required_boot_params[@]}" -eq 0 ]]; then
        required_boot_params=("${DEFAULT_BOOT_PARAMS[@]}")
    fi

    VERIFY_NAMES=()
    VERIFY_PASSED=()
    VERIFY_DETAILS=()

    # 1. Kali OS release
    local os_id pretty_name
    os_id="$(read_os_release_field "${target_root}" "ID")"
    pretty_name="$(read_os_release_field "${target_root}" "PRETTY_NAME")"
    if [[ "${os_id,,}" == "kali" ]]; then
        _record_check "Kali OS release" 1 "${pretty_name:-Kali Linux}"
    else
        _record_check "Kali OS release" 0 "${pretty_name:-missing /etc/os-release}"
    fi

    # 2. T2 kernel installed
    local kver
    kver="$(find_latest_t2_kernel "${target_root}")"
    if [[ -n "${kver}" ]]; then
        _record_check "T2 kernel installed" 1 "${kver}"
    else
        _record_check "T2 kernel installed" 0 "no T2 kernel directory found in /lib/modules"
    fi

    # 3. Kernel & initramfs images
    local vmlinuz_path="" initrd_path=""
    if [[ -n "${kver}" ]]; then
        vmlinuz_path="${target_root}/boot/vmlinuz-${kver}"
        initrd_path="${target_root}/boot/initrd.img-${kver}"
    fi
    if [[ -n "${kver}" && -f "${vmlinuz_path}" && -f "${initrd_path}" ]]; then
        _record_check "Kernel & initramfs images" 1 "vmlinuz-${kver}, initrd.img-${kver}"
    else
        _record_check "Kernel & initramfs images" 0 "missing vmlinuz or initrd.img for T2 kernel"
    fi

    # 4. T2 modules-load config
    local t2_conf="${target_root}/etc/modules-load.d/t2.conf"
    local t2_conf_text=""
    if [[ -f "${t2_conf}" ]]; then
        t2_conf_text="$(tr -d '\r' < "${t2_conf}" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' | tr '\n' ' ' | sed -e 's/[[:space:]]*$//')"
    fi
    if [[ -n "${t2_conf_text}" ]]; then
        _record_check "T2 modules-load config" 1 "${t2_conf_text}"
    else
        _record_check "T2 modules-load config" 0 "missing /etc/modules-load.d/t2.conf"
    fi

    # 5. Broadcom Apple firmware
    local apple_fw_count
    apple_fw_count="$(count_apple_firmware "${target_root}")"
    if [[ "${apple_fw_count}" -gt 0 ]]; then
        _record_check "Broadcom Apple firmware" 1 "${apple_fw_count} Apple firmware files in /lib/firmware/brcm"
    else
        _record_check "Broadcom Apple firmware" 0 "0 Apple firmware files in /lib/firmware/brcm"
    fi

    # 6. AMD GPU firmware
    local amd_fw_dir="${target_root}/lib/firmware/amdgpu"
    local amd_fw_count=0
    if [[ -d "${amd_fw_dir}" ]]; then
        amd_fw_count="$(find "${amd_fw_dir}" -mindepth 1 -maxdepth 1 | wc -l | tr -d '[:space:]')"
    fi
    if [[ "${amd_fw_count}" -gt 0 ]]; then
        _record_check "AMD GPU firmware" 1 "${amd_fw_count} files in /lib/firmware/amdgpu"
    else
        _record_check "AMD GPU firmware" 0 "0 files in /lib/firmware/amdgpu"
    fi

    # 7 & 8. Initramfs inspection (if lsinitramfs is available)
    if [[ -n "${initrd_path}" && -f "${initrd_path}" ]] && command -v "${LSINITRAMFS_CMD}" >/dev/null 2>&1; then
        local initrd_listing=""
        if initrd_listing="$("${LSINITRAMFS_CMD}" "${initrd_path}" 2>/dev/null)"; then
            if grep -qE 't2bce|apple-bce|apple_bce' <<< "${initrd_listing}"; then
                _record_check "Initramfs T2 BCE module" 1 "present in initrd"
            else
                _record_check "Initramfs T2 BCE module" 0 "not found in initrd"
            fi

            if grep -q 'firmware/amdgpu/' <<< "${initrd_listing}"; then
                _record_check "Initramfs AMD GPU firmware" 1 "present in initrd"
            else
                _record_check "Initramfs AMD GPU firmware" 0 "not found in initrd"
            fi
        fi
    fi

    # 9. rEFInd boot parameters
    local refind_conf="${target_root}/boot/refind_linux.conf"
    local refind_ok=0 param
    if [[ -f "${refind_conf}" ]]; then
        refind_ok=1
        for param in "${required_boot_params[@]}"; do
            if ! grep -qF -- "${param}" "${refind_conf}"; then
                refind_ok=0
                break
            fi
        done
    fi
    if [[ "${refind_ok}" -eq 1 ]]; then
        _record_check "rEFInd boot parameters" 1 "/boot/refind_linux.conf valid"
    else
        _record_check "rEFInd boot parameters" 0 "missing or incomplete /boot/refind_linux.conf"
    fi

    # 10. GRUB boot parameters
    local grub_conf="${target_root}/etc/default/grub"
    local grub_ok=0
    if [[ -f "${grub_conf}" ]]; then
        grub_ok=1
        for param in "${required_boot_params[@]}"; do
            if ! grep -qF -- "${param}" "${grub_conf}"; then
                grub_ok=0
                break
            fi
        done
    fi
    if [[ "${grub_ok}" -eq 1 ]]; then
        _record_check "GRUB boot parameters" 1 "/etc/default/grub valid"
    else
        _record_check "GRUB boot parameters" 0 "missing or incomplete T2 params in /etc/default/grub"
    fi

    local i
    for i in "${VERIFY_PASSED[@]}"; do
        if [[ "${i}" -ne 1 ]]; then
            return 1
        fi
    done
    return 0
}

format_verification_report() {
    local total="${#VERIFY_NAMES[@]}"
    local passed=0
    local i status

    printf 'Verification Report:\n'
    printf '%s\n' '------------------------------------------------------------------------'
    for (( i=0; i < total; i++ )); do
        if [[ "${VERIFY_PASSED[i]}" -eq 1 ]]; then
            status="PASS"
            passed=$((passed + 1))
        else
            status="FAIL"
        fi
        printf '[%s] %-28s %s\n' "${status}" "${VERIFY_NAMES[i]}" "${VERIFY_DETAILS[i]}"
    done
    printf '%s\n' '------------------------------------------------------------------------'
    printf 'Result: %d/%d checks passed\n' "${passed}" "${total}"
}
