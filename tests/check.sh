#!/usr/bin/env bash

set -euo pipefail

texlive=true
nvidia=false
for arg in "$@"; do
  case "$arg" in
    --no-texlive) texlive=false ;;
    --nvidia) nvidia=true ;;
  esac
done

check() {
  echo "+ $*"
  "$@" >/dev/null
}

for py in 3.9 3.10 3.11 3.12 3.13 3.14; do
  check "python$py" --version
done

for tool in ruff ty pytest cookiecutter pre-commit crewai llmfit mlflow httpx2 hf \
            ipython marimo mkdocs whisper rip taplo yt-dlp markitdown; do
  check "$tool" --help
done
check jupyter lab --version

for tool in uv pnpm node rtk rclone duckdb lazydocker lazygit starship gh docker rg fd bat duf \
            eza fzf zoxide jq tree hyperfine sqlite3 psql wget rsync gcc make cmake pkg-config \
            inkscape pandoc procs dust btop chromium; do
  check "$tool" --version
done
check ffmpeg -version
check dot -V
check tmux -V
check 7z i
check zip -v
check git lfs version
check git config --global --get filter.lfs.process
check docker compose version
check systemctl is-active docker
PATH=/usr/bin:/bin bash "$(dirname "$0")/check_language_tools.sh"
bash "$(dirname "$0")/check_cli_tools.sh"
bash "$(dirname "$0")/check_terminal.sh"
bash "$(dirname "$0")/check_restic.sh"
if [ -e /etc/arch-release ]; then
  check pacman -Q drawio-desktop
  check test -f /usr/share/bash-completion/bash_completion
elif grep -qx 'ID=debian' /etc/os-release; then
  check dpkg-query -W draw.io btop procs chromium
  check test -x /usr/bin/drawio
  check test "$(command -v dust)" = "$HOME/.local/bin/dust"
  check test "$(command -v btop)" = /usr/bin/btop
  check test "$(command -v procs)" = /usr/bin/procs
  check grep -Fx 'color_theme = "dracula"' "${XDG_CONFIG_HOME:-$HOME/.config}/btop/btop.conf"
else
  check snap list drawio
fi

if $texlive; then
  check pdflatex --version
fi

if $nvidia; then
  check nvcc --version
  check nvidia-ctk --version
  check nvtop --version
  check grep nvidia-container-runtime /etc/docker/daemon.json
fi

check diff "$(dirname "$0")/../files/starship.toml" ~/.config/starship.toml

check bash -ic 'declare -F starship_precmd'
echo "+ starship prompt (no warnings)"
starship_warnings="$(cd && starship prompt 2>&1 >/dev/null)"
[ -z "$starship_warnings" ] || { echo "$starship_warnings"; exit 1; }
check bash -ic '[ "$HISTSIZE" = 100000 ] && shopt -q histappend'
echo "+ bash keeps a history file longer than 2000 lines"
history_file="$(mktemp)"
seq 3000 >"$history_file"
HISTFILE="$history_file" bash -ic true 2>/dev/null
[ "$(wc -l <"$history_file")" = 3000 ]
check bash -ic 'declare -F __fzf_history__'
check bash -ic 'declare -F z && declare -F zi'
check bash -ic 'declare -F _direnv_hook'
for family in 'JetBrains Mono' 'JetBrainsMono Nerd Font'; do
  echo "+ fc-list '$family' family"
  test -n "$(fc-list "$family" family)"
done
echo "All checks passed."
