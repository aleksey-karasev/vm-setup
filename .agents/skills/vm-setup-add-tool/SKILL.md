---
name: vm-setup-add-tool
description: Add, remove or update a tool in the vm-setup Ansible playbook. Use for distro packages, uv tools, upstream installers and the corresponding doctor and installation checks.
---

# Change the tools installed by vm-setup

Work from the vm-setup checkout. Identify the executable users expect, the
target distributions and the tag that should install it. Search for both
the package and executable names in `vars/main.yml`, `local.yml`, `tasks/`,
`doctor.py` and `tests/`.

## Choose an installation source

- **Native packages.** In `vars/main.yml`, use `apt_packages` for Ubuntu and
  Debian, `debian_apt_packages` for Debian additions and `pacman_packages`
  for Arch. Confirm each distro's package name. Account for existing
  providers such as Rustup and alternate mtr packages.
- **Ubuntu snaps.** Use `snap_packages` only on Ubuntu. Check architecture
  support and select a source for each other requested distro. Chromium
  already has a `chromium_source` selector.
- **Python commands.** Add a `uv_tools` entry. Follow the existing
  `--python` or `--with-executables-from` examples if needed. Quote versions
  in `uv_python_versions`.
- **GitHub releases.** Import `tasks/github_release.yml` in `local.yml`.
  Follow actionlint for a simple archive, Watchexec for a nested binary or
  draw.io for a Debian package. Verify the upstream tag, architecture names,
  asset, archive member and checksum file. The task keeps the leading `v`
  in `release_tag` and strips it from `release_version`. Use a single capture
  group in `release_version_pattern` to skip current versions. Map unsupported
  architectures to an empty platform so the task fails before downloading.
- **Installer scripts.** Use `tasks/tool.yml` for tools supporting `--version`.
  Supply `tool_name`, `tool_bin` and `tool_install`. Dust shows a release
  lookup and `tasks/uv.yml` shows a separate update command.

## Integrate the change

1. Tag new imports. Include a new pacman installation tag in the Arch upgrade
   task's tags. Gate related configuration on the packages left after exclusions.
2. Keep user installs under the invoking account. Dropping a default should
   leave existing installations and data intact unless removal was requested.
3. Check `doctor.py`. Package lists feed `command_groups` directly. Use
   `PACKAGE_COMMANDS` for different names such as `ripgrep` → `rg`, multiple
   executables such as `rust` → `rustc cargo`, or an empty string for a package
   without a command. Include standalone installers in the appropriate group.

## Verify the result

Extend `DistributionTasks` in `tests/test_distributions.py` for the relevant
tags, exclusions, architectures and installer arguments. Add recorder responses
for any release URLs or version probes that affect branching. Update the
`Doctor` fixture if the successful setup needs another command.

```bash
python3 tests/test_distributions.py DistributionTasks Doctor
```

Cover missing, current and outdated installations, including `upgrade=false`.
Exercise the installed command with temporary data in `tests/check.sh` or
a related `tests/check_*.sh` helper on a provisioned test machine.
