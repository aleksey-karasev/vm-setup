#!/usr/bin/env python3
"""Offline bootstrap and Ansible routing tests; requires ansible-core on PATH.

Ansible evaluates the real task conditions, tags and arguments, while a recording
action replaces system mutations. Real package/service tests run in CI containers.
"""

import base64
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class Bootstrap(unittest.TestCase):
    def bootstrap(self, distro, *, installed=False, missing_git=False, password=False,
                  arguments=(), root=False, success=True, brew_location="path", sudo_ws_installed=False,
                  forwarded=("--tags", "dnf,gh", "-e", "upgrade=false")):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            binaries = base / "bin"
            binaries.mkdir()
            log = base / "commands.jsonl"
            shim = binaries / "shim"
            shim.write_text(
                f"#!{sys.executable}\n"
                "import json, os, pathlib, shlex, subprocess, sys\n"
                "name = pathlib.Path(sys.argv[0]).name\n"
                "args = sys.argv[1:]\n"
                "if name == 'uname':\n"
                "    print('Darwin' if os.environ['TEST_DISTRO'] == 'macos' else 'Linux')\n"
                "    sys.exit(0)\n"
                "if name == 'id':\n"
                "    print('1000' if os.environ['TEST_ROOT'] == '0' and (os.environ['TEST_PASSWORD'] == '1' or os.environ['TEST_DISTRO'] == 'macos') else '0')\n"
                "    sys.exit(0)\n"
                "if name == 'brew' and args == ['shellenv']:\n"
                "    print('export PATH=' + shlex.quote(str(pathlib.Path(sys.argv[0]).parent)) + ':$PATH')\n"
                "    sys.exit(0)\n"
                "with open(os.environ['TEST_LOG'], 'a') as output:\n"
                "    output.write(json.dumps([name, *args]) + '\\n')\n"
                "if name == 'sudo':\n"
                "    if args == ['-k', '-n', 'true']: sys.exit(1)\n"
                "    if args == ['--version'] and os.environ['TEST_DISTRO'] == 'ubuntu26':\n"
                "        print('sudo-rs 0.2.13')\n"
                "        sys.exit(0)\n"
                "    if args == ['-v']: sys.exit(0)\n"
                "    sys.exit(subprocess.call(args))\n"
                "if name == 'curl':\n"
                "    print(os.environ['TEST_BREW_INSTALL'])\n"
                "    sys.exit(0)\n"
                "if name in ('dnf', 'pacman', 'apt-get', 'brew'):\n"
                "    for tool in ('ansible-pull', 'git'):\n"
                "        target = pathlib.Path(sys.argv[0]).parent / tool\n"
                "        if not target.exists(): target.symlink_to(pathlib.Path(sys.argv[0]).resolve())\n"
            )
            shim.chmod(0o755)
            for tool in ("id", "uname", "sudo", "dnf", "pacman", "apt-get", "curl"):
                (binaries / tool).symlink_to("shim")
            prefixes = {"arm64": base / "opt/homebrew", "intel": base / "usr/local"}
            if brew_location == "path":
                (binaries / "brew").symlink_to("shim")
            elif brew_location in prefixes:
                candidate = prefixes[brew_location] / "bin/brew"
                candidate.parent.mkdir(parents=True)
                candidate.symlink_to(shim)
            install_code = (
                "from pathlib import Path; "
                f"target = Path({str(prefixes['arm64'] / 'bin/brew')!r}); "
                "target.parent.mkdir(parents=True); "
                f"target.symlink_to({str(shim)!r})"
            )
            installer = f"{shlex.quote(sys.executable)} -c {shlex.quote(install_code)}"
            for tool in ("env", "mkdir", "dirname", "touch", "grep", "sed", "tail"):
                (binaries / tool).symlink_to(shutil.which(tool))
            if installed:
                (binaries / "ansible-pull").symlink_to("shim")
            if not missing_git:
                (binaries / "git").symlink_to("shim")
            # Point only the release-file probes at fixture files.
            script = (ROOT / "bootstrap.sh").read_text()
            for prefix, fixture in (("/opt/homebrew", prefixes["arm64"]),
                                    ("/usr/local", prefixes["intel"])):
                script = script.replace(prefix, str(fixture))
            for name in ("arch", "fedora"):
                marker = base / f"{name}-release"
                if distro == name:
                    marker.touch()
                script = script.replace(f"/etc/{name}-release", str(marker))
            os_release = base / "os-release"
            os_release.write_text("ID=" + ("ubuntu" if distro == "ubuntu26" else distro) + "\n")
            script = script.replace("/etc/os-release", str(os_release))
            sudo_ws = base / "sudo.ws"
            if sudo_ws_installed:
                sudo_ws.symlink_to(binaries / "sudo")
            script = script.replace("/usr/bin/sudo.ws", str(sudo_ws))
            bootstrap = base / "bootstrap.sh"
            bootstrap.write_text(script)
            result = subprocess.run(
                [shutil.which("bash"), str(bootstrap), *forwarded, *arguments],
                env=dict(os.environ, PATH=str(binaries), TEST_LOG=str(log),
                         TEST_PASSWORD="1" if password else "0", TEST_DISTRO=distro,
                         TEST_BREW_INSTALL=installer,
                         TEST_ROOT="1" if root else "0", HOME=str(base / "home")),
                capture_output=True, text=True, timeout=30,
            )
            if success:
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            else:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Homebrew cannot run as root", result.stderr)
            if arguments:
                self.assertIn("nvidia_enabled: false", (base / "home/.config/vm-setup/vars.yml").read_text())
            return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def test_fedora_bootstrap_and_forwarded_arguments(self):
        calls = self.bootstrap("fedora")
        self.assertEqual(calls[0], ["dnf", "install", "-y", "ansible-core", "git",
                                    "/usr/bin/curl", "ca-certificates", "python3-libdnf5"])
        self.assertEqual(calls[-1][-5:], ["--tags", "dnf,gh", "-e", "upgrade=false", "local.yml"])
        self.assertIn("--full", calls[-1])

    def test_existing_tools_skip_bootstrap_packages(self):
        self.assertEqual([call[0] for call in self.bootstrap("fedora", installed=True)],
                         ["ansible-pull"])

    def test_missing_git_installs_prerequisites(self):
        self.assertEqual(self.bootstrap("fedora", installed=True, missing_git=True)[0][0], "dnf")

    def test_password_and_become_argument(self):
        calls = self.bootstrap("fedora", password=True)
        self.assertIn(["sudo", "dnf", "install", "-y", "ansible-core", "git",
                       "/usr/bin/curl", "ca-certificates", "python3-libdnf5"], calls)
        self.assertIn("--ask-become-pass", calls[-1])

    def test_ubuntu26_installs_sudo_ws_when_sudo_rs_needs_a_password(self):
        calls = self.bootstrap("ubuntu26", installed=True, password=True)
        self.assertIn(["apt-get", "install", "-y", "sudo"], calls)
        self.assertIn("--ask-become-pass", calls[-1])

        calls = self.bootstrap("ubuntu26", installed=True, password=True, sudo_ws_installed=True)
        self.assertFalse(any(call[0] == "apt-get" for call in calls))
        self.assertIn("--ask-become-pass", calls[-1])

    def test_existing_distribution_bootstraps(self):
        for distro, manager in (("debian", "apt-get"), ("arch", "pacman")):
            with self.subTest(distro=distro):
                calls = self.bootstrap(distro)
                self.assertEqual(calls[0][0], manager)
                self.assertEqual(calls[-1][0], "ansible-pull")

    def test_macos_bootstrap_uses_homebrew_without_sudo(self):
        calls = self.bootstrap("macos")
        self.assertEqual(calls[0], ["brew", "install", "ansible", "git"])
        self.assertNotIn("--ask-become-pass", calls[-1])
        self.assertFalse(any(call[0] == "sudo" for call in calls))

    def test_macos_existing_prerequisites(self):
        self.assertEqual([call[0] for call in self.bootstrap("macos", installed=True)],
                         ["ansible-pull"])
        self.assertEqual(self.bootstrap("macos", installed=True, missing_git=True)[0][0], "brew")

    def test_macos_rejects_root(self):
        self.assertEqual(self.bootstrap("macos", root=True, success=False), [])

    def test_macos_discovers_both_homebrew_prefixes(self):
        for location in ("arm64", "intel"):
            with self.subTest(location=location):
                self.assertEqual(self.bootstrap("macos", brew_location=location)[0],
                                 ["brew", "install", "ansible", "git"])

    def test_macos_installs_missing_homebrew(self):
        calls = self.bootstrap("macos", brew_location="missing")
        self.assertEqual(calls[0], ["sudo", "-v"])
        self.assertEqual(calls[1], ["curl", "-fsSL", "https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh"])
        self.assertEqual(calls[2], ["brew", "install", "ansible", "git"])
        self.assertEqual(calls[-1][0], "ansible-pull")

    def test_empty_arguments_work_with_bash_32(self):
        for distro in ("macos", "debian"):
            with self.subTest(distro=distro):
                self.assertEqual(self.bootstrap(distro, installed=True, forwarded=())[-1][-1], "local.yml")

    def test_remember_flags_work_with_bsd_sed(self):
        calls = self.bootstrap("macos", installed=True, arguments=("--nvidia", "--no-nvidia"))
        self.assertNotIn("--nvidia", calls[-1])
        self.assertNotIn("--no-nvidia", calls[-1])


class DistributionTasks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="vm-setup-routing-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.log = self.base / "tasks.jsonl"
        plugins = self.base / "action_plugins"
        plugins.mkdir()
        (plugins / "record.py").write_text(
            "import json, os\n"
            "from ansible.plugins.action import ActionBase\n"
            "class ActionModule(ActionBase):\n"
            "    def run(self, tmp=None, task_vars=None):\n"
            "        environment = {}\n"
            "        self._compute_environment_string(raw_environment_out=environment)\n"
            "        with open(os.environ['TEST_LOG'], 'a') as output:\n"
            "            output.write(json.dumps(dict(name=self._task.name, become=self._task.become, environment=environment, **self._task.args)) + '\\n')\n"
            "        arguments = self._task.args['arguments']\n"
            "        argv = arguments.get('argv', []) if isinstance(arguments, dict) else []\n"
            "        if argv and argv[0].endswith('/brew'):\n"
            "            if 'outdated' in argv:\n"
            "                data = json.loads(os.environ.get('TEST_BREW_OUTDATED', '{}'))\n"
            "                return dict(changed=False, rc=0, stdout=json.dumps(dict(formulae=data.get('formulae', []), casks=data.get('casks', []))))\n"
            "            packages = json.loads(os.environ.get('TEST_BREW_INSTALLED', '[]'))\n"
            "            return dict(changed=False, rc=0, stdout='\\n'.join(packages), stdout_lines=packages)\n"
            "        if arguments == 'colima status':\n"
            "            return dict(changed=False, rc=int(os.environ.get('TEST_COLIMA_RC', '0')))\n"
            "        if arguments == 'systemctl is-active --quiet docker.service':\n"
            "            return dict(changed=False, rc=int(os.environ['TEST_DOCKER_STATUS']))\n"
            "        if self._task.args['module'] == 'ansible.builtin.slurp':\n"
            "            return dict(changed=False, content=os.environ['TEST_DOCKER_DAEMON'])\n"
            "        if isinstance(arguments, dict) and arguments.get('path') == '/usr/bin/mtr':\n"
            "            return dict(changed=False, stat=dict(executable=os.environ['TEST_MTR_INSTALLED'] == '1'))\n"
            "        if isinstance(arguments, dict) and arguments.get('path') == '/usr/bin/rustup':\n"
            "            return dict(changed=False, stat=dict(executable=os.environ['TEST_RUSTUP_INSTALLED'] == '1'))\n"
            "        if self._task.args['module'] == 'ansible.builtin.tempfile':\n"
            "            return dict(changed=False, path=os.path.join(os.path.dirname(os.environ['TEST_LOG']), 'release-stage'))\n"
            "        if self._task.args['module'] == 'ansible.builtin.uri':\n"
            "            if '/lazygit/' in arguments['url']:\n"
            "                return dict(changed=False, location='https://github.com/jesseduffield/lazygit/releases/tag/v0.55.1')\n"
            "            if '/lazydocker/' in arguments['url']:\n"
            "                return dict(changed=False, location='https://github.com/jesseduffield/lazydocker/releases/tag/v0.25.2')\n"
            "            if '/starship/starship/' in arguments['url']:\n"
            "                return dict(changed=False, location='https://github.com/starship/starship/releases/tag/v1.27.0')\n"
            "            if '/rtk-ai/rtk/' in arguments['url']:\n"
            "                return dict(changed=False, location='https://github.com/rtk-ai/rtk/releases/tag/v1.3.0')\n"
            "            if '/mikefarah/yq/' in arguments['url']:\n"
            "                return dict(changed=False, location='https://github.com/mikefarah/yq/releases/tag/v4.48.1')\n"
            "            if '/rhysd/actionlint/' in arguments['url']:\n"
            "                return dict(changed=False, location='https://github.com/rhysd/actionlint/releases/tag/v1.7.12')\n"
            "            if '/wagoodman/dive/' in arguments['url']:\n"
            "                return dict(changed=False, location='https://github.com/wagoodman/dive/releases/tag/v0.13.1')\n"
            "            if '/watchexec/watchexec/' in arguments['url']:\n"
            "                return dict(changed=False, location='https://github.com/watchexec/watchexec/releases/tag/v2.9.1')\n"
            "            return dict(changed=False, location='https://github.com/ryanoasis/nerd-fonts/releases/tag/v3.4.0')\n"
            "        if self._task.args['module'] == 'ansible.builtin.get_url':\n"
            "            if self._task.name == 'Download font archives' and os.environ['TEST_EMPTY_FONT_RESPONSE'] == '1':\n"
            "                marker = os.path.join(os.path.dirname(os.environ['TEST_LOG']), 'empty-download')\n"
            "                if not os.path.exists(marker):\n"
            "                    open(marker, 'w').close()\n"
            "                    return dict(changed=False, size=0)\n"
            "            return dict(changed=False, size=1024)\n"
            "        if isinstance(arguments, str) and arguments.endswith('/lazygit --version'):\n"
            "            return dict(changed=False, rc=0 if os.environ['TEST_LAZYGIT_INSTALLED'] == '1' else 1)\n"
            "        if isinstance(arguments, str) and arguments.endswith('/yq --version'):\n"
            "            return dict(changed=False, rc=0 if os.environ['TEST_YQ_INSTALLED'] == '1' else 1, stdout='yq version')\n"
            "        if argv and argv[0].endswith('/lazydocker') and argv[1:] == ['--version']:\n"
            "            version = os.environ['TEST_LAZYDOCKER_VERSION']\n"
            "            return dict(changed=False, rc=0 if version else 127, stdout=f'Version: {version}\\nBuildSource: binaryRelease')\n"
            "        if argv and argv[0].endswith('/starship') and argv[1:] == ['--version']:\n"
            "            version = os.environ['TEST_STARSHIP_VERSION']\n"
            "            return dict(changed=False, rc=0 if version else 127, stdout=f'starship {version}\\nbranch:master')\n"
            "        if argv and argv[0].endswith('/watchexec') and argv[1:] == ['--version']:\n"
            "            version = os.environ['TEST_WATCHEXEC_VERSION']\n"
            "            return dict(changed=False, rc=0 if version else 127, stdout=f'watchexec {version} (2987087c 2026-12-10) +pid1')\n"
            "        if argv and argv[0] in ('actionlint', 'dive') and argv[1:] == ['--version']:\n"
            "            return dict(changed=False, rc=0 if argv[0] in json.loads(os.environ['TEST_RELEASE_INSTALLED']) else 127)\n"
            "        if argv and argv[0].endswith('/pnpm') and 'list' in argv:\n"
            "            return dict(changed=False, rc=0, stdout='[]')\n"
            "        if self._task.args['module'] == 'ansible.builtin.command' and str(self._task.args['arguments']).startswith('rpm -qa '):\n"
            "            packages = json.loads(os.environ.get('TEST_INSTALLED_RPMS', '[]'))\n"
            "            return dict(changed=False, rc=0, stdout='\\n'.join(packages), stdout_lines=packages)\n"
            "        return dict(changed=False, rc=0, stdout='there is nothing to do',\n"
            "                    stderr='All snaps up to date', content='e30=')\n"
        )
        for source in [ROOT / "local.yml", *ROOT.glob("tasks/*.yml")]:
            data = yaml.safe_load(source.read_text())
            self.record_mutations(data)
            if source.name == "local.yml":
                data[0]["gather_facts"] = False
                data[0]["vars_files"] = [str(ROOT / "vars/main.yml")]
            target = self.base / source.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(yaml.safe_dump(data, sort_keys=False))

    def record_mutations(self, data):
        if isinstance(data, list):
            for item in data:
                self.record_mutations(item)
        elif isinstance(data, dict):
            for key in list(data):
                if key.startswith("ansible.builtin.") and key not in (
                    "ansible.builtin.import_tasks", "ansible.builtin.assert",
                    "ansible.builtin.debug", "ansible.builtin.include_vars",
                ):
                    arguments = data.pop(key)
                    data["record"] = {"module": key, "arguments": arguments}
                    if "args" in data:
                        data["record"]["extra_arguments"] = data.pop("args")
                elif key in ("tasks", "block", "rescue", "always"):
                    self.record_mutations(data[key])

    def playbook(self, distro="Fedora", *, tags="dnf,snap,docker,gh,nvidia", success=True,
                 installed_rpms=(), architecture="x86_64", failure_message=None,
                 brew_installed=(), brew_outdated=None, colima_rc=0,
                 docker_status=0, docker_daemon=None,
                 lazygit_installed=True, lazydocker_version="", yq_installed=True, mtr_installed=False,
                 rustup_installed=False, release_installed=("actionlint", "dive"),
                 starship_version="", watchexec_version="", rtk_version="", rtk_edition="", empty_font_response=False,
                 gather_facts=False, distribution_release="noble", **variables):
        facts = {
            "distribution": distro,
            "os_family": {"Fedora": "RedHat", "Archlinux": "Archlinux", "MacOSX": "Darwin"}.get(distro, "Debian"),
            "distribution_version": "44" if distro == "Fedora" else "24.04",
            "distribution_major_version": "44" if distro == "Fedora" else "24",
            "distribution_release": distribution_release, "architecture": architecture,
            "kernel": "test-kernel", "user_id": "dev", "service_mgr": "launchd" if distro == "MacOSX" else "systemd",
        }
        settings = dict(ansible_facts=facts, home=str(self.base / "home"),
                        machine_vars_file=str(self.base / "missing-vars.yml"),
                        is_wsl=False, upgrade=True, nvidia_enabled=True)
        settings.update(variables)
        if gather_facts:
            settings.pop("ansible_facts")
            settings["ansible_python_interpreter"] = sys.executable
            play = self.base / "local.yml"
            data = yaml.safe_load(play.read_text())
            data[0]["gather_facts"] = True
            play.write_text(yaml.safe_dump(data, sort_keys=False))
        result = subprocess.run(
            ["ansible-playbook", "-i", "localhost,", str(self.base / "local.yml"),
             "--tags", tags, "-e", json.dumps(settings)],
            env=dict(os.environ, TEST_LOG=str(self.log), ANSIBLE_NOCOLOR="1",
                     TEST_INSTALLED_RPMS=json.dumps(installed_rpms),
                     TEST_BREW_INSTALLED=json.dumps(brew_installed),
                     TEST_BREW_OUTDATED=json.dumps(brew_outdated or {}),
                     TEST_COLIMA_RC=str(colima_rc), HOMEBREW_PREFIX="",
                     TEST_DOCKER_STATUS=str(docker_status),
                     TEST_DOCKER_DAEMON=base64.b64encode(json.dumps(docker_daemon or {}).encode()).decode(),
                     TEST_LAZYGIT_INSTALLED="1" if lazygit_installed else "0",
                     TEST_LAZYDOCKER_VERSION=lazydocker_version,
                     TEST_STARSHIP_VERSION=starship_version,
                     TEST_WATCHEXEC_VERSION=watchexec_version,
                     RTK_VERSION=rtk_version, RTK_EDITION=rtk_edition,
                     TEST_EMPTY_FONT_RESPONSE="1" if empty_font_response else "0",
                     TEST_YQ_INSTALLED="1" if yq_installed else "0",
                     TEST_MTR_INSTALLED="1" if mtr_installed else "0",
                     TEST_RUSTUP_INSTALLED="1" if rustup_installed else "0",
                     TEST_RELEASE_INSTALLED=json.dumps(release_installed),
                     ANSIBLE_HOME=str(self.base / "ansible")),
            capture_output=True, text=True, timeout=120,
        )
        output = result.stdout + result.stderr
        if success:
            self.assertEqual(result.returncode, 0, output)
        else:
            self.assertNotEqual(result.returncode, 0, output)
            self.assertIn(failure_message, output)
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_real_fact_gathering_before_environment_is_evaluated(self):
        calls = self.playbook(tags="all", gather_facts=True, nvidia_enabled=False)
        environment = next(call["environment"] for call in calls
                           if call["name"] == "Create ~/.local/bin")
        pnpm_directory = "Library/pnpm" if sys.platform == "darwin" else ".local/share/pnpm"
        pnpm_home = str(self.base / "home" / pnpm_directory)
        self.assertEqual(environment["PNPM_HOME"], pnpm_home)
        self.assertTrue(environment["PATH"].startswith(
            f"{self.base}/home/.local/bin:{pnpm_home}/bin:"))
        self.assertEqual(environment["HOMEBREW_NO_AUTO_UPDATE"], "1")

    def test_environment_paths_on_every_distribution(self):
        systems = [(name, "x86_64") for name in ("Ubuntu", "Debian", "Archlinux", "Fedora")]
        systems += [("MacOSX", "arm64"), ("MacOSX", "x86_64")]
        for distro, architecture in systems:
            with self.subTest(distro=distro, architecture=architecture):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="gh", architecture=architecture)
                pnpm_directory = "Library/pnpm" if distro == "MacOSX" else ".local/share/pnpm"
                pnpm_home = str(self.base / "home" / pnpm_directory)
                search_path = f"{self.base}/home/.local/bin:{pnpm_home}/bin:"
                if distro == "MacOSX":
                    prefix = "/opt/homebrew" if architecture == "arm64" else "/usr/local"
                    search_path += f"{prefix}/bin:{prefix}/sbin:{prefix}/opt/libpq/bin:"
                expected = dict(PNPM_HOME=pnpm_home, PATH=search_path + os.environ["PATH"],
                                HOMEBREW_NO_AUTO_UPDATE="1")
                self.assertTrue(calls)
                for call in calls:
                    self.assertEqual({key: call["environment"].get(key) for key in expected},
                                     expected, call["name"])
                    if str(call["arguments"]).startswith("pacman "):
                        self.assertEqual(call["environment"]["LC_ALL"], "C")

    def test_shell_tools_on_every_distribution(self):
        systems = [("Ubuntu", "apt", "x86_64"), ("Debian", "apt", "x86_64"),
                   ("Archlinux", "pacman", "x86_64"), ("Fedora", "dnf", "x86_64"),
                   ("MacOSX", "brew", "arm64"), ("MacOSX", "brew", "x86_64")]
        for distro, tag, architecture in systems:
            with self.subTest(distro=distro, architecture=architecture):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags=f"{tag},shell", architecture=architecture)
                if tag == "brew":
                    fish_prefix = "/opt/homebrew" if architecture == "arm64" else "/usr/local"
                    packages = [name for call in calls if call["name"] == "Install Homebrew packages"
                                for name in call["arguments"]["argv"][3:]]
                else:
                    fish_prefix = "/usr"
                    arguments = next(call["arguments"] for call in calls
                                     if call["name"] == f"Install {tag} packages")
                    packages = arguments["argv"][4:] if tag == "pacman" else arguments["name"]
                self.assertTrue({"fish", "kitty", "fzf", "zoxide", "direnv"}.issubset(packages))
                names = [call["name"] for call in calls]
                self.assertIn("Install Fish paths and interactive integrations", names)
                self.assertIn("Select the Kitty palette and shell", names)
                kitty_settings = next(call["arguments"]["block"] for call in calls
                                      if call["name"] == "Select the Kitty palette and shell")
                self.assertIn(f"shell {fish_prefix}/bin/fish --login", kitty_settings.splitlines())
                self.assertIn("Enable fzf key bindings in bash", names)
                self.assertIn("Enable zoxide in bash", names)
                self.assertEqual("Enable fzf key bindings in zsh" in names, distro == "MacOSX")
                self.assertEqual("Enable zoxide in zsh" in names, distro == "MacOSX")
                hooks = {Path(call["arguments"]["path"]).name: call["arguments"]["block"]
                         for call in calls if call["name"] == "Enable direnv in interactive shells"}
                self.assertEqual(set(hooks), {".bashrc", ".zshrc"} if distro == "MacOSX" else {".bashrc"})
                self.assertIn("direnv hook bash", hooks[".bashrc"])
                if distro == "MacOSX":
                    self.assertIn("direnv hook zsh", hooks[".zshrc"])

    def test_required_cli_packages_on_every_distribution(self):
        systems = [("Ubuntu", "apt", "sqlite3", "openssh-client", "x86_64"),
                   ("Debian", "apt", "sqlite3", "openssh-client", "x86_64"),
                   ("Archlinux", "pacman", "sqlite", "openssh", "x86_64"),
                   ("Fedora", "dnf", "sqlite", "openssh-clients", "x86_64"),
                   ("MacOSX", "brew", "sqlite", "openssh", "arm64"),
                   ("MacOSX", "brew", "sqlite", "openssh", "x86_64")]
        network_packages = {
            "apt": {"bind9-dnsutils", "lsof", "iptables", "mtr-tiny", "ufw", "fail2ban", "net-tools"},
            "pacman": {"bind", "lsof", "mtr", "ufw", "fail2ban", "net-tools"},
            "dnf": {"bind-utils", "lsof", "iptables-nft", "mtr", "ufw", "fail2ban-server", "net-tools"},
            "brew": {"mtr", "fail2ban"},
        }
        toolchain_packages = {
            "apt": {"golang-go", "rustc", "cargo"},
            "pacman": {"go", "rust"},
            "dnf": {"golang", "rust", "cargo"},
            "brew": {"go", "rust"},
        }
        for distro, tag, sqlite, ssh, architecture in systems:
            with self.subTest(distro=distro, architecture=architecture):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags=tag, architecture=architecture)
                packages = []
                for call in calls:
                    if call["name"] == "Install Homebrew packages":
                        packages += call["arguments"]["argv"][3:]
                    elif call["name"] in (f"Install {tag} packages", "Install prerequisites"):
                        args = call["arguments"]
                        packages += (shlex.split(args) if isinstance(args, str)
                                     else args.get("name", args.get("argv", [])))
                shellcheck_package = "ShellCheck" if tag == "dnf" else "shellcheck"
                required = {
                    "tmux", "micro", sqlite, ssh, "wget", "git", "git-delta",
                    shellcheck_package, "shfmt", "just", "fastfetch",
                }
                self.assertTrue(required.issubset(packages), packages)
                self.assertTrue({"curl", "/usr/bin/curl"}.intersection(packages), packages)
                self.assertTrue(network_packages[tag].issubset(packages), packages)
                self.assertTrue(toolchain_packages[tag].issubset(packages), packages)
                if tag == "brew":
                    self.assertFalse({"iptables", "iptables-nft", "ufw", "net-tools"}.intersection(packages), packages)

    def test_fastfetch_ppa_only_for_ubuntu_noble_when_selected(self):
        for distro, release, excludes, add_ppa in (
            ("Ubuntu", "noble", [], True),
            ("Ubuntu", "noble", ["fastfetch"], False),
            ("Ubuntu", "resolute", [], False),
            ("Debian", "trixie", [], False),
        ):
            with self.subTest(distro=distro, release=release, excludes=excludes):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="apt", distribution_release=release,
                                      apt_packages_exclude=excludes)
                install = next(call["arguments"] for call in calls if call["name"] == "Install apt packages")
                ppas = [call for call in calls if call["module"] == "ansible.builtin.deb822_repository"]
                self.assertEqual("fastfetch" in install["name"], "fastfetch" not in excludes)
                self.assertEqual(len(ppas), int(add_ppa))
                self.assertEqual(int(install["cache_valid_time"]), 0 if add_ppa else 3600)
                if add_ppa:
                    self.assertEqual(ppas[0]["arguments"]["suites"], "noble")
                    self.assertTrue(install["update_cache"])

    def test_preserve_existing_mtr_on_debian_and_arch(self):
        for distro, tag, package in (("Debian", "apt", "mtr-tiny"), ("Archlinux", "pacman", "mtr")):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags=tag, mtr_installed=True)
                arguments = next(call["arguments"] for call in calls
                                 if call["name"] == f"Install {tag} packages")
                packages = arguments["argv"][4:] if tag == "pacman" else arguments["name"]
                self.assertIn("ufw", packages)
                self.assertNotIn(package, packages)

    def test_debian_chromium_respects_apt_exclusions(self):
        calls = self.playbook("Debian", tags="apt", apt_packages_exclude=["chromium"])
        packages = next(call["arguments"]["name"] for call in calls
                        if call["name"] == "Install apt packages")
        self.assertNotIn("chromium", packages)

    def test_system_rustup_supplies_rust_on_apt_and_pacman(self):
        systems = [("Ubuntu", "apt", "golang-go", {"rustc", "cargo"}),
                   ("Debian", "apt", "golang-go", {"rustc", "cargo"}),
                   ("Archlinux", "pacman", "go", {"rust"})]
        for distro, tag, go_package, rust_packages in systems:
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags=tag, rustup_installed=True)
                arguments = next(call["arguments"] for call in calls
                                 if call["name"] == f"Install {tag} packages")
                packages = arguments["argv"][4:] if tag == "pacman" else arguments["name"]
                self.assertIn(go_package, packages)
                self.assertTrue(rust_packages.isdisjoint(packages), packages)

    def test_default_uv_tools_on_linux_and_macos(self):
        excluded_packages = {"fastapi", "polars", "polars-cli", "typer", "uvicorn"}
        for distro in ("Ubuntu", "MacOSX"):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="uv")
                installs = [call["arguments"] for call in calls
                            if call["name"] == "Install uv tools"]
                self.assertIn(f"{self.base}/home/.local/bin/uv tool install visidata", installs)
                self.assertIn(f"{self.base}/home/.local/bin/uv tool install harlequin --python 3.13", installs)
                self.assertIn(f"{self.base}/home/.local/bin/uv tool install ansible-lint --python 3.13", installs)
                packages = {shlex.split(command)[3].partition("[")[0] for command in installs}
                self.assertEqual(packages & excluded_packages, set())

    def test_fedora_routing_and_native_packages(self):
        calls = self.playbook(dnf_packages_exclude=["texlive-scheme-full", "bat", "kitty"])
        self.assertFalse(any(call["module"].endswith((".apt", ".deb822_repository")) for call in calls))
        self.assertFalse(any("pacman" in str(call["arguments"]) for call in calls))
        packages = next(call["arguments"]["name"] for call in calls if call["name"] == "Install dnf packages")
        self.assertNotIn("texlive-scheme-full", packages)
        self.assertNotIn("bat", packages)
        self.assertNotIn("kitty", packages)
        self.assertNotIn("Select the Kitty palette and shell", [call["name"] for call in calls])
        self.assertTrue({"ffmpeg-free", "postgresql", "du-dust", "chromium"}.issubset(packages))
        self.assertTrue(any(call["arguments"].get("name") == "gh" for call in calls if isinstance(call["arguments"], dict)))
        snaps = [call["arguments"] for call in calls if call["name"] == "Install snaps"]
        self.assertEqual(snaps, ["snap install drawio"])
        self.assertTrue(any(call["arguments"].get("dest") == "/snap" for call in calls if isinstance(call["arguments"], dict)))
        upgrades = [call for call in calls if call["name"] == "Upgrade installed dnf packages"]
        self.assertEqual(len(upgrades), 1)
        self.assertEqual(upgrades[0]["arguments"]["state"], "latest")

    def test_fedora_upgrade_and_nvidia_disabled(self):
        calls = self.playbook(upgrade=False, nvidia_enabled=False)
        self.assertNotIn("Upgrade installed dnf packages", [call["name"] for call in calls])
        self.assertNotIn("Refresh snaps", [call["name"] for call in calls])
        self.assertFalse(any("nvidia" in str(call).lower() for call in calls))

    def test_fedora_nvidia_and_wsl(self):
        for wsl in (False, True):
            with self.subTest(wsl=wsl):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(is_wsl=wsl)
                names = [call["name"] for call in calls]
                self.assertEqual("Install NVIDIA driver" in names, not wsl)
                self.assertEqual("Install kernel headers for the NVIDIA kernel module" in names, not wsl)
                self.assertIn("Install CUDA toolkit", names)
                self.assertIn("Install NVIDIA Container Toolkit and nvtop", names)
                urls = [call["arguments"]["url"] for call in calls if call["module"].endswith(".get_url")]
                self.assertIn("https://developer.download.nvidia.com/compute/cuda/repos/fedora44/x86_64/cuda-fedora44.repo", urls)

    def test_nvidia_runtime_restarts_only_running_docker(self):
        for status in (0, 1, 3, 4):
            with self.subTest(status=status):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(tags="nvidia", docker_status=status,
                                      docker_daemon={"labels": ["source=nvidia-container-runtime"]})
                names = [call["name"] for call in calls]
                self.assertIn("Register the NVIDIA runtime with Docker", names)
                self.assertEqual("Restart Docker to load the NVIDIA runtime" in names, status == 0)

    def test_existing_nvidia_runtime_keeps_docker_config(self):
        calls = self.playbook(tags="nvidia", docker_daemon={
            "runtimes": {"nvidia": {"path": "/opt/nvidia/bin/nvidia-container-runtime"}},
        })
        names = [call["name"] for call in calls]
        self.assertNotIn("Register the NVIDIA runtime with Docker", names)
        self.assertNotIn("Check whether Docker is running", names)

    def test_dnf_tag_is_isolated(self):
        calls = self.playbook(tags="dnf")
        self.assertIn("Install dnf packages", [call["name"] for call in calls])
        self.assertFalse(any(call["module"].endswith(".get_url") for call in calls))

    def test_fedora_cuda_rejects_unsupported_architecture(self):
        calls = self.playbook(tags="nvidia", architecture="aarch64", success=False,
                              failure_message="Fedora NVIDIA/CUDA setup currently requires x86_64.")
        self.assertFalse(any(call["module"].endswith(".get_url") for call in calls))

    def test_docker_cleanup_does_not_remove_virtual_providers(self):
        calls = self.playbook(tags="docker", installed_rpms=["container-selinux", "podman-docker"])
        removals = [call["arguments"]["name"] for call in calls
                    if call["name"] == "Remove distro packages that conflict with Docker Engine"]
        self.assertEqual(removals, [["podman-docker"]])

    def test_existing_distributions_do_not_run_fedora_tasks(self):
        for distro in ("Ubuntu", "Debian", "Archlinux"):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="apt,pacman,snap,docker,gh,nvidia")
                self.assertFalse(any(call["module"].endswith(".dnf") for call in calls))
                self.assertFalse(any("Fedora" in call["name"] for call in calls))

    def test_macos_full_routing_on_both_architectures(self):
        for architecture, prefix in (("arm64", "/opt/homebrew"), ("x86_64", "/usr/local")):
            with self.subTest(architecture=architecture):
                self.log.unlink(missing_ok=True)
                calls = self.playbook("MacOSX", tags="all", architecture=architecture,
                                      brew_packages_exclude=["texlive"], brew_casks_exclude=["drawio"])
                self.assertFalse(any(call["become"] for call in calls))
                self.assertFalse(any(call["module"].endswith((".apt", ".dnf", ".user", ".systemd_service")) for call in calls))
                self.assertFalse(any("nvidia" in str(call).lower() for call in calls))
                brew_installs = [call["arguments"]["argv"] for call in calls
                                 if call["name"] == "Install Homebrew packages"]
                self.assertTrue(all(argv[0] == prefix + "/bin/brew" for argv in brew_installs))
                formulae = [name for argv in brew_installs if "--formula" in argv for name in argv[3:]]
                casks = [name for argv in brew_installs if "--cask" in argv for name in argv[3:]]
                self.assertNotIn("texlive", formulae)
                self.assertNotIn("drawio", casks)
                self.assertTrue({"fish", "libpq", "fd", "gh", "rclone", "lazydocker", "lazygit", "colima", "docker-compose"}.issubset(formulae))
                self.assertEqual(set(casks), {"kitty", "inkscape", "ungoogled-chromium"})
                names = [call["name"] for call in calls]
                self.assertIn("Enable starship in zsh", names)
                self.assertIn("Enable fzf key bindings in zsh", names)
                self.assertNotIn("Rebuild the font cache", names)
                font_paths = [call["arguments"]["path"] for call in calls if call["name"] == "Create font directories"]
                self.assertTrue(all("/Library/Fonts/NerdFonts/" in path for path in font_paths))
                self.assertTrue(any("Library/pnpm/bin/pnpm" in str(call) for call in calls))

    def test_macos_upgrades_only_selected_outdated_packages(self):
        calls = self.playbook("MacOSX", tags="brew", brew_packages=["jq", "fd"],
                              brew_casks=["drawio"], brew_installed=["jq", "drawio"],
                              brew_outdated={"formulae": [{"name": "jq"}, {"name": "unmanaged"}],
                                             "casks": [{"name": "drawio"}]})
        installs = [call["arguments"]["argv"][3:] for call in calls if call["name"] == "Install Homebrew packages"]
        self.assertIn(["fd"], installs)
        upgrades = [call["arguments"]["argv"][3:] for call in calls if call["name"] == "Upgrade outdated Homebrew packages"]
        self.assertEqual(upgrades, [["jq"], ["drawio"]])

    def test_macos_no_upgrades_and_existing_packages(self):
        calls = self.playbook("MacOSX", tags="brew", upgrade=False,
                              brew_packages=["jq"], brew_casks=[],
                              brew_installed=["ca-certificates", "curl", "git", "gnu-tar", "xz", "jq"])
        names = [call["name"] for call in calls]
        self.assertNotIn("Update Homebrew metadata", names)
        self.assertNotIn("List outdated Homebrew packages", names)
        self.assertNotIn("Install Homebrew packages", names)

    def test_macos_component_tags_and_colima_start(self):
        components = [(name, name) for name in
                      ("gh", "rclone", "lazydocker", "lazygit", "yq", "actionlint", "dive", "watchexec")]
        for tag, package in [*components, ("docker", "colima")]:
            with self.subTest(tag=tag):
                self.log.unlink(missing_ok=True)
                calls = self.playbook("MacOSX", tags=tag, colima_rc=1)
                installs = [name for call in calls if call["name"] == "Install Homebrew packages"
                            for name in call["arguments"]["argv"][3:]]
                self.assertIn(package, installs)
                self.assertNotIn("ffmpeg", installs)
                self.assertEqual(any(call["name"] == "Start Colima" for call in calls), tag == "docker")

    def test_lazygit_linux_releases_on_every_distribution(self):
        for distro in ("Ubuntu", "Debian", "Archlinux", "Fedora"):
            for architecture, release_arch in (("x86_64", "x86_64"), ("aarch64", "arm64")):
                with self.subTest(distro=distro, architecture=architecture):
                    self.log.unlink(missing_ok=True)
                    calls = self.playbook(distro, tags="lazygit", architecture=architecture)
                    archive = next(call for call in calls if call["name"] == "Extract the Lazygit binary")
                    self.assertEqual(archive["arguments"]["src"],
                                     "https://github.com/jesseduffield/lazygit/releases/download/"
                                     f"v0.55.1/lazygit_0.55.1_Linux_{release_arch}.tar.gz")
                    self.assertEqual(archive["arguments"]["dest"], str(self.base / "home/.local/bin"))
                    self.assertEqual(archive["arguments"]["include"], ["lazygit"])
                    self.assertFalse(archive["become"])

    def test_lazygit_upgrade_false_keeps_installed_binary(self):
        calls = self.playbook(tags="lazygit", upgrade=False)
        self.assertNotIn("Extract the Lazygit binary", [call["name"] for call in calls])
        self.assertNotIn("Look up the latest Lazygit release", [call["name"] for call in calls])

    def test_lazygit_upgrade_false_still_installs_missing_binary(self):
        calls = self.playbook(tags="lazygit", upgrade=False, lazygit_installed=False)
        self.assertIn("Extract the Lazygit binary", [call["name"] for call in calls])

    def test_lazydocker_uses_published_checksums_and_archives(self):
        systems = [("Ubuntu", "x86_64", "x86_64"), ("Debian", "aarch64", "arm64"),
                   ("Archlinux", "x86_64", "x86_64"), ("Fedora", "arm64", "arm64"),
                   ("Ubuntu", "i686", "x86"), ("Debian", "armv6l", "armv6"),
                   ("Debian", "armv7l", "armv7")]
        base_url = "https://github.com/jesseduffield/lazydocker/releases/download/v0.25.2"
        binary = str(self.base / "home/.local/bin/lazydocker")
        for distro, architecture, release_arch in systems:
            with self.subTest(distro=distro, architecture=architecture):
                self.log.unlink(missing_ok=True)
                calls = {call["name"]: call["arguments"] for call in self.playbook(
                    distro, tags="lazydocker", architecture=architecture, lazydocker_version="0.25.1")}
                self.assertEqual(calls["Check installed lazydocker"]["argv"], [binary, "--version"])
                download = calls["Download and verify the lazydocker archive"]
                self.assertEqual(download["url"], f"{base_url}/lazydocker_0.25.2_Linux_{release_arch}.tar.gz?vm_setup=release-stage")
                self.assertEqual(download["checksum"], f"sha256:{base_url}/checksums.txt?vm_setup=release-stage")
                self.assertEqual(calls["Install the lazydocker binary"]["dest"], binary)

    def test_current_lazydocker_skips_archive_download(self):
        calls = self.playbook("Ubuntu", tags="lazydocker", lazydocker_version="0.25.2")
        names = [call["name"] for call in calls]
        self.assertIn("Look up the latest lazydocker release", names)
        self.assertNotIn("Create a staging directory for lazydocker", names)
        self.assertNotIn("Download and verify the lazydocker archive", names)

    def test_lazydocker_upgrade_false_keeps_installed_binary(self):
        calls = self.playbook("Ubuntu", tags="lazydocker", upgrade=False, lazydocker_version="0.25.1")
        self.assertFalse(any(call["module"].endswith((".uri", ".get_url")) for call in calls))

    def test_starship_and_rtk_use_checked_release_archives(self):
        systems = [
            ("Ubuntu", "x86_64", "x86_64-unknown-linux-musl"),
            ("Debian", "aarch64", "aarch64-unknown-linux-musl"),
            ("Archlinux", "x86_64", "x86_64-unknown-linux-musl"),
            ("Fedora", "aarch64", "aarch64-unknown-linux-musl"),
            ("MacOSX", "arm64", "aarch64-apple-darwin"),
            ("MacOSX", "x86_64", "x86_64-apple-darwin"),
        ]
        for distro, architecture, target in systems:
            with self.subTest(distro=distro, architecture=architecture):
                self.log.unlink(missing_ok=True)
                calls = {call["name"]: call for call in self.playbook(distro, tags="starship,rtk", architecture=architecture)}
                for tool, repo, tag in (("starship", "starship/starship", "v1.27.0"), ("rtk", "rtk-ai/rtk", "v1.3.0")):
                    base_url = f"https://github.com/{repo}/releases/download/{tag}"
                    archive = f"{tool}-{target}.tar.gz"
                    checksum_file = f"{archive}.sha256" if tool == "starship" else "checksums.txt"
                    download = calls[f"Download and verify the {tool} archive"]["arguments"]
                    self.assertEqual(download["url"], f"{base_url}/{archive}?vm_setup=release-stage")
                    self.assertEqual(download["checksum"], f"sha256:{base_url}/{checksum_file}?vm_setup=release-stage")
                    self.assertEqual(download["headers"], {"Cache-Control": "no-cache"})
                    install = calls[f"Install the {tool} binary"]
                    system_install = distro != "MacOSX" and tool == "starship"
                    destination = "/usr/local/bin/starship" if system_install else str(self.base / "home/.local/bin" / tool)
                    self.assertEqual(install["arguments"]["dest"], destination)
                    self.assertEqual(install["become"], system_install)

    def test_current_starship_skips_archive_download(self):
        calls = self.playbook("Ubuntu", tags="starship", starship_version="1.27.0")
        names = [call["name"] for call in calls]
        self.assertIn("Look up the latest starship release", names)
        self.assertNotIn("Download and verify the starship archive", names)
        self.assertIn("Install starship config", names)

    def test_rtk_pinned_oss_release(self):
        calls = {call["name"]: call["arguments"] for call in self.playbook(
            "Ubuntu", tags="rtk", rtk_version="v1.2.0", rtk_edition="oss")}
        self.assertNotIn("Look up the latest rtk release", calls)
        self.assertEqual(calls["Download and verify the rtk archive"]["url"],
                         "https://github.com/rtk-ai/rtk/releases/download/v1.2.0/"
                         "rtk-oss-x86_64-unknown-linux-musl.tar.gz?vm_setup=release-stage")

    def test_nerd_fonts_retries_empty_archive_and_installs_missing_fonts(self):
        fonts = self.base / "home/.local/share/fonts/NerdFonts"
        installed = fonts / "JetBrainsMono"
        installed.mkdir(parents=True)
        (installed / ".release").write_text("v3.4.0")
        calls = self.playbook("Ubuntu", tags="fonts", nerd_fonts=["JetBrainsMono", "FiraCode"],
                              empty_font_response=True)
        downloads = [call["arguments"] for call in calls if call["name"] == "Download font archives"]
        self.assertEqual(len(downloads), 2)
        self.assertEqual(downloads[0], downloads[1])
        for name in ("Extract font archives", "Record the installed release"):
            matching = [call["arguments"] for call in calls if call["name"] == name]
            self.assertEqual(len(matching), 1)
            self.assertIn("FiraCode", str(matching[0]))
        download = downloads[0]
        self.assertTrue(download["force"])
        self.assertEqual(download["dest"], str(self.base / "release-stage/FiraCode.tar.xz"))
        extract = next(call["arguments"] for call in calls if call["name"] == "Extract font archives")
        self.assertEqual(extract["src"], download["dest"])
        self.assertEqual(extract["dest"], str(fonts / "FiraCode"))

    def test_yq_linux_releases_on_every_distribution(self):
        for distro in ("Ubuntu", "Debian", "Archlinux", "Fedora"):
            for architecture, release_arch in (("x86_64", "amd64"), ("aarch64", "arm64")):
                with self.subTest(distro=distro, architecture=architecture):
                    self.log.unlink(missing_ok=True)
                    calls = self.playbook(distro, tags="yq", architecture=architecture)
                    download = next(call for call in calls if call["name"] == "Download the yq binary")
                    self.assertEqual(download["arguments"]["url"],
                                     "https://github.com/mikefarah/yq/releases/download/"
                                     f"v4.48.1/yq_linux_{release_arch}")
                    self.assertEqual(download["arguments"]["dest"], str(self.base / "home/.local/bin/yq"))
                    self.assertEqual(download["arguments"]["mode"], "0755")
                    self.assertTrue(download["arguments"]["force"])
                    self.assertFalse(download["become"])

    def test_yq_upgrade_false_keeps_installed_binary(self):
        calls = self.playbook(tags="yq", upgrade=False)
        self.assertNotIn("Download the yq binary", [call["name"] for call in calls])
        self.assertNotIn("Look up the latest yq release", [call["name"] for call in calls])

    def test_yq_upgrade_false_still_installs_missing_binary(self):
        calls = self.playbook(tags="yq", upgrade=False, yq_installed=False)
        self.assertIn("Download the yq binary", [call["name"] for call in calls])

    def test_yq_rejects_unsupported_architecture_before_download(self):
        calls = self.playbook(tags="yq", architecture="ppc64le", success=False,
                              failure_message="yq installation supports x86_64 and ARM64.")
        self.assertFalse(any(call["module"].endswith((".uri", ".get_url")) for call in calls))

    def test_actionlint_and_dive_linux_release_assets(self):
        systems = [("Ubuntu", "x86_64", "amd64"), ("Debian", "aarch64", "arm64"),
                   ("Archlinux", "x86_64", "amd64"), ("Fedora", "aarch64", "arm64")]
        tools = [("actionlint", "rhysd/actionlint", "1.7.12"), ("dive", "wagoodman/dive", "0.13.1")]
        for distro, architecture, release_arch in systems:
            with self.subTest(distro=distro, architecture=architecture):
                self.log.unlink(missing_ok=True)
                calls = {call["name"]: call for call in self.playbook(distro, tags="actionlint,dive", architecture=architecture)}
                for tool, repo, version in tools:
                    base_url = f"https://github.com/{repo}/releases/download/v{version}"
                    asset = f"{tool}_{version}"
                    download = calls[f"Download and verify the {tool} archive"]["arguments"]
                    self.assertEqual(download["url"], f"{base_url}/{asset}_linux_{release_arch}.tar.gz?vm_setup=release-stage")
                    self.assertEqual(download["checksum"], f"sha256:{base_url}/{asset}_checksums.txt?vm_setup=release-stage")
                    self.assertEqual(calls[f"Extract the {tool} binary"]["arguments"]["include"], [tool])
                    install = calls[f"Install the {tool} binary"]
                    self.assertEqual(install["arguments"]["src"], str(self.base / "release-stage" / tool))
                    self.assertEqual(install["arguments"]["dest"], str(self.base / "home/.local/bin" / tool))
                    self.assertFalse(install["become"])

    def test_actionlint_and_dive_upgrade_false_only_installs_missing_tools(self):
        calls = self.playbook(tags="actionlint,dive", upgrade=False, release_installed=("actionlint",))
        lookups = [call["arguments"]["url"] for call in calls if call["module"] == "ansible.builtin.uri"]
        self.assertEqual(lookups, ["https://github.com/wagoodman/dive/releases/latest"])
        self.assertIn("Install the dive binary", [call["name"] for call in calls])

    def test_watchexec_linux_release_assets(self):
        systems = [("Ubuntu", "x86_64", "x86_64"), ("Debian", "aarch64", "aarch64"),
                   ("Archlinux", "x86_64", "x86_64"), ("Fedora", "arm64", "aarch64")]
        base_url = "https://github.com/watchexec/watchexec/releases/download/v2.9.1"
        binary = str(self.base / "home/.local/bin/watchexec")
        for distro, architecture, target in systems:
            with self.subTest(distro=distro, architecture=architecture):
                self.log.unlink(missing_ok=True)
                calls = {call["name"]: call for call in self.playbook(
                    distro, tags="watchexec", architecture=architecture, upgrade=False)}
                self.assertEqual(calls["Check installed watchexec"]["arguments"]["argv"], [binary, "--version"])
                directory = f"watchexec-2.9.1-{target}-unknown-linux-musl"
                archive = f"{base_url}/{directory}.tar.xz"
                download = calls["Download and verify the watchexec archive"]["arguments"]
                self.assertEqual(download["url"], f"{archive}?vm_setup=release-stage")
                self.assertEqual(download["checksum"], f"sha256:{archive}.sha256?vm_setup=release-stage")
                extract = calls["Extract the watchexec binary"]["arguments"]
                self.assertEqual(extract["include"], [f"{directory}/watchexec"])
                install = calls["Install the watchexec binary"]
                self.assertEqual(install["arguments"]["src"], str(self.base / "release-stage" / directory / "watchexec"))
                self.assertEqual(install["arguments"]["dest"], binary)
                self.assertFalse(install["become"])

    def test_watchexec_upgrade_policy(self):
        for upgrade, version, download in ((True, "2.9.1", False), (True, "2.8.0", True), (False, "2.8.0", False)):
            with self.subTest(upgrade=upgrade, version=version):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(tags="watchexec", watchexec_version=version, upgrade=upgrade)
                names = [call["name"] for call in calls]
                self.assertEqual("Look up the latest watchexec release" in names, upgrade)
                self.assertEqual("Download and verify the watchexec archive" in names, download)

    def test_unsupported_distribution_fails_before_installing(self):
        self.assertEqual(self.playbook("Rocky", success=False,
                                      failure_message="Only Ubuntu, Debian, Arch Linux, Fedora and macOS are supported"), [])


class LocalTaskFiles(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="vm-setup-files-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)

    def playbook(self, task_file, *options, environment=None, **variables):
        play = self.base / "play.yml"
        play.write_text(json.dumps([{
            "hosts": "localhost",
            "connection": "local",
            "gather_facts": False,
            "vars": dict(home=str(self.base), ansible_facts={"os_family": "Darwin"}, **variables),
            "tasks": [{"ansible.builtin.import_tasks": str(ROOT / "tasks" / task_file)}],
        }]))
        result = subprocess.run(
            ["ansible-playbook", "-i", "localhost,", str(play), *options],
            env=dict(os.environ, ANSIBLE_HOME=str(self.base / "ansible"), ANSIBLE_NOCOLOR="1",
                     **(environment or {})),
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_terminal_settings_preserve_user_config_and_respect_package_selection(self):
        for directory in ("files", "templates"):
            (self.base / directory).symlink_to(ROOT / directory, target_is_directory=True)
        xdg = self.base / "config home"
        kitty = self.base / "Library/Preferences/kitty"
        kitty.mkdir(mode=0o700, parents=True)
        config = kitty / "kitty.conf"
        original = "scrollback_lines 13579\nshell /bin/bash\n"
        config.write_text(original)
        config.chmod(0o600)
        options = dict(xdg_config_home=str(xdg), homebrew_prefix="/opt/homebrew",
                       pnpm_home=str(self.base / "pnpm"), local_bin=str(self.base / ".local/bin"),
                       environment={"KITTY_CONFIG_DIRECTORY": ""})

        self.playbook("terminal.yml", terminal_packages=["kitty"], **options)
        self.assertFalse((xdg / "fish").exists())
        self.assertTrue((kitty / "vm-setup-dracula.conf").is_file())
        self.assertNotIn("/bin/fish", config.read_text())

        self.playbook("terminal.yml", terminal_packages=["fish", "kitty"], **options)
        self.assertTrue((xdg / "fish/conf.d/vm-setup.fish").is_file())
        self.assertIn("shell /opt/homebrew/bin/fish --login", config.read_text())
        rerun = self.playbook("terminal.yml", terminal_packages=["fish", "kitty"], **options)
        self.assertRegex(rerun, r"changed=0\s")

        self.playbook("terminal.yml", terminal_packages=["kitty"], **options)
        self.assertIn(original, config.read_text())
        self.assertNotIn("/bin/fish", config.read_text())
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        self.assertEqual(kitty.stat().st_mode & 0o777, 0o700)
        self.assertFalse((xdg / "kitty").exists())

        override = self.base / "kitty overrides"
        options["environment"]["KITTY_CONFIG_DIRECTORY"] = str(override)
        self.playbook("terminal.yml", terminal_packages=["kitty"], **options)
        self.assertIn("include vm-setup-dracula.conf", (override / "kitty.conf").read_text())

    def test_nerd_fonts_on_a_clean_home_in_check_mode(self):
        self.playbook("nerd_fonts.yml", "--check", nerd_fonts=["JetBrainsMono"], upgrade=False)
        self.assertFalse((self.base / "Library").exists())

    def test_shell_keeps_private_startup_files(self):
        startup_files = [self.base / name for name in (".bashrc", ".bash_profile", ".zprofile", ".zshrc")]
        for path in startup_files:
            path.touch(mode=0o600)
        self.playbook("shell.yml", homebrew_prefix=str(self.base / "homebrew"),
                      pnpm_home=str(self.base / "pnpm"))
        for path in startup_files:
            with self.subTest(path=path.name):
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertIn("managed by vm-setup", path.read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
