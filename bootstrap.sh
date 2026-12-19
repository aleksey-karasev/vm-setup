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

  for arg in "$@"; do
    case "$arg" in
      --nvidia) remember nvidia_enabled true ;;
      --no-nvidia) remember nvidia_enabled false ;;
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
