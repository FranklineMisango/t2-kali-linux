# T2 APT repository setup, kernel/package install, and initramfs module config.
# shellcheck shell=bash

SKIPPED_PACKAGES=()
BCE_LOAD_MOD=""
BCE_INITRD_MODS=()
DETECTED_T2_KERNEL=""

render_t2_sources_list() {
    local codename="$1"
    printf 'deb [signed-by=%s] %s ./\n' "${TARGET_T2_KEY_PATH}" "${T2_REPO_BASE_URL}"
    printf 'deb [signed-by=%s] %s/%s ./\n' "${TARGET_T2_KEY_PATH}" "${T2_REPO_RELEASES_URL}" "${codename}"
}

configure_t2_apt_repo() {
    local target_root="$1"
    local codename="$2"
    local host_key_path="$3"

    local dest_key="${target_root}${TARGET_T2_KEY_PATH}"
    local dest_list="${target_root}${TARGET_T2_LIST_PATH}"

    if [[ "${DRY_RUN}" -eq 1 ]]; then
        printf '[dry-run] Install T2 GPG key -> %s\n' "${dest_key}"
        printf '[dry-run] Write T2 APT sources (%s) -> %s\n' "${codename}" "${dest_list}"
        return 0
    fi

    mkdir -p "$(dirname "${dest_key}")" "$(dirname "${dest_list}")"

    if [[ -f "${host_key_path}" ]]; then
        cp -p "${host_key_path}" "${dest_key}"
    else
        curl -fsSL "${T2_REPO_KEY_URL}" | gpg --dearmor --yes -o "${dest_key}"
    fi

    render_t2_sources_list "${codename}" > "${dest_list}"
}

install_t2_packages() {
    local target_root="$1"
    local install_gpu_fw="${2:-1}"
    local install_t2_helpers="${3:-1}"

    SKIPPED_PACKAGES=()

    run_chroot "${target_root}" apt-get update
    run_chroot "${target_root}" apt-get install -y linux-t2

    local optional_packages=()
    if [[ "${install_gpu_fw}" -eq 1 ]]; then
        optional_packages+=("${GPU_FIRMWARE_PACKAGES[@]}")
    fi
    if [[ "${install_t2_helpers}" -eq 1 ]]; then
        optional_packages+=("${T2_HELPER_PACKAGES[@]}")
    fi

    local pkg
    for pkg in "${optional_packages[@]}"; do
        if [[ "${DRY_RUN}" -eq 1 ]]; then
            run_chroot "${target_root}" apt-cache show "${pkg}"
            run_chroot "${target_root}" apt-get install -y "${pkg}"
            continue
        fi

        if ! run_chroot_allow_fail "${target_root}" apt-cache show "${pkg}" >/dev/null 2>&1; then
            SKIPPED_PACKAGES+=("${pkg}")
            continue
        fi
        if ! run_chroot_allow_fail "${target_root}" apt-get install -y "${pkg}"; then
            SKIPPED_PACKAGES+=("${pkg}")
        fi
    done
}

find_latest_t2_kernel() {
    local target_root="$1"
    local modules_dir="${target_root}/lib/modules"

    if [[ ! -d "${modules_dir}" ]]; then
        return 0
    fi

    find "${modules_dir}" -mindepth 1 -maxdepth 1 -type d -iname '*t2*' -printf '%f\n' \
        | sort -V \
        | tail -n 1
}

detect_bce_module_family() {
    local target_root="$1"
    local kver="$2"
    local kdir="${target_root}/lib/modules/${kver}"

    [[ -d "${kdir}" ]] || die "Kernel modules directory not found: ${kdir}"

    if [[ -n "$(find "${kdir}" -name 't2bce_core.ko*' -print -quit)" ]]; then
        BCE_LOAD_MOD="t2bce_vhci"
        BCE_INITRD_MODS=("${SPLIT_BCE_MODULES[@]}")
        return 0
    fi

    if [[ -n "$(find "${kdir}" \( -name 'apple-bce.ko*' -o -name 'apple_bce.ko*' \) -print -quit)" ]]; then
        BCE_LOAD_MOD="apple-bce"
        BCE_INITRD_MODS=("${LEGACY_BCE_MODULES[@]}")
        return 0
    fi

    die "Neither t2bce_core nor apple-bce kernel module found in ${kdir}."
}

merge_initramfs_modules_content() {
    local existing=""
    if ! IFS= read -r -d '' existing; then
        :
    fi

    local mod line trimmed
    local additions=()
    for mod in "$@"; do
        local found=0
        while IFS= read -r line; do
            trimmed="${line#"${line%%[![:space:]]*}"}"
            trimmed="${trimmed%"${trimmed##*[![:space:]]}"}"
            [[ -z "${trimmed}" || "${trimmed}" == \#* ]] && continue
            if [[ "${trimmed}" == "${mod}" ]]; then
                found=1
                break
            fi
        done <<< "${existing}"
        if [[ "${found}" -eq 0 ]]; then
            additions+=("${mod}")
        fi
    done

    if [[ "${#additions[@]}" -eq 0 ]]; then
        if [[ -z "${existing}" ]]; then
            return 0
        fi
        printf '%s' "${existing}"
        [[ "${existing}" == *$'\n' ]] || printf '\n'
        return 0
    fi

    if [[ -n "${existing}" ]]; then
        printf '%s' "${existing}"
        [[ "${existing}" == *$'\n' ]] || printf '\n'
        # Add a separating blank line if the last line wasn't blank
        local last_line
        last_line="$(printf '%s\n' "${existing}" | tail -n 1)"
        if [[ -n "${last_line//[[:space:]]/}" ]]; then
            printf '\n'
        fi
    fi

    for mod in "${additions[@]}"; do
        printf '%s\n' "${mod}"
    done
}

configure_t2_modules_and_initramfs() {
    local target_root="$1"

    if [[ "${DRY_RUN}" -eq 1 ]]; then
        printf '[dry-run] Detect T2 kernel in /lib/modules and configure t2bce/apple-bce modules\n'
        printf '[dry-run] chroot update-initramfs -u -k <latest-t2-kernel>\n'
        DETECTED_T2_KERNEL="<dry-run>"
        BCE_LOAD_MOD="t2bce_vhci"
        BCE_INITRD_MODS=("${SPLIT_BCE_MODULES[@]}")
        return 0
    fi

    DETECTED_T2_KERNEL="$(find_latest_t2_kernel "${target_root}")"
    [[ -n "${DETECTED_T2_KERNEL}" ]] || die "No T2 kernel found in target /lib/modules after installation."

    detect_bce_module_family "${target_root}" "${DETECTED_T2_KERNEL}"

    local modules_load_conf="${target_root}/etc/modules-load.d/t2.conf"
    mkdir -p "$(dirname "${modules_load_conf}")"
    printf '%s\n' "${BCE_LOAD_MOD}" > "${modules_load_conf}"

    local initrd_file="${target_root}/etc/initramfs-tools/modules"
    mkdir -p "$(dirname "${initrd_file}")"
    local updated
    if [[ -f "${initrd_file}" ]]; then
        updated="$(merge_initramfs_modules_content "${BCE_INITRD_MODS[@]}" < "${initrd_file}")"
    else
        updated="$(merge_initramfs_modules_content "${BCE_INITRD_MODS[@]}" < /dev/null)"
    fi
    printf '%s\n' "${updated}" > "${initrd_file}"

    run_chroot "${target_root}" update-initramfs -u -k "${DETECTED_T2_KERNEL}"
}
