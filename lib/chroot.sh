# Managed mount, bind-mount, temporary DNS, and cleanup lifecycle.
# shellcheck shell=bash

CHROOT_MOUNT_POINT=""
CHROOT_MOUNTED_ROOT=0
CHROOT_MOUNTED_SUBS=()
CHROOT_RESOLV_BACKUP=""
CHROOT_READ_ONLY=0

chroot_open() {
    local device="$1"
    local mount_point="$2"
    local read_only="${3:-0}"
    local prepare_chroot="${4:-1}"

    CHROOT_MOUNT_POINT="${mount_point}"
    CHROOT_MOUNTED_ROOT=0
    CHROOT_MOUNTED_SUBS=()
    CHROOT_RESOLV_BACKUP=""
    CHROOT_READ_ONLY="${read_only}"

    trap chroot_close EXIT INT TERM

    if [[ -n "${PART_MOUNTPOINT}" && "${read_only}" -eq 0 ]]; then
        printf '[*] Unmounting %s from %s...\n' "${device}" "${PART_MOUNTPOINT}"
        run_cmd umount "${device}"
    fi

    if [[ "${read_only}" -eq 1 && -n "${PART_MOUNTPOINT}" ]]; then
        CHROOT_MOUNT_POINT="${PART_MOUNTPOINT}"
        return 0
    fi

    if [[ "${DRY_RUN}" -eq 0 ]]; then
        mkdir -p "${CHROOT_MOUNT_POINT}"
    fi

    if [[ "${read_only}" -eq 1 ]]; then
        run_cmd mount -o ro "${device}" "${CHROOT_MOUNT_POINT}"
    else
        run_cmd mount "${device}" "${CHROOT_MOUNT_POINT}"
    fi
    CHROOT_MOUNTED_ROOT=1

    if [[ "${DRY_RUN}" -eq 0 ]]; then
        local os_id
        os_id="$(read_os_release_field "${CHROOT_MOUNT_POINT}" "ID")"
        if [[ "${os_id,,}" != "kali" ]]; then
            chroot_close
            die "${device} does not look like a Kali Linux root (found ID='${os_id:-unknown}')."
        fi
    fi

    if [[ "${prepare_chroot}" -eq 1 && "${read_only}" -eq 0 ]]; then
        _chroot_setup_env
    fi
}

_chroot_setup_env() {
    local sub

    sub="${CHROOT_MOUNT_POINT}/dev"
    run_cmd mount --bind /dev "${sub}"
    CHROOT_MOUNTED_SUBS+=("${sub}")

    sub="${CHROOT_MOUNT_POINT}/dev/pts"
    run_cmd mount --bind /dev/pts "${sub}"
    CHROOT_MOUNTED_SUBS+=("${sub}")

    sub="${CHROOT_MOUNT_POINT}/proc"
    run_cmd mount -t proc proc "${sub}"
    CHROOT_MOUNTED_SUBS+=("${sub}")

    sub="${CHROOT_MOUNT_POINT}/sys"
    run_cmd mount -t sysfs sysfs "${sub}"
    CHROOT_MOUNTED_SUBS+=("${sub}")

    local resolv="${CHROOT_MOUNT_POINT}/etc/resolv.conf"
    if [[ "${DRY_RUN}" -eq 1 ]]; then
        printf '[dry-run] Configure temporary DNS in %s\n' "${resolv}"
        return 0
    fi

    if [[ -e "${resolv}" || -L "${resolv}" ]]; then
        CHROOT_RESOLV_BACKUP="${CHROOT_MOUNT_POINT}/etc/resolv.conf.t2bak.$$"
        mv "${resolv}" "${CHROOT_RESOLV_BACKUP}"
    fi

    if [[ -e /etc/resolv.conf ]]; then
        cp -L /etc/resolv.conf "${resolv}"
    else
        printf 'nameserver 1.1.1.1\nnameserver 8.8.8.8\n' > "${resolv}"
    fi
}

chroot_close() {
    if [[ -n "${CHROOT_RESOLV_BACKUP}" && -e "${CHROOT_RESOLV_BACKUP}" && "${DRY_RUN}" -eq 0 ]]; then
        local resolv="${CHROOT_MOUNT_POINT}/etc/resolv.conf"
        rm -f "${resolv}"
        mv "${CHROOT_RESOLV_BACKUP}" "${resolv}"
        CHROOT_RESOLV_BACKUP=""
    fi

    local idx sub
    for (( idx=${#CHROOT_MOUNTED_SUBS[@]} - 1; idx >= 0; idx-- )); do
        sub="${CHROOT_MOUNTED_SUBS[idx]}"
        if [[ "${DRY_RUN}" -eq 1 ]] || is_mountpoint "${sub}"; then
            run_cmd_allow_fail umount -lf "${sub}" || true
        fi
    done
    CHROOT_MOUNTED_SUBS=()

    if [[ "${CHROOT_MOUNTED_ROOT}" -eq 1 ]]; then
        if [[ "${CHROOT_READ_ONLY}" -eq 0 ]]; then
            run_cmd_allow_fail sync || true
        fi
        if [[ "${DRY_RUN}" -eq 1 ]] || is_mountpoint "${CHROOT_MOUNT_POINT}"; then
            run_cmd_allow_fail umount "${CHROOT_MOUNT_POINT}" || true
        fi
        CHROOT_MOUNTED_ROOT=0
    fi
}
