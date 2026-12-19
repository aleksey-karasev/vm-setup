# vm-setup

Turns a clean Ubuntu, Debian, Arch Linux, Fedora or macOS machine into a ready dev environment with one
command, and upgrades everything each time it is run again. Ansible runs on the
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

On macOS, run as your normal user. Bootstrap finds Homebrew under `/opt/homebrew`
(Apple Silicon) or `/usr/local` (Intel), or uses the `brew` already on `PATH`.
If missing, it installs Homebrew with the official installer, which may ask for
your administrator password and install Xcode Command Line Tools. Ansible and
Git then come from Homebrew's `ansible` and `git` formulae. Homebrew packages run
without sudo. Open a new terminal afterwards to load the shell configuration.

## Update

```bash
vm-setup
```

Pulls the repo and applies it again, bringing system packages, snaps and every
tool to the newest version. Arguments go to `ansible-pull`:

```bash
vm-setup --tags uv,duckdb      # only some components
vm-setup --skip-tags apt,snap  # pacman on Arch; dnf on Fedora
vm-setup --skip-tags brew      # skip the macOS package and application lists
vm-setup -e upgrade=false      # install what is missing, upgrade nothing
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
| `snap` | drawio, btop, procs, dust, chromium | snap (chromium: apt on Debian) |
| `pacman` | on Arch, everything in the `apt` and `snap` rows, and bash-completion | pacman |
| `dnf` | on Fedora, equivalents of the `apt` row, bash-completion, btop, procs, dust and chromium | Fedora repositories |
| `brew` | on macOS, Fish, Fastfetch and the other CLI tools, plus Kitty, Inkscape, draw.io and Ungoogled Chromium applications | Homebrew formulae and casks |
| `docker` | Docker Engine, buildx and compose plugins (macOS: Docker CLI and Colima) | Docker's apt/RPM repository (Arch: pacman; macOS: Homebrew) |
| `gh` | GitHub CLI | GitHub's apt repository (Arch: pacman; Fedora: dnf; macOS: Homebrew) |
| `uv` | uv, Python 3.9 to 3.14, the tools in `uv_tools` including Ansible Lint, VisiData and Harlequin | uv installer and PyPI |
| `pnpm` | pnpm, Node.js | pnpm installer |
| `rtk` | RTK CLI | official GitHub release |
| `rclone`, `duckdb` | rclone, DuckDB CLI | each tool's installer (macOS: rclone from Homebrew) |
| `lazydocker` | Lazydocker terminal UI for Docker | official GitHub release on Linux; Homebrew on macOS |
| `lazygit` | Lazygit terminal UI for Git | official GitHub release on Linux; Homebrew on macOS |
| `yq` | Mike Farah's yq YAML/JSON processor | official GitHub release on Linux; Homebrew on macOS |
| `actionlint` | GitHub Actions workflow checker | official GitHub release on Linux; Homebrew on macOS |
| `dive` | Docker image layer explorer | official GitHub release on Linux; Homebrew on macOS |
| `watchexec` | Run a command when files change | official GitHub release on Linux, Homebrew on macOS |
| `starship` | starship, its config and bash init; zsh init on macOS | official GitHub release, `files/starship.toml` |
| `shell` | 100k-line shared history, fzf key bindings, zoxide and direnv in bash (also zsh on macOS), Git LFS in `~/.gitconfig` | shell configuration, `git lfs install` |
| `fonts` | Nerd Fonts in `nerd_fonts` | latest GitHub release |
| `nvidia` | driver, CUDA toolkit, container toolkit, nvtop (opt-in) | NVIDIA's apt/RPM repositories (Arch: pacman) |

`fd` and `bat` are linked into `~/.local/bin`, because apt installs them as
`fdfind` and `batcat`.

Run `fastfetch` to display system information. Ubuntu 24.04 installs it from
the upstream PPA. [Fastfetch PPA](https://launchpad.net/~zhangsongcui3371/+archive/ubuntu/fastfetch)

Kitty opens an interactive Fish session with a Dracula palette.
SSH and other terminals keep the account's login shell,
and scripts with a Bash shebang continue to run under Bash. You can also start
Fish with `fish` in another terminal or open Bash with `kitty /bin/bash`.

The native package tag (`apt`, `pacman`, `dnf` or `brew`) installs and configures
both tools. Fish loads the playbook's CLI paths from `fish/conf.d/vm-setup.fish`
under the user's configuration directory (`$XDG_CONFIG_HOME` or `~/.config`).
Interactive Fish sessions load Fish's built-in Dracula theme and enable fzf
bindings, zoxide, Starship and direnv when installed.
Kitty includes the bundled palette through a managed block in `kitty.conf` and
honors `KITTY_CONFIG_DIRECTORY`. [Dracula preset](files/kitty-dracula.conf)
To skip either package, add it to the native package exclusion list. On macOS,
use `brew_packages_exclude` for `fish` and `brew_casks_exclude` for `kitty`.
Selecting Kitty alone applies the palette and keeps Kitty's shell preference.

`curl` and `git` are installed as prerequisites on every supported system.
`wget`, `tmux`, SQLite's `sqlite3` command and the OpenSSH client come from the
native package lists: `openssh-client` on Ubuntu/Debian, `openssh-clients` on
Fedora, and `openssh` on Arch/macOS.

Go and Rust follow the `apt`, `pacman`, `dnf` or `brew` tag for the system.
Go includes [module management](https://go.dev/doc/modules/gomod-ref) through
commands such as `go mod` and `go get`. The `rust` package on Arch and macOS
includes both `rustc` and `cargo`. On Ubuntu, Debian and Arch, a system-installed
`rustup` supplies those commands and manages its own toolchains.

On Linux, `netstat` comes from `net-tools`. Ubuntu and Debian install the CLI
version of `mtr` through `mtr-tiny`. Ubuntu, Debian and Arch keep an existing
`mtr` variant. On Arch, `ufw` depends on `iptables` and accepts an installed
`iptables-legacy` backend. Fedora uses `iptables-nft` and `fail2ban-server`.
Firewall and Fail2Ban service startup follow distro package defaults. On
macOS, Homebrew installs `mtr` and Fail2Ban, and macOS provides `netstat` and
the native packet filter command `pfctl`. The `iptables` and `ufw` tools
require Linux Netfilter.

Ubuntu and Debian install `dig` from `bind9-dnsutils`, Arch from `bind`,
and Fedora from `bind-utils`. Linux installs the `lsof` package, and macOS
provides both commands. The `git-delta` package installs the `delta`
executable. Fedora packages `shellcheck` as `ShellCheck`.

The `uv` tag installs Ansible Lint in an isolated environment using managed
Python 3.13. [Ansible Lint documentation](https://docs.ansible.com/projects/lint/)

[VisiData](https://github.com/saulpw/visidata) (`vd` and `visidata`) and
[Harlequin](https://github.com/tconbeer/harlequin) install as isolated uv tools
with the `uv` tag. Harlequin uses managed Python 3.13 so its native dependencies
can use prebuilt wheels, and includes the DuckDB and SQLite adapters.

[Mike Farah's yq](https://github.com/mikefarah/yq) uses its official x86_64 or
ARM64 Linux binary in `~/.local/bin`, and its Homebrew formula on macOS.
Run `vm-setup --tags yq` to install or update it alone; `upgrade=false` keeps
an existing installation.

`fzf` and `zoxide` install from each system's package manager. The `shell` tag
enables zoxide's `z` command for directory jumping and `zi` for interactive
selection with fzf, alongside fzf's key bindings. On Ubuntu 24.04, fzf's key
bindings load from the packaged script because its version predates `fzf --bash`.

[direnv](https://direnv.net/docs/installation.html) installs through `apt`,
`pacman`, `dnf` or `brew`. The `shell` tag enables the [direnv hook](https://direnv.net/docs/hook.html)
in interactive Bash on every system and Zsh on macOS. Review a project's
`.envrc` before running `direnv allow` in that directory.

`psql` is installed from `postgresql-client` on Ubuntu/Debian and
`postgresql-libs` on Arch and `postgresql` on Fedora. These packages install the
PostgreSQL client tools.

[Restic](https://restic.readthedocs.io/en/stable/020_installation.html) installs
from the native `restic` package on every supported system, including Homebrew
on macOS. It follows the `apt`, `pacman`, `dnf` or `brew` tag and that package
list's exclusion settings. Updates follow the existing package-manager upgrade
behavior; `upgrade=false` keeps installed versions. Backup repositories,
credentials, retention policies and schedules are configured separately per
machine.

Fedora uses DNF5, with `python3-libdnf5` installed during bootstrap. Its package
list uses `ffmpeg-free` (Fedora's codec selection), `texlive-scheme-full`,
`fd-find`, `du-dust`, and explicit compiler/build packages. Only draw.io uses
Snap on Fedora; the `snap` tag installs snapd, enables its socket and creates
the `/snap` link. The other tools in the `snap` row use native Fedora packages.
The `dnf` tag also upgrades installed RPM packages unless `upgrade=false`.
Fedora's `chromium-browser` is exposed as `~/.local/bin/chromium`.

macOS uses Homebrew formulae for CLI packages, including `texlive`, `libpq`
(PostgreSQL client tools), `sevenzip` (`7zz`), and `gnu-tar` for font extraction.
Compiler tools come from Xcode Command Line Tools. The `brew` tag installs and
upgrades the configured formulae and casks; component tags such as `gh`, `docker`,
`rclone`, `lazydocker`, `lazygit`, `yq`, `actionlint`, `dive` and `watchexec` manage
their own formulae. With `upgrade=false`, installed packages are left alone and
Homebrew metadata is not refreshed.
Homebrew's [Chromium cask is disabled](https://formulae.brew.sh/cask/chromium),
so macOS installs [Ungoogled Chromium](https://formulae.brew.sh/cask/ungoogled-chromium)
and exposes its executable as `chromium`.

Lazygit installs on every supported system. On Linux, the `lazygit` tag extracts
the latest official x86_64 or ARM64 release into `~/.local/bin`; macOS uses its
Homebrew formula. Run `vm-setup --tags lazygit` to install or update it alone.
With `upgrade=false`, an existing installation is kept.

On Linux, `lazydocker`, `actionlint`, `dive` and [Watchexec](https://github.com/watchexec/watchexec/releases)
verify official release archives with SHA-256 before installing to `~/.local/bin`.
Lazydocker and Watchexec skip the download when the installed version matches
the latest release. With `upgrade=false`, all four tags keep existing installations.

The macOS `docker` tag installs Docker CLI, buildx, compose and
[Colima](https://github.com/abiosoft/colima), starts Colima's default Linux VM,
and makes the CLI plugins available in `~/.docker/cli-plugins`. Colima selects its
Docker context when starting; after restarting macOS, run `colima start` or
`vm-setup --tags docker` to start it again. No Docker group is needed.

macOS configures both zsh and bash, including login-shell paths for Homebrew,
`~/.local/bin`, pnpm in `~/Library/pnpm`, and Homebrew's `libpq` tools. Starship
installs into `~/.local/bin` without sudo. Nerd Fonts install into
`~/Library/Fonts/NerdFonts`; macOS discovers them without `fc-cache`.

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
dnf_packages_exclude: [texlive-scheme-full]
brew_packages_exclude: [texlive]
brew_casks_exclude: [ungoogled-chromium]
nerd_fonts: [JetBrainsMono, FiraCode]
```

`--nvidia` and `--no-nvidia` are remembered in that file. NVIDIA tasks are skipped
on macOS, including when an existing machine override enables them. On Linux, when enabled:

- the `nvidia-open` driver is installed (reboot afterwards), except under WSL2,
  where the Windows driver is used
- `cuda-toolkit` is installed, with `/usr/local/cuda/bin` on `PATH` (on Arch:
  `cuda`, with `/opt/cuda/bin`)
- `nvidia-container-toolkit` is registered with Docker, so
  `docker run --gpus all` works
- `nvtop` shows GPU load

`nvidia_driver_package` and `nvidia_cuda_package` select other packages, such
as `cuda-drivers` for older GPUs or `cuda-toolkit-12-8` to pin CUDA. On Arch,
`nvidia-open` is built for the `linux` kernel: use `nvidia-open-lts` for
`linux-lts`, or `nvidia-open-dkms` and the kernel's headers for any other.

On Fedora, NVIDIA's repository is selected using the Fedora release number.
The NVIDIA/CUDA setup requires x86_64.
The driver uses `kernel-devel-matched` and `kernel-headers`; WSL skips the
driver and kernel packages. CUDA uses `/usr/local/cuda/bin`, and the container
toolkit uses NVIDIA's separate RPM repository. A new Fedora release needs a
matching NVIDIA CUDA repository before `--nvidia` can be used.

To add a tool, put it in the matching list in `vars/main.yml`. For a
`curl | sh` installer, import `tasks/tool.yml` in `local.yml`, as is done for
rtk.

The Starship powerline prompt uses the official Dracula palette, with pink
identity and Git accents, a purple directory segment, cyan language segments,
and dark foregrounds on bright backgrounds. Kitty's preset uses the same palette.

## Supported systems

Ubuntu 24.04, Ubuntu 26.04, Debian 13, Arch Linux and Fedora 44, on a VM or under WSL2
with `systemd=true` in `/etc/wsl.conf` (snaps need systemd).
Snap installs and refreshes retry up to three times after a failure, with a
15-second delay between attempts, to tolerate temporary Snap Store errors.
macOS uses Homebrew on Apple Silicon (`arm64`) and Intel (`x86_64`); the macOS
version must meet [Homebrew's requirements](https://docs.brew.sh/Installation)
and those of the selected packages. Intel bottle availability varies by package.
The full default Linux installation requires x86_64: draw.io's Snap is unavailable
for ARM64. Fedora Atomic variants such as Silverblue are not supported.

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

- `ubuntu:24.04`, `ubuntu:26.04`, `debian:13`, `archlinux:latest` and `fedora:44`
  boot as clean systemd containers with a sudo password, install the full default
  set, must change nothing on a second run, and then execute every installed
  tool ([tests/check.sh](tests/check.sh)).
  The test user has a persistent systemd user manager and session bus so that
  snaps using `core26` can [track application processes](https://canonical.com/lxd/docs/default/reference/release-notes/6/release-notes-6.9/#strict-process-tracking-failures-with-core26-snap-base).
  FUSE is loaded on the runner before container creation so Fedora's Snap
  mounts can access `/dev/fuse`.
- The hosted Ubuntu 24.04 VM does the same without texlive-full, and builds
  the NVIDIA driver.
- The hosted macOS 15 runner executes the offline regression suite and installs
  a small Homebrew package set (including restic, tmux, micro, SQLite, OpenSSH,
  git-delta, ShellCheck, shfmt and `just`), Go, Rust, VisiData, Harlequin, Ansible Lint,
  yq, GitHub CLI, Lazygit, actionlint, Dive, Watchexec, direnv, Fish, Kitty, pnpm,
  Node.js, Starship and fonts. It checks an unchanged rerun and exercises Fish,
  zsh and bash.
  The remaining macOS packages, interactive GUI windows and Colima VM startup
  require a separate test run.

On Linux and macOS, `bash tests/check_terminal.sh` reads the installed settings
with Kitty's own parser, starts Fish with a minimal inherited PATH, runs a Bash
script from Fish, and exercises the prompt, directory jumping and history binding.

Linux and macOS also run [tests/check_restic.sh](tests/check_restic.sh): it creates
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

Not covered: the driver on 26.04, Debian, Arch and Fedora, since containers share the
runner's kernel, and anything that needs a GPU. A manual run accepts extra
`bootstrap.sh` arguments, such as `--tags snap`.

### Distribution regression tests

On Linux or macOS with `ansible-core` installed, run:

```bash
for script in bootstrap.sh tests/check*.sh; do
  bash -n "$script"
done
ansible-playbook --syntax-check local.yml
python3 tests/test_distributions.py
python3 tests/test_snap.py
```

These offline tests exercise bootstrap package-manager selection, existing
prerequisites, sudo password handling and argument forwarding. Ansible evaluates
the real task conditions, tags and package arguments through a recording action,
covering Fedora exclusions, upgrades, Snap setup, NVIDIA/WSL routing, unsupported
distributions, macOS on both architectures, Homebrew exclusions and updates, Colima
startup, macOS shell/font paths, BSD sed, and the existing Ubuntu/Debian/Arch branches. CI runs these alongside
the real container installation and unchanged-rerun checks.
The suite also gathers real host facts before evaluating the task environment,
and checks the resulting paths for each supported distribution and macOS
architecture. They also verify required CLI packages, uv data tools, yq release
architectures, isolated component tags and `upgrade=false` for yq.
Fact-dependent environment settings apply to the task block;
fact gathering uses the original process environment.
The Snap tests run the install and refresh tasks against a local fake command,
covering transient failures, exhausted retries, unchanged reruns and
`upgrade=false` without contacting the Snap Store.

Fedora setup references: [Docker RPM installation](https://docs.docker.com/engine/install/fedora/),
[NVIDIA driver installation](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/fedora.html),
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html),
and [Snap on Fedora](https://snapcraft.io/docs/tutorials/install-the-daemon/fedora/).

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
