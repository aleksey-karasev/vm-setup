#!/usr/bin/env bash
# Run the distribution checks on a Linux userspace without provisioning the host.
set -euo pipefail

# The skill may live outside the checkout being tested.
root="$(git rev-parse --show-toplevel 2>/dev/null || pwd -P)"
if [ ! -f "$root/local.yml" ] || [ ! -f "$root/tests/test_distributions.py" ]; then
  echo "Run the Linux checks from the vm-setup checkout." >&2
  exit 2
fi

exec docker run --rm -i --volume "$root:/repo:ro" --workdir /repo \
  debian:13 bash -s -- "$@" <<'LINUX'
set -euo pipefail
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  ansible-core python3-yaml >/dev/null

for script in bootstrap.sh tests/check*.sh; do
  bash -n "$script"
done
ansible-playbook --syntax-check local.yml
python3 tests/test_distributions.py "$@"
if [ "$#" -eq 0 ]; then
  python3 tests/test_snap.py
fi
LINUX
