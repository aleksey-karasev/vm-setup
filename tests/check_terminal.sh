#!/usr/bin/env bash

# Fish expands the variables in its -c arguments.
# shellcheck disable=SC2016
set -euo pipefail

fish_bin="$(command -v fish)"
fish --version
kitty --version
kitty +runpy '
import json, os, shlex, shutil, subprocess, tomllib, unicodedata
from kitty.config import load_config
from kitty.constants import config_dir

errors = []
options = load_config(os.path.join(config_dir, "kitty.conf"), accumulate_bad_lines=errors)
assert not errors, errors
shell, *args = shlex.split(options.shell)
assert os.path.samefile(shell, shutil.which("fish")) and "--login" in args, options.shell
assert options.background.as_sharp == "#282a36", options.background
assert options.foreground.as_sharp == "#f8f8f2", options.foreground
assert options.color4.as_sharp == "#bd93f9", options.color4

# Check every private-use icon in the prompt against the installed face and Kitty maps.
with open(os.path.expanduser("~/.config/starship.toml"), "rb") as config:
    prompt = json.dumps(tomllib.load(config), ensure_ascii=False)
icons = set()
for char in prompt:
    if unicodedata.category(char) == "Co":
        icons.add(ord(char))
assert icons, "No private-use icons found in the Starship config"
for (start, end), family in options.symbol_map.items():
    mapped = icons.intersection(range(start, end + 1))
    if mapped:
        pattern = family + ":charset=" + " ".join(f"{cp:x}" for cp in mapped)
        assert subprocess.check_output(["fc-list", pattern, "family"]), pattern
        icons -= mapped
assert not icons, icons
'

test_bin="$(mktemp -d)"
trap 'rm -rf "$test_bin"' EXIT
cat >"$test_bin/check-bash-script" <<'BASH'
#!/usr/bin/env bash
numbers=(20 22)
echo "$((numbers[0] + numbers[1]))"
BASH
chmod +x "$test_bin/check-bash-script"

# Start with the PATH a GUI can supply, without inheriting Bash's tool setup.
clean_env=(env -u PNPM_HOME -u STARSHIP_SHELL PATH="$test_bin:/usr/local/bin:/usr/bin:/bin" TERM=xterm-256color)
output="$("${clean_env[@]}" "$fish_bin" -c '
    not set -q STARSHIP_SHELL; or exit 1
    not functions -q __direnv_export_eval; or exit 1
    for tool in vm-setup uv fd bat psql watchexec direnv
        command -q $tool; or exit 1
    end
    test (command -s pnpm) = "$PNPM_HOME/bin/pnpm"; or exit 1
    test (command -s node) = "$PNPM_HOME/bin/node"; or exit 1
    pnpm --version >/dev/null; or exit 1
    test (node -p "6 * 7") = 42; or exit 1
    check-bash-script
')"
test "$output" = 42

"${clean_env[@]}" "$fish_bin" -lic '
    test "$fish_color_normal[1]" = f8f8f2; or exit 1
    test "$fish_color_command[1]" = 8be9fd; or exit 1
    test "$STARSHIP_SHELL" = fish; or exit 1
    functions -q z zi fzf-history-widget __direnv_export_eval; or exit 1
    bind \cr | string match -q "*fzf-history-widget*"; or exit 1
    z "$HOME"; and test "$PWD" = "$HOME"
'
echo "Dracula palettes, Starship icons, Fish CLI paths and bindings, and Bash script checks passed."
