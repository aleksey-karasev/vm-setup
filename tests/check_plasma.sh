#!/usr/bin/env bash
# Check the full desktop profile without starting a graphical login.
set -euo pipefail

for tool in plasmashell dolphin konsole; do
  command -v "$tool"
done
if [ -e /etc/arch-release ]; then
  systemctl is-enabled plasmalogin.service
else
  systemctl is-enabled sddm.service
  test -x /usr/bin/X
fi

export QT_QPA_PLATFORM=offscreen LC_ALL=C.UTF-8
plasma-apply-colorscheme --list-schemes | grep -F VmSetupDracula
reader=kreadconfig6
if ! command -v "$reader" >/dev/null; then
  reader=kreadconfig5
fi
test "$("$reader" --file kdeglobals --group General --key ColorScheme)" = VmSetupDracula
test "$("$reader" --file kdeglobals --group Colors:Window --key BackgroundNormal)" = 40,42,54
test "$("$reader" --file kdeglobals --group General --key TerminalService)" = kitty.desktop
test "$("$reader" --file kdeglobals --group General --key fixed | cut -d, -f1)" = "JetBrainsMono Nerd Font"
# Starship uses the fairy emoji for Pixi environments.
test -n "$(fc-list 'Noto Color Emoji:charset=1f9da' family)"
test "$("$reader" --file kwinrc --group Desktops --key Number)" = 4
echo "Plasma, Dracula colors and desktop preferences passed."
