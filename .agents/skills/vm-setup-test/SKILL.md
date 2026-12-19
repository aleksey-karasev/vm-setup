---
name: vm-setup-test
description: Run vm-setup regression tests and diagnose Ansible, bootstrap, doctor or CI failures. Use to select focused checks, investigate a changed second run or verify a Linux installation.
---

# Test vm-setup changes

Run commands from the vm-setup repository root. Start with the smallest check
that exercises the changed behavior. Use a disposable Linux target for real
installation tests because provisioning can upgrade the OS and edit user files.

## Choose a regression test

The Linux distribution tests require Bash, Python 3 with PyYAML and
`ansible-core`. Omit the selectors after `test_distributions.py` for the
full distribution suite.

- Bootstrap or doctor — `python3 tests/test_distributions.py Bootstrap Doctor`
- Tags, package sources, release URLs or NVIDIA — `python3 tests/test_distributions.py DistributionTasks`
- Generated config and file permissions — `python3 tests/test_distributions.py LocalTaskFiles`
- Snap retries and refreshes — `python3 tests/test_snap.py`
- Global pnpm packages or Starship — `python3 tests/test_updates.py` with
  Python 3.11+, Git, Ansible, pnpm and Starship

For a clean Linux environment, including on macOS, run the bundled
[Docker helper](scripts/test-linux.sh). Resolve the script relative to this
`SKILL.md` and keep the checkout as the working directory. It mounts the
checkout read-only and downloads dependencies in a temporary Debian 13
container. With no arguments it runs syntax checks and the distribution
and Snap suites. Pass selectors such as `Bootstrap Doctor` for syntax
checks and just those distribution tests.

## Interpret the results

- `DistributionTasks` evaluates Ansible conditions with recorded module calls.
  Inspect rendered arguments, privilege levels and skipped branches. Clear
  the recording log between scenarios. Verify upstream assets and executable
  behavior separately.
- `LocalTaskFiles` applies real tasks in a temporary home. Keep user-specific
  environment variables inside the fixture. The Snap suite uses a fake command.
- `test_updates.py` runs separately from the distribution job. Its local
  registry exercises direct and transitive updates. Compare each isolated
  pnpm root's dependency tree before and after the update. A failed list or
  update must fail the play.

## Diagnose an integration failure

1. Check the image, arguments and failing stage in `.github/workflows/test.yml`.
   The container harness in `tests/bootstrap.exp` feeds the working bootstrap
   to Bash, then Ansible pulls `GITHUB_SHA` from the mounted repo. To exercise
   uncommitted tasks on a disposable machine, run
   `ansible-playbook local.yml --ask-become-pass` from the working tree.
2. For unexpected changes, find the first changed task on the second run.
   Compare versions, file content or package state. Preserve real change and
   failure reporting. Repeat the same scope and check for `changed=0`.
3. Container jobs set `is_wsl=true` to skip kernel drivers. For Ubuntu Snap
   failures, check the user bus, loop devices, journal and snapd diagnostics.
   The Ubuntu VM builds the driver and skips TeX Live.
4. Report which checks ran. Extra workflow arguments skip the full container
   tool checks, so record any remaining installation or hardware coverage.
