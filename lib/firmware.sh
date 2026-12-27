# Broadcom Apple Wi-Fi and Bluetooth firmware synchronization.
# shellcheck shell=bash

FW_COPIED=0
FW_APPLE_TOTAL=0

count_apple_firmware() {
    local target_root="$1"
    local brcm_dir="${target_root}/lib/firmware/brcm"

    if [[ ! -d "${brcm_dir}" ]]; then
        printf '0\n'
        return 0
    fi

    find "${brcm_dir}" -maxdepth 1 \( -type f -o -type l \) -iname '*apple*' | wc -l | tr -d '[:space:]'
}

_copy_dir_skip_existing() {
    local src_dir="$1"
    local dest_dir="$2"
    local copied=0
    local src_path rel dst_path

    while IFS= read -r -d '' src_path; do
        rel="${src_path#"${src_dir}/"}"
        dst_path="${dest_dir}/${rel}"

        if [[ -d "${src_path}" && ! -L "${src_path}" ]]; then
            mkdir -p "${dst_path}"
            continue
        fi

        if [[ -e "${dst_path}" || -L "${dst_path}" ]]; then
            continue
        fi

        mkdir -p "$(dirname "${dst_path}")"
        if [[ -L "${src_path}" ]]; then
            ln -s "$(readlink "${src_path}")" "${dst_path}"
        else
            cp -p "${src_path}" "${dst_path}"
        fi
        copied=$((copied + 1))
    done < <(find "${src_dir}" -mindepth 1 -print0)

    FW_COPIED="${copied}"
}

_validate_tar_paths() {
    local archive="$1"
    local entry

    while IFS= read -r entry; do
        if [[ "${entry}" == /* || "${entry}" == *".."* ]]; then
            die "Unsafe path in firmware archive: ${entry}"
        fi
    done < <(tar -tf "${archive}")
}

sync_broadcom_firmware() {
    local source="$1"
    local target_root="$2"
    local dest_dir="${target_root}/lib/firmware/brcm"

    [[ -e "${source}" ]] || die "Firmware source not found: ${source}"

    if [[ "${DRY_RUN}" -eq 1 ]]; then
        printf '[dry-run] Sync Broadcom firmware from %s -> %s\n' "${source}" "${dest_dir}"
        FW_COPIED=0
        FW_APPLE_TOTAL=0
        return 0
    fi

    mkdir -p "${dest_dir}"
    FW_COPIED=0

    if [[ -d "${source}" ]]; then
        _copy_dir_skip_existing "${source}" "${dest_dir}"
    elif tar -tf "${source}" >/dev/null 2>&1; then
        _validate_tar_paths "${source}"
        local tmp_dir
        tmp_dir="$(mktemp -d)"
        tar -xf "${source}" -C "${tmp_dir}"
        _copy_dir_skip_existing "${tmp_dir}" "${dest_dir}"
        rm -rf "${tmp_dir}"
    else
        die "Unsupported firmware source (expected directory or tar archive): ${source}"
    fi

    FW_APPLE_TOTAL="$(count_apple_firmware "${target_root}")"
}
