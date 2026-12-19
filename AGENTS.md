# Working on vm-setup

This repository provisions the machine running the playbook. Use a disposable
Linux target for installation tests. Both `./bootstrap.sh` and an unrestricted
`ansible-playbook local.yml` can upgrade the OS and change the user's home.

## Find the right entry point

- [bootstrap.sh](bootstrap.sh) runs from a pipe, a checkout or the installed
  `~/.local/bin/vm-setup` symlink. Keep it usable before Git and Ansible are
  installed. It defaults to pulling `main`, even when run from another branch.
  `VM_SETUP_REPO`, `VM_SETUP_REF` and `VM_SETUP_DIR` override the pull target.
- [local.yml](local.yml) owns task order, tags, platform conditions and the
  environment. [vars/main.yml](vars/main.yml) holds shared defaults.
  `~/.config/vm-setup/vars.yml` overrides them per machine. Bootstrap saves
  `--nvidia` and `--no-nvidia` there and forwards Ansible arguments.
- [doctor.py](doctor.py) checks the current environment. Keep `doctor` dispatch
  ahead of settings writes, sudo and package installation. It reads YAML
  directly, so check how new computed defaults affect its command selection.

## Use the relevant repository skill

Keep one copy of each [Agent Skill](https://agentskills.io/specification)
in `.agents/skills/<name>/SKILL.md`. Use a YAML header with a matching
`name` and a `description` that explains when to use the skill.
If a client searches another directory, point it at `.agents/skills` or
open the relevant file below. Run project commands from the checkout root.

| Work | Skill |
| --- | --- |
| Add a CLI, switch its source or change package selection | [vm-setup-add-tool](.agents/skills/vm-setup-add-tool/SKILL.md) |
| Edit shell startup, terminal configuration or themes | [vm-setup-shell](.agents/skills/vm-setup-shell/SKILL.md) |
| Choose regression tests or investigate CI and repeat runs | [vm-setup-test](.agents/skills/vm-setup-test/SKILL.md) |

## Preserve installation behavior

- Bash reads `ubuntu`, `debian` and `arch` from `/etc/os-release`. Ansible's
  distribution names are `Ubuntu`, `Debian` and `Archlinux`. The Debian OS
  family includes Ubuntu. Gate Snap on Ubuntu alone.
- Keep shared prerequisites under `always` and component work under its tag.
  Arch runs a system upgrade before selected pacman installs when upgrades
  are enabled. NVIDIA is opt-in. WSL uses the Windows driver.
- Keep user installs and config under the invoking account. Scope `become`
  to system changes. Reuse `local_bin`, `pnpm_home` and the play's PATH.
- With `upgrade=false`, install missing tools and retain installed versions.
  A second run with unchanged inputs should report `changed=0`. Base change
  reporting on observed state and let real installer failures surface.
- Keep [README.md](README.md) focused on user commands and machine settings.
  Link to the package lists and playbook instead of duplicating them.

## Check changes

Run relevant checks from the repository root. The Linux regression suite
requires Bash, Python 3 with PyYAML, and `ansible-core`.

```bash
for script in bootstrap.sh tests/check*.sh; do
  bash -n "$script" || exit 1
done
ansible-playbook --syntax-check local.yml
python3 tests/test_distributions.py
python3 tests/test_snap.py
```

With Docker, `.agents/skills/vm-setup-test/scripts/test-linux.sh` runs these
checks in Debian. The [CI workflow](.github/workflows/test.yml) separately
tests real installs, repeat runs and installed commands. Distinguish those
results from the offline tests when reporting coverage.
