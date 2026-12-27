# Command execution, dry-run support, and Linux block-device helpers.
# shellcheck shell=bash

DRY_RUN="${DRY_RUN:-0}"

PART_DEVICE=""
PART_FSTYPE=""
PART_UUID=""
PART_MOUNTPOINT=""

die() {
    printf 'Error: %s\n' "$*" >&2
    exit 1
}

run_cmd() {
    if [[ "${DRY_RUN}" -eq 1 ]]; then
        printf '[dry-run]'
        printf ' %s' "$@"
        printf '\n'
        return 0
    fi
    "$@"
}

run_cmd_allow_fail() {
    if [[ "${DRY_RUN}" -eq 1 ]]; then
        printf '[dry-run]'
        printf ' %s' "$@"
        printf '\n'
        return 0
    fi
    local rc=0
    "$@" || rc=$?
    return "${rc}"
}

run_chroot() {
    local root="$1"
    shift
    run_cmd chroot "${root}" /usr/bin/env DEBIAN_FRONTEND=noninteractive "$@"
}

run_chroot_allow_fail() {
    local root="$1"
    shift
    run_cmd_allow_fail chroot "${root}" /usr/bin/env DEBIAN_FRONTEND=noninteractive "$@"
}

require_root() {
    if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
        die "This operation requires root privileges. Re-run with sudo."
    fi
}

is_mountpoint() {
    local path="$1"
    mountpoint -q "${path}" 2>/dev/null
}

inspect_partition() {
    local device="$1"

    [[ -e "${device}" ]] || die "Device does not exist: ${device}"
    [[ -b "${device}" ]] || die "Not a block device: ${device}"

    local host_root dev_real host_real
    host_root="$(findmnt -no SOURCE / 2>/dev/null || true)"
    if [[ -n "${host_root}" ]]; then
        dev_real="$(readlink -f "${device}")"
        host_real="$(readlink -f "${host_root}")"
        if [[ "${dev_real}" == "${host_real}" ]]; then
            die "Refusing to operate on ${device}: it is the active host root filesystem."
        fi
    fi

    PART_DEVICE="${device}"
    PART_FSTYPE="$(blkid -s TYPE -o value "${device}" 2>/dev/null || true)"
    PART_UUID="$(blkid -s UUID -o value "${device}" 2>/dev/null || true)"
    PART_MOUNTPOINT="$(findmnt -no TARGET "${device}" 2>/dev/null | head -n 1 || true)"
}

read_os_release_field() {
    local root="$1"
    local field="$2"
    local os_release="${root}/etc/os-release"

    [[ -f "${os_release}" ]] || return 0

    awk -F= -v key="${field}" '
        /^[[:space:]]*#/ || /^[[:space:]]*$/ { next }
        {
            k = $1
            gsub(/^[[:space:]]+|[[:space:]]+$/, "", k)
            if (k == key) {
                val = substr($0, index($0, "=") + 1)
                gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
                if ((substr(val, 1, 1) == "\"" && substr(val, length(val), 1) == "\"") ||
                    (substr(val, 1, 1) == "'"'"'" && substr(val, length(val), 1) == "'"'"'")) {
                    val = substr(val, 2, length(val) - 2)
                }
                print val
                exit
            }
        }
    ' "${os_release}"
}
