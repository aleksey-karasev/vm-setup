---
name: vm-setup-shell
description: Configure or troubleshoot Bash, Fish, Kitty, Starship and btop in vm-setup. Use for shell startup, PATH, key bindings, themes and preserving user configuration.
---

# Change vm-setup shell and terminal settings

Work from the vm-setup checkout. Trace the setting to its task and tag.
A user may select only one terminal package, set a custom configuration
directory or start a shell with a minimal GUI environment.

## Locate the setting

- **Bash.** The `shell` tag runs `tasks/shell.yml` for history, fzf, zoxide
  and direnv. The PATH block in `local.yml` runs under `always`. Starship
  initialization has its own block in `tasks/starship.yml`.
- **Fish.** The native package tasks import `tasks/terminal.yml`. It renders
  `templates/vm-setup.fish.j2` under `fish/conf.d` in `$XDG_CONFIG_HOME`
  or `~/.config`.
- **Kitty.** The same task file copies `files/kitty-dracula.conf` and manages
  a block in `kitty.conf`. Honor `KITTY_CONFIG_DIRECTORY` and the search for
  an existing config file.
- **Starship.** The `starship` tag copies `files/starship.toml` to
  `~/.config/starship.toml`. Check the selected palette and its references.
- **btop.** Edit individual keys in `tasks/btop.yml`. The play supplies
  `btop_config_dir` for native installs. Ubuntu's Snap task discovers its
  own user directory.

## Preserve startup behavior

1. Respect exclusions under both `apt` and `pacman`. Set Kitty's shell to
   Fish with `--login` only when both packages are selected. Preserve the
   account login shell and unrelated Kitty settings.
2. Reuse managed block markers to avoid duplicate initialization. Preserve
   existing private file and directory permissions.
3. Keep CLI paths available in noninteractive Fish. Quote paths, respect an
   existing `PNPM_HOME` and keep Debian independent of `/snap/bin`. Place
   themes, prompt startup and key bindings under `status is-interactive`.
4. Guard optional hooks with command checks. Preserve the packaged Bash
   bindings and autoloaded Fish function for fzf on Ubuntu 24.04.

## Verify the result

Run the temporary-home and distribution tests from the repository root.
Extend `LocalTaskFiles` for existing config, paths with spaces and a second run.

```bash
python3 tests/test_distributions.py LocalTaskFiles DistributionTasks.test_shell_tools_on_every_distribution
```

For Starship, run `python3 tests/test_updates.py PromptStyle` with Python
3.11+, Git and Starship. On a fully configured test machine, run
`bash tests/check_terminal.sh` for Kitty parsing and Fish startup with
a minimal PATH. Bash integration checks live in `tests/check.sh`.
