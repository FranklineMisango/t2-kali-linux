# GRUB and rEFInd bootloader configuration for Apple T2 Macs.
# shellcheck shell=bash

merge_grub_cmdline_content() {
    local params_str="$*"

    awk -v req="${params_str}" '
        BEGIN {
            nreq = split(req, req_arr, /[[:space:]]+/)
            found = 0
        }
        /^GRUB_CMDLINE_LINUX_DEFAULT="[^"]*"/ {
            found = 1
            line = $0
            first_q = index(line, "\"")
            rest = substr(line, first_q + 1)
            second_q = index(rest, "\"")
            existing = substr(rest, 1, second_q - 1)
            trailing = substr(rest, second_q + 1)

            ntok = split(existing, tok_arr, /[[:space:]]+/)
            delete seen
            out = ""
            for (i = 1; i <= ntok; i++) {
                if (tok_arr[i] != "") {
                    seen[tok_arr[i]] = 1
                    out = (out == "" ? tok_arr[i] : out " " tok_arr[i])
                }
            }
            for (i = 1; i <= nreq; i++) {
                if (req_arr[i] != "" && !(req_arr[i] in seen)) {
                    seen[req_arr[i]] = 1
                    out = (out == "" ? req_arr[i] : out " " req_arr[i])
                }
            }
            printf "GRUB_CMDLINE_LINUX_DEFAULT=\"%s\"%s\n", out, trailing
            next
        }
        { print }
        END {
            if (!found) {
                printf "GRUB_CMDLINE_LINUX_DEFAULT=\"%s\"\n", req
            }
        }
    '
}

render_refind_linux_conf() {
    local root_uuid="$1"
    shift
    local params_str="$*"
    local extra=""
    if [[ -n "${params_str}" ]]; then
        extra=" ${params_str}"
    fi

    printf '"Boot Kali T2"          "root=UUID=%s ro quiet%s"\n' "${root_uuid}" "${extra}"
    printf '"Boot Kali T2 verbose"  "root=UUID=%s ro%s"\n' "${root_uuid}" "${extra}"
    printf '"Boot Kali T2 single"   "root=UUID=%s ro single%s"\n' "${root_uuid}" "${extra}"
}

configure_bootloaders() {
    local target_root="$1"
    local root_uuid="$2"
    shift 2
    local boot_params=("$@")

    local grub_ok=1
    local grub_file="${target_root}/etc/default/grub"
    local refind_file="${target_root}/boot/refind_linux.conf"

    if [[ "${DRY_RUN}" -eq 1 ]]; then
        printf '[dry-run] Update %s with: %s\n' "${grub_file}" "${boot_params[*]}"
        printf '[dry-run] chroot update-grub\n'
        printf '[dry-run] Write %s for UUID=%s\n' "${refind_file}" "${root_uuid}"
        return 0
    fi

    if [[ -f "${grub_file}" ]]; then
        local tmp_grub
        tmp_grub="$(mktemp)"
        merge_grub_cmdline_content "${boot_params[@]}" < "${grub_file}" > "${tmp_grub}"
        mv "${tmp_grub}" "${grub_file}"
        if ! run_chroot_allow_fail "${target_root}" update-grub; then
            grub_ok=0
        fi
    fi

    mkdir -p "$(dirname "${refind_file}")"
    render_refind_linux_conf "${root_uuid}" "${boot_params[@]}" > "${refind_file}"

    [[ "${grub_ok}" -eq 1 ]]
}
