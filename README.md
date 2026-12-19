# vm-setup

One command sets up a development environment on Ubuntu, Debian or Arch Linux.
Run it again to upgrade installed packages and tools. Ansible runs on the
machine itself through `ansible-pull`, so there is no control node.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/aleksey-karasev/vm-setup/main/bootstrap.sh | bash
```

Add `--nvidia` for the NVIDIA driver, CUDA toolkit and container toolkit:

```bash
curl -fsSL https://raw.githubusercontent.com/aleksey-karasev/vm-setup/main/bootstrap.sh | bash -s -- --nvidia
```

The script installs `ansible-core` and `git`, clones this repo to
`~/.local/share/vm-setup` and applies `local.yml`, asking for the sudo password
if one is needed. Log out and back in afterwards to get the new `PATH` and the
`docker` group. Without curl, `wget -qO-` does the same.

## Check the installation

```bash
vm-setup doctor
```

Doctor looks for installed commands on your `PATH` and checks whether Docker
is active on systems running systemd. It lists missing commands by group
and exits with status 1 if any check fails. It uses the system Python and
PyYAML installed with `ansible-core` and runs without sudo or downloads.

The checks use the full setup for your distribution with overrides from
`~/.config/vm-setup/vars.yml`, including package exclusions and the saved
NVIDIA setting. Doctor cannot see one-time `--tags`, `--skip-tags` or `-e`
arguments from previous runs, so it may report tools you chose to skip.

## Update

```bash
vm-setup
```

Pulls the repo and applies it again, upgrading system packages, tools and
Ubuntu snaps. Arguments go to `ansible-pull`.

```bash
vm-setup --tags uv,duckdb        # only some components
vm-setup --tags apt,drawio,dust  # update Debian packages, draw.io and Dust
vm-setup --skip-tags apt,snap    # skip Ubuntu package lists
vm-setup --skip-tags pacman      # skip the package list on Arch
vm-setup -e upgrade=false        # install what is missing, upgrade nothing
```

Global npm packages are updated with `pnpm -g update` after pnpm and Node.js
are available. This follows each package's declared version range (it does not
force major upgrades with `--latest`) and is skipped with `upgrade=false`.
The task enumerates global package names at depth 0, then compares each package's
JSON dependency tree before and after the update, so an unchanged second run
reports `changed=0`. Deep listing always selects one package because pnpm does
not support a merged transitive tree across isolated global installations. Nonzero update/list exit codes still
fail the play; failures are not treated as successful no-ops.

## What is installed

| Tag | Installs | Source |
| --- | --- | --- |
| `apt` | Fish, Kitty, ffmpeg, inkscape, pandoc, texlive-full, graphviz, ripgrep, duf, Fastfetch, fd, bat, eza, fzf, zoxide, direnv, jq, tree, hyperfine, tmux, micro, sqlite3, SSH client, dig, lsof, iptables, mtr, ufw, Fail2Ban, netstat, psql, git-lfs, git-delta, ShellCheck, shfmt, just, 7zip, wget, rsync, restic, zip, build-essential, Go, rustc, Cargo, cmake, pkg-config | apt |
| `apt` (Debian only) | btop, procs, chromium | Debian repositories |
| `drawio` (Debian only) | draw.io Desktop | official GitHub `.deb` installed with apt |
| `dust` (Debian only) | Dust | official installer |
| `snap` (Ubuntu only) | drawio, btop, procs, dust, chromium | snap |
| `pacman` | on Arch, everything in the `apt` and `snap` rows, and bash-completion | pacman |
| `docker` | Docker Engine, buildx and compose plugins | Docker's apt repository or pacman on Arch |
| `gh` | GitHub CLI | GitHub's apt repository or pacman on Arch |
| `uv` | uv, Python 3.9 to 3.14, the tools in `uv_tools` including Ansible Lint, VisiData and Harlequin | uv installer and PyPI |
| `pnpm` | pnpm, Node.js | pnpm installer |
| `rtk` | RTK CLI | official GitHub release |
| `rclone`, `duckdb` | rclone, DuckDB CLI | each tool's installer |
| `lazydocker` | Lazydocker terminal UI for Docker | official GitHub release |
| `lazygit` | Lazygit terminal UI for Git | official GitHub release |
| `yq` | Mike Farah's yq YAML/JSON processor | official GitHub release |
| `actionlint` | GitHub Actions workflow checker | official GitHub release |
| `dive` | Docker image layer explorer | official GitHub release |
| `watchexec` | Run a command when files change | official GitHub release |
| `starship` | Starship, its config and Bash init | official GitHub release, `files/starship.toml` |
| `shell` | 100k-line shared history, fzf key bindings, zoxide and direnv in Bash, Git LFS in `~/.gitconfig` | shell configuration, `git lfs install` |
| `fonts` | Nerd Fonts in `nerd_fonts` | latest GitHub release |
| `nvidia` | driver, CUDA toolkit, container toolkit, nvtop (opt-in) | NVIDIA's apt repository or pacman on Arch |

`fd` and `bat` are linked into `~/.local/bin`, because apt installs them as
`fdfind` and `batcat`.

Debian setup does not install or run Snap. On machines set up with an earlier
version, existing snaps and their data stay in place. The `apt` tag configures
btop under `$XDG_CONFIG_HOME/btop` (by default `~/.config/btop`). Use
`apt_packages_exclude` to skip individual Debian packages.

On Debian, the `drawio` tag downloads the AMD64 or ARM64 package from
[draw.io Desktop releases](https://github.com/jgraph/drawio-desktop/releases/latest)
and verifies its SHA-256 checksum before installing it with apt. The `dust`
tag runs the [Dust installer](https://github.com/bootandy/dust/blob/master/install.sh)
as the current user, with `~/.local/bin` as the destination. Both tags skip
downloads for current versions and keep existing installations with `upgrade=false`.

Run `fastfetch` to display system information. Ubuntu 24.04 installs it from
the upstream PPA. [Fastfetch PPA](https://launchpad.net/~zhangsongcui3371/+archive/ubuntu/fastfetch)

Kitty opens an interactive Fish session with a Dracula palette.
SSH and other terminals keep the account's login shell,
and scripts with a Bash shebang continue to run under Bash. You can also start
Fish with `fish` in another terminal or open Bash with `kitty /bin/bash`.

The native package tag (`apt` or `pacman`) installs and configures both tools.
Fish loads the playbook's CLI paths from `fish/conf.d/vm-setup.fish`
under the user's configuration directory (`$XDG_CONFIG_HOME` or `~/.config`).
Interactive Fish sessions load Fish's built-in Dracula theme and enable fzf
bindings, zoxide, Starship and direnv when installed.
Kitty includes the bundled palette through a managed block in `kitty.conf` and
honors `KITTY_CONFIG_DIRECTORY`. [Dracula preset](files/kitty-dracula.conf)
To skip either package, add it to `apt_packages_exclude` or `pacman_packages_exclude`.
Selecting Kitty alone applies the palette and keeps Kitty's shell preference.

`curl` and `git` are installed as prerequisites on every supported system.
The native package lists include `wget`, `tmux`, SQLite's `sqlite3` command and
the OpenSSH client (`openssh-client` on Ubuntu and Debian, `openssh` on Arch).

Go and Rust follow the `apt` or `pacman` tag for the system.
Go includes [module management](https://go.dev/doc/modules/gomod-ref) through
commands such as `go mod` and `go get`. The `rust` package on Arch includes
both `rustc` and `cargo`. If the system already has `rustup`, it supplies
those commands and manages its own toolchains.

`netstat` comes from `net-tools`. Ubuntu and Debian install the CLI version
of `mtr` through `mtr-tiny`. All three distributions keep an existing `mtr`
variant. On Arch, `ufw` depends on `iptables` and accepts an installed
`iptables-legacy` backend. Firewall and Fail2Ban service startup follow
distro package defaults.

Ubuntu and Debian install `dig` from `bind9-dnsutils`. Arch uses `bind`.
The `lsof` package provides `lsof`, and `git-delta` provides `delta`.

The `uv` tag installs Ansible Lint in an isolated environment using managed
Python 3.13. [Ansible Lint documentation](https://docs.ansible.com/projects/lint/)

[VisiData](https://github.com/saulpw/visidata) (`vd` and `visidata`) and
[Harlequin](https://github.com/tconbeer/harlequin) install as isolated uv tools
with the `uv` tag. Harlequin uses managed Python 3.13 so its native dependencies
can use prebuilt wheels, and includes the DuckDB and SQLite adapters.

[Mike Farah's yq](https://github.com/mikefarah/yq) uses its official x86_64 or
ARM64 Linux binary in `~/.local/bin`. Run `vm-setup --tags yq` to install or
update it alone. With `upgrade=false`, an existing installation is kept.

`fzf` and `zoxide` install from each system's package manager. The `shell` tag
enables zoxide's `z` command for directory jumping and `zi` for interactive
selection with fzf, alongside fzf's key bindings. On Ubuntu 24.04, fzf's key
bindings load from the packaged script because its version predates `fzf --bash`.

[direnv](https://direnv.net/docs/installation.html) installs through `apt` or
`pacman`. The `shell` tag enables the [direnv hook](https://direnv.net/docs/hook.html)
in interactive Bash. Review a project's `.envrc` before running `direnv allow`
in that directory.

`psql` comes from `postgresql-client` on Ubuntu and Debian and
`postgresql-libs` on Arch.

[Restic](https://restic.readthedocs.io/en/stable/020_installation.html) installs
from the native `restic` package. It follows the `apt` or `pacman` tag and that
package list's exclusion settings. With `upgrade=false`, the package manager
keeps the installed version. Backup repositories, credentials, retention
policies and schedules are configured separately per machine.

The `lazygit` tag extracts the latest official x86_64 or ARM64 release into
`~/.local/bin`. Run `vm-setup --tags lazygit` to install or update it alone.
With `upgrade=false`, an existing installation is kept.

`lazydocker`, `actionlint`, `dive` and [Watchexec](https://github.com/watchexec/watchexec/releases)
verify official release archives with SHA-256 before installing to `~/.local/bin`.
Lazydocker and Watchexec skip the download when the installed version matches
the latest release. With `upgrade=false`, all four tags keep existing installations.

On Arch, TeX Live is `texlive-meta` and `texlive-lang`, without the 3 GB of
`texlive-doc`. Arch does not support partial upgrades, so the system is
upgraded before pacman installs anything, also when only `docker`, `gh` or
`nvidia` is selected. With `upgrade=false` pacman installs from the package
databases already on the machine.

## Configuration

Package lists, Python versions and the other settings are in
[vars/main.yml](vars/main.yml); push a change there to change every machine.
To change one machine only, override values in `~/.config/vm-setup/vars.yml`:

```yaml
apt_packages_exclude: [texlive-full]
pacman_packages_exclude: [texlive-meta, texlive-lang]
nerd_fonts: [JetBrainsMono, FiraCode]
```

The script saves your choice of `--nvidia` or `--no-nvidia` in that file.

- `--nvidia` installs the `nvidia-open` driver. Reboot to load it. WSL2 uses
  the Windows driver.
- Ubuntu and Debian install `cuda-toolkit` with `/usr/local/cuda/bin` on `PATH`.
  Arch installs `cuda` with `/opt/cuda/bin`.
- The playbook registers `nvidia-container-toolkit` with Docker so
  `docker run --gpus all` works.
- `nvtop` shows GPU load.

`nvidia_driver_package` and `nvidia_cuda_package` select other packages, such
as `cuda-drivers` for older GPUs or `cuda-toolkit-12-8` to pin CUDA. On Arch,
`nvidia-open` is built for the `linux` kernel: use `nvidia-open-lts` for
`linux-lts`, or `nvidia-open-dkms` and the kernel's headers for any other.

To add a tool, put it in the matching list in `vars/main.yml`. If its command
name differs from the package name, add it to `PACKAGE_COMMANDS` in
[doctor.py](doctor.py). For a `curl | sh` installer, import `tasks/tool.yml` in
`local.yml` as shown in the Rclone task.

The Starship powerline prompt uses the official Dracula palette, with pink
identity and Git accents, a purple directory segment, cyan language segments,
and dark foregrounds on bright backgrounds. Kitty's preset uses the same palette.

## Supported systems

Ubuntu 24.04, Ubuntu 26.04, Debian 13 and Arch Linux are supported on a VM
or under WSL2.

On Ubuntu under WSL2, set `systemd=true` in `/etc/wsl.conf` for snaps.
Snap installs and refreshes retry up to three times after a failure, with a
15-second delay between attempts, to tolerate temporary Snap Store errors.
The full default Ubuntu installation requires x86_64 because draw.io's Snap is
unavailable for ARM64.

On Ubuntu 26.04, bootstrap installs the traditional `sudo` package when
sudo-rs requires a password and `sudo.ws` is missing. Root tasks use `sudo.ws`
when available, including with Ansible builds that only recognize its password
prompt.

Bootstrap uses full Git checkouts to avoid an upstream Ansible shallow-fetch
regression on repeated detached-commit runs.

## Development

Run a working copy without pulling:

```bash
ansible-playbook local.yml --ask-become-pass
```

Every push to `main` runs [the test workflow](.github/workflows/test.yml):

- `ubuntu:24.04`, `ubuntu:26.04`, `debian:13` and `archlinux:latest`
  boot as clean systemd containers with a sudo password, install the full default
  set, must change nothing on a second run, and then run `vm-setup doctor`
  and exercise the installed tools ([tests/check.sh](tests/check.sh)).
  The Debian job also checks that Snap is absent. On Ubuntu, the test user
  has a persistent systemd user manager and session bus so that
  snaps using `core26` can [track application processes](https://canonical.com/lxd/docs/default/reference/release-notes/6/release-notes-6.9/#strict-process-tracking-failures-with-core26-snap-base).
- The hosted Ubuntu 24.04 VM does the same without texlive-full, and builds
  the NVIDIA driver.

`bash tests/check_terminal.sh` reads the installed settings
with Kitty's own parser, starts Fish with a minimal inherited PATH, runs a Bash
script from Fish, and exercises the prompt, directory jumping and history binding.

[tests/check_restic.sh](tests/check_restic.sh) creates
a temporary encrypted repository, backs up two versions of sample files, checks
all stored data, and restores and compares both snapshots. It uses only temporary
test data and removes the repository afterwards. Run it locally with
`bash tests/check_restic.sh` when restic is installed.

[tests/check_cli_tools.sh](tests/check_cli_tools.sh) verifies the requested CLI
commands and exercises a SQLite database, an empty Git repository, a `just`
recipe, YAML editing and JSON conversion with Mike Farah's yq, CSV-to-TSV
conversion with VisiData, and a tmux session on a private socket. It checks that
Watchexec responds to a file change and direnv loads an approved `.envrc` in
a temporary home. It runs Harlequin's bundled adapters against temporary
SQLite and DuckDB databases, checks persistence, and opens the SQL editor
headlessly. All test data is temporary.

[tests/check_language_tools.sh](tests/check_language_tools.sh) creates a Go
module, installs and runs its executable, then builds and runs a Cargo project
offline. Run it with `bash tests/check_language_tools.sh` after installing the
toolchains.

The workflow pulls the current base images on each run.
Arch provisioning runs `pacman -Syu` to upgrade packages from current repositories.

The containers share the runner's kernel, so driver tests run only on the
Ubuntu 24.04 VM. GPU-dependent checks require hardware. A manual run accepts extra
`bootstrap.sh` arguments, such as `--tags snap`.

### Distribution regression tests

Run these checks on a supported distribution with `ansible-core` installed.

```bash
for script in bootstrap.sh tests/check*.sh; do
  bash -n "$script"
done
ansible-playbook --syntax-check local.yml
python3 tests/test_distributions.py
python3 tests/test_snap.py
```

These offline tests exercise bootstrap package-manager selection, existing
prerequisites, sudo password handling, argument forwarding and rejection of
unsupported systems. Ansible evaluates the real task conditions, tags and
package arguments through a recording action. The checks cover apt, pacman,
Snap, NVIDIA and WSL routing, shell and font paths, CLI packages, uv tools,
release architectures, Debian draw.io and Dust installs, and upgrade settings.
The suite also gathers real host facts and checks the task environment.

The Snap tests run the install and refresh tasks against a local fake command,
covering transient failures, exhausted retries, unchanged reruns and
`upgrade=false` without contacting the Snap Store.

### Focused update tests

With Python 3.11+, `ansible-playbook`, `pnpm` and `starship` on `PATH`, run:

```bash
ansible-playbook --syntax-check local.yml
python3 tests/test_updates.py
```

These tests use temporary global package directories and a local npm registry.
They check an empty package set, single and multiple isolated global installs
(including a scoped package), direct and transitive version updates, unchanged
reruns, `upgrade=false`, check mode, and failed enumeration/deep-list/update
commands before or after an update. Starship is rendered
in a Git/Node project with successful and failed command statuses; warnings and
missing palette references fail the test. CI runs these tests with pnpm 11.25.0
and the latest installer version, alongside the existing full-machine tests.

References: [pnpm global packages](https://pnpm.io/global-packages),
[pnpm update](https://pnpm.io/cli/update),
[pnpm list](https://pnpm.io/cli/list),
[Ansible change/failure handling](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_error_handling.html),
[Starship configuration](https://starship.rs/config/), and the
[Dracula palette](https://github.com/dracula/dracula-theme#color-palette-oss).
