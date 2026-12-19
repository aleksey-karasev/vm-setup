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

To include NVIDIA support on the first run, replace the final `bash` with
`bash -s -- --nvidia`.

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
