#!/usr/bin/env bash

set -euo pipefail
umask 077

test_directory="$(mktemp -d)"
cleanup() {
  tmux -S "$test_directory/tmux.sock" kill-server 2>/dev/null || true
  rm -rf "$test_directory"
}
trap cleanup EXIT

for tool in curl wget git delta shellcheck shfmt sqlite3 micro fastfetch yq harlequin \
            actionlint ansible-lint dive just watchexec direnv; do
  echo "+ $tool --version"
  "$tool" --version >/dev/null
done
ssh -V
ssh -T -F /dev/null -G localhost >"$test_directory/ssh-config"
tmux -V
dig -v
lsof -nP -a -p "$$" -d cwd >/dev/null

PATH="$PATH:/usr/sbin:/sbin"
command -v iptables
command -v ufw
mtr --version
fail2ban-client --version
netstat -rn >/dev/null
speedtest --version | grep -q '^Speedtest by Ookla '

git -c init.defaultBranch=main init --quiet "$test_directory/git"
test -z "$(git -C "$test_directory/git" status --porcelain)"
test "$(sqlite3 "$test_directory/data.sqlite" \
  'CREATE TABLE numbers (value INTEGER); INSERT INTO numbers VALUES (20), (22); SELECT SUM(value) FROM numbers;')" = 42

test "$(command -v taplo)" -ef "${CARGO_HOME:-$HOME/.cargo}/bin/taplo"
test "$(printf 'answer=42\n' | taplo format -)" = "answer = 42"
printf 'const answer: number = 42;\nconsole.log(answer);\n' >"$test_directory/answer.ts"
tsc --noEmit "$test_directory/answer.ts"
test "$(tsx "$test_directory/answer.ts")" = 42

cat >"$test_directory/justfile" <<'EOF'
sum left right:
    @echo $(({{left}} + {{right}}))
EOF
test "$(just --justfile "$test_directory/justfile" sum 20 22)" = 42

(
  cd -P "$test_directory"
  # Keep the test approval out of the user's direnv state.
  printf 'export VM_SETUP_DIRENV=42\n' >.envrc
  env -i HOME="$PWD" PATH="$PATH" direnv allow .
  test "$(env -i HOME="$PWD" PATH="$PATH" direnv exec . printenv VM_SETUP_DIRENV)" = 42

  mkdir watched
  # Retry through watcher startup. Closing stdin stops watchexec even on timeout.
  {
    for ((attempt = 0; attempt < 50; attempt++)); do
      if [[ -f triggered ]]; then break; fi
      echo change >>watched/input
      sleep 0.2
    done
  } | watchexec --postpone --stdin-quit --watch watched --shell=none -- touch triggered
  test -f triggered
)

case "$(yq --version)" in
  *github.com/mikefarah/yq/*) ;;
  *) echo "Expected Mike Farah's yq" >&2; exit 1 ;;
esac
printf 'tool: vm-setup\ncount: 2\n' >"$test_directory/data.yml"
test "$(yq '.tool' "$test_directory/data.yml")" = vm-setup
yq -i '.count += 40' "$test_directory/data.yml"
yq -o=json '.' "$test_directory/data.yml" >"$test_directory/data.json"
test "$(yq '.count' "$test_directory/data.json")" = 42

tmux -S "$test_directory/tmux.sock" -f /dev/null new-session -d -s vm-setup-test 'sleep 60'
tmux -S "$test_directory/tmux.sock" has-session -t vm-setup-test
tmux -S "$test_directory/tmux.sock" kill-server

harlequin --help >/dev/null
harlequin_python="$(uv tool dir)/harlequin/bin/python"
"$harlequin_python" "$(dirname "$0")/check_harlequin.py"

echo "CLI installation and functional checks passed."
