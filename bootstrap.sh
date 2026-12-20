#!/usr/bin/env bash

set -euo pipefail

REPO="${VM_SETUP_REPO:-https://github.com/aleksey-karasev/vm-setup.git}"
REF="${VM_SETUP_REF:-main}"
CHECKOUT="${VM_SETUP_DIR:-$HOME/.local/share/vm-setup}"
MACHINE_VARS="$HOME/.config/vm-setup/vars.yml"

remember() {
  mkdir -p "$(dirname "$MACHINE_VARS")"
  touch "$MACHINE_VARS"
  if grep -q "^$1:" "$MACHINE_VARS"; then
    sed -i "s/^$1:.*/$1: $2/" "$MACHINE_VARS"
  else
    [ -z "$(tail -c1 "$MACHINE_VARS")" ] || echo >>"$MACHINE_VARS"
    echo "$1: $2" >>"$MACHINE_VARS"
  fi
}

main() {
  local pull_args=() sudo=() apt_packages=() arg
  local ID=""
  if [ -r /etc/os-release ]; then
    # shellcheck source=/dev/null
    . /etc/os-release
  fi
  case "$ID" in
    ubuntu|debian|arch) ;;
    *)
      echo "Only Ubuntu, Debian and Arch Linux are supported." >&2
      return 1
      ;;
  esac

  if [[ ${1:-} == doctor ]]; then
    if [ "$#" -eq 2 ] && [[ $2 == -h || $2 == --help ]]; then
      echo "vm-setup doctor checks the local installation without making changes."
      return 0
    fi
    if [ "$#" -gt 1 ]; then
      echo "vm-setup doctor takes no arguments." >&2
      return 2
    fi

    # Follow the installed symlink. A piped bootstrap has no source path.
    local doctor="$CHECKOUT/doctor.py" bootstrap
    if [[ -z ${VM_SETUP_DIR:-} && -n ${BASH_SOURCE[0]:-} ]]; then
      bootstrap="$(realpath "${BASH_SOURCE[0]}")"
      doctor="${bootstrap%/*}/doctor.py"
    fi
    if [[ ! -r $doctor || ! -x /usr/bin/python3 ]]; then
      echo "vm-setup doctor needs a local vm-setup checkout and system Python 3. Run vm-setup first." >&2
      return 1
    fi
    exec /usr/bin/python3 -B "$doctor" "$ID" "$MACHINE_VARS"
  fi

  for arg in "$@"; do
    case "$arg" in
      --nvidia) remember nvidia_enabled true ;;
      --no-nvidia) remember nvidia_enabled false ;;
      --plasma) remember plasma_enabled true ;;
      --no-plasma) remember plasma_enabled false ;;
      *) pull_args+=("$arg") ;;
    esac
  done

  if [ "$(id -u)" -ne 0 ]; then
    sudo=(sudo)
    if ! sudo -k -n true 2>/dev/null; then
      pull_args+=(--ask-become-pass)
      # Ubuntu's Ansible package can need sudo.ws to recognize the password prompt.
      if [ "$ID" = ubuntu ] && [ ! -x /usr/bin/sudo.ws ] \
        && [[ "$(sudo --version 2>/dev/null)" == "sudo-rs "* ]]; then
        apt_packages+=(sudo)
      fi
    fi
  fi

  if ! command -v ansible-pull >/dev/null || ! command -v git >/dev/null; then
    if [ "$ID" = arch ]; then
      "${sudo[@]}" pacman -Syu --needed --noconfirm ansible-core git curl ca-certificates
    else
      apt_packages+=(ansible-core git curl ca-certificates)
    fi
  fi

  if [ "${#apt_packages[@]}" -ne 0 ]; then
    "${sudo[@]}" apt-get update
    "${sudo[@]}" env DEBIAN_FRONTEND=noninteractive \
      apt-get install -y "${apt_packages[@]}"
  fi

  ANSIBLE_HOST_PATTERN_MISMATCH=ignore \
    ansible-pull --full --url "$REPO" --checkout "$REF" --directory "$CHECKOUT" "${pull_args[@]}" local.yml

  echo "Done. Log out and back in to pick up PATH and group changes."
}

main "$@"
