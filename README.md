# vm-setup

Set up a development machine with Docker, Python and uv, Node.js and pnpm,
Go, Rust, Fish, Kitty and CLI tools. Ansible runs locally on Ubuntu 24.04 or
26.04, Debian 13 and Arch Linux, including under WSL2.

## Install

Run as your regular user with sudo access. The default setup also upgrades
system packages.

Ubuntu uses Snap and needs x86_64 for the full install because of draw.io.
On Ubuntu under WSL2, set `systemd=true` under `[boot]` in `/etc/wsl.conf`.

```bash
curl -fsSL https://raw.githubusercontent.com/aleksey-karasev/vm-setup/main/bootstrap.sh | bash
```

To include KDE Plasma or NVIDIA support on the first run, replace the final
`bash` with `bash -s -- --plasma` or `bash -s -- --nvidia`. You can combine
both flags.

The script installs Git and Ansible if needed, checks out the repo in
`~/.local/share/vm-setup` and applies [local.yml](local.yml). Log out and
back in to pick up `PATH` changes and Docker group membership.

## Check and update

```bash
vm-setup doctor                 # report missing commands and check Docker
vm-setup                        # pull the latest setup and upgrade
vm-setup --tags uv,duckdb       # run selected components
vm-setup --skip-tags fonts      # skip a component
vm-setup -e upgrade=false       # install missing tools and keep existing versions
```

`doctor` checks your `PATH` and, on systemd machines, Docker's status.
It runs without sudo or downloads and exits with status 1 on failure.
It uses saved settings, so it may flag tools skipped with one-time arguments.
See [local.yml](local.yml) for all tags.

## Configure a machine

Override [package lists and defaults](vars/main.yml) in
`~/.config/vm-setup/vars.yml`. For example, skip TeX Live and add a font.

```yaml
apt_packages_exclude: [texlive-full]
pacman_packages_exclude: [texlive-meta, texlive-lang]
nerd_fonts: [JetBrainsMono, FiraCode]
```

Run `vm-setup --nvidia` to install the NVIDIA driver, CUDA, the container
toolkit and nvtop. Reboot after a driver change. WSL2 uses the Windows
driver. Both `--nvidia` and `--no-nvidia` save your choice for future runs.
Disabling NVIDIA leaves installed packages in place.

### KDE Plasma

Plasma is optional and skipped on WSL. Both flags save your choice.

```bash
vm-setup --plasma                 # Include Plasma in the full setup
vm-setup --plasma --tags plasma   # Add Plasma separately
vm-setup --tags plasma-config     # Reapply preferences once enabled
vm-setup --no-plasma              # Stop managing Plasma and keep the installation
```

Select Plasma at your next login. If there is no configured login manager,
the playbook sets one up for the next boot. It leaves existing login managers,
panels, shortcuts and monitor layouts alone.

Plasma includes Noto Color Emoji and uses Dracula colors, Breeze widgets,
double-click activation, four virtual desktops and an empty session at login.
The full setup also sets Kitty as the default terminal and JetBrainsMono
Nerd Font as the fixed-width font. It skips either preference if you exclude
the tool or it is missing.

The full setup maps Starship icons in Kitty to JetBrainsMono Nerd Font Mono
when available. Your text font and custom icon mappings take precedence.
Running only `--tags plasma` leaves Kitty's configuration alone.

Set `plasma_customize: false` in `~/.config/vm-setup/vars.yml` to install
Plasma without managing your preferences. To change individual defaults,
use settings such as `plasma_virtual_desktops: 2` or `plasma_color_scheme: BreezeDark`.
