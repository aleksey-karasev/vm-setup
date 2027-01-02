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
FASTFETCH_KEY = "-----BEGIN PGP PUBLIC KEY BLOCK-----\n\nkey-data\n-----END PGP PUBLIC KEY BLOCK-----\n"


class Bootstrap(unittest.TestCase):
    def bootstrap(self, distro, *, installed=False, missing_git=False, password=False,
                  arguments=(), success=True, sudo_ws_installed=False, expected_settings=None,
                  forwarded=("--tags", "apt,gh", "-e", "upgrade=false")):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            binaries = base / "bin"
            binaries.mkdir()
            log = base / "commands.jsonl"
            shim = binaries / "shim"
            shim.write_text(
                f"#!{sys.executable}\n"
                "import json, os, pathlib, subprocess, sys\n"
                "name = pathlib.Path(sys.argv[0]).name\n"
                "args = sys.argv[1:]\n"
                "if name == 'id':\n"
                "    print('1000' if os.environ['TEST_PASSWORD'] == '1' else '0')\n"
                "    sys.exit(0)\n"
                "with open(os.environ['TEST_LOG'], 'a') as output:\n"
                "    output.write(json.dumps([name, *args]) + '\\n')\n"
                "if name == 'sudo':\n"
                "    if args == ['-k', '-n', 'true']: sys.exit(1)\n"
                "    if args == ['--version'] and os.environ['TEST_DISTRO'] == 'ubuntu26':\n"
                "        print('sudo-rs 0.2.13')\n"
                "        sys.exit(0)\n"
                "    sys.exit(subprocess.call(args))\n"
                "if name in ('pacman', 'apt-get'):\n"
                "    for tool in ('ansible-pull', 'git'):\n"
                "        target = pathlib.Path(sys.argv[0]).parent / tool\n"
                "        if not target.exists(): target.symlink_to(pathlib.Path(sys.argv[0]).resolve())\n"
            )
            shim.chmod(0o755)
            for tool in ("id", "sudo", "pacman", "apt-get"):
                (binaries / tool).symlink_to("shim")
            for tool in ("env", "mkdir", "dirname", "touch", "grep", "sed", "tail"):
                (binaries / tool).symlink_to(shutil.which(tool))
            if installed:
                (binaries / "ansible-pull").symlink_to("shim")
            if not missing_git:
                (binaries / "git").symlink_to("shim")
            script = (ROOT / "bootstrap.sh").read_text()
            os_release = base / "os-release"
            if distro:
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
                         HOME=str(base / "home")),
                capture_output=True, text=True, timeout=30,
            )
            settings = base / "home/.config/vm-setup/vars.yml"
            if success:
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                if expected_settings is not None:
                    self.assertEqual(yaml.safe_load(settings.read_text()), expected_settings)
            else:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Only Ubuntu, Debian and Arch Linux are supported", result.stderr)
                self.assertFalse(settings.exists())
            return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def test_ubuntu_bootstrap_and_forwarded_arguments(self):
        calls = self.bootstrap("ubuntu")
        self.assertEqual(calls[0], ["apt-get", "update"])
        self.assertEqual(calls[1], ["apt-get", "install", "-y", "ansible-core", "git", "curl", "ca-certificates"])
        self.assertEqual(calls[-1][-5:], ["--tags", "apt,gh", "-e", "upgrade=false", "local.yml"])
        self.assertIn("--full", calls[-1])

    def test_existing_tools_skip_bootstrap_packages(self):
        self.assertEqual([call[0] for call in self.bootstrap("debian", installed=True)],
                         ["ansible-pull"])

    def test_missing_git_installs_prerequisites(self):
        self.assertEqual(self.bootstrap("arch", installed=True, missing_git=True)[0][0], "pacman")

    def test_password_and_become_argument(self):
        calls = self.bootstrap("arch", password=True)
        self.assertIn(["sudo", "pacman", "-Syu", "--needed", "--noconfirm",
                       "ansible-core", "git", "curl", "ca-certificates"], calls)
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

    def test_unsupported_or_missing_distribution_stops_before_setup(self):
        for distro in ("rocky", ""):
            with self.subTest(distro=distro):
                calls = self.bootstrap(distro, arguments=("--nvidia",), password=True, success=False)
                self.assertEqual(calls, [])

    def test_empty_arguments(self):
        self.assertEqual(self.bootstrap("debian", installed=True, forwarded=())[-1][-1], "local.yml")

    def test_remember_nvidia_flags(self):
        calls = self.bootstrap("ubuntu", installed=True, arguments=("--nvidia", "--no-nvidia"),
                               expected_settings={"nvidia_enabled": False})
        self.assertNotIn("--nvidia", calls[-1])
        self.assertNotIn("--no-nvidia", calls[-1])

    def test_remember_plasma_independently_of_nvidia(self):
        for flags, enabled in ((("--plasma",), True), (("--plasma", "--no-plasma"), False)):
            with self.subTest(flags=flags):
                calls = self.bootstrap("debian", installed=True, arguments=("--nvidia", *flags),
                                       forwarded=("--tags", "plasma"),
                                       expected_settings={"nvidia_enabled": True, "plasma_enabled": enabled})
                self.assertEqual(calls[-1][-3:], ["--tags", "plasma", "local.yml"])


class Doctor(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.bin = self.home / ".local/bin"
        self.bin.mkdir(parents=True)
        self.settings = self.home / ".config/vm-setup/vars.yml"
        self.settings.parent.mkdir(parents=True)
        checkout = self.home / "custom checkout"
        checkout.mkdir()
        (checkout / "vars").symlink_to(ROOT / "vars")
        script = (ROOT / "bootstrap.sh").read_text()
        script = script.replace("/etc/os-release", str(self.home / "os-release"))
        script = script.replace("/usr/bin/python3", sys.executable)
        bootstrap = checkout / "bootstrap.sh"
        bootstrap.write_text(script)
        bootstrap.chmod(0o755)
        (self.bin / "vm-setup").symlink_to(bootstrap)
        doctor = (ROOT / "doctor.py").read_text()
        doctor = doctor.replace("/run/systemd/system", str(self.home / "systemd"))
        doctor = doctor.replace("/usr/sbin:/sbin", str(self.home / "sbin"))
        (checkout / "doctor.py").write_text(doctor)

        for tool in ("bash", "realpath"):
            (self.bin / tool).symlink_to(shutil.which(tool))
        # None of the installed tools or bootstrap commands should run.
        stub = self.bin / "stub"
        stub.write_text('#!/bin/sh\necho "$0" >> "$HOME/calls"\nexit 99\n')
        stub.chmod(0o755)
        for tool in ("sudo", "apt-get", "pacman", "ansible-pull", "git", "curl", "rg", "fd",
                     "drawio", "dust", "uv", "python3.12", "hf", "httpx2", "pnpm", "node", "tsx", "tsc",
                     "gh", "docker", "rtk", "rclone", "speedtest", "duckdb", "lazydocker", "lazygit",
                     "yq", "actionlint", "dive", "watchexec", "starship"):
            (self.bin / tool).symlink_to(stub)

    def doctor(self, distro, *args, status=0):
        (self.home / "os-release").write_text(f"ID={distro}\n")
        before = self.settings.read_bytes() if self.settings.exists() else None
        result = subprocess.run(
            ["vm-setup", "doctor", *args], cwd=self.home,
            env={"HOME": str(self.home), "PATH": str(self.bin)},
            capture_output=True, text=True, timeout=10, check=False,
        )
        self.assertFalse((self.home / "calls").exists())
        self.assertEqual(self.settings.read_bytes() if self.settings.exists() else None, before)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_installed_command_uses_machine_settings_without_running_setup(self):
        (self.home / "sbin").mkdir()
        (self.home / "sbin/ufw").symlink_to(self.bin / "stub")
        self.settings.write_text(yaml.safe_dump({
            "apt_packages": ["ripgrep", "fd-find", "ufw", "texlive-full"], "debian_apt_packages": [],
            "apt_packages_exclude": ["texlive-full", "chromium"], "uv_python_versions": ["3.12"],
            "uv_tools": ["huggingface-hub", "httpx2[cli] --python 3.12"],
        }))
        output = self.doctor("debian")
        self.assertIn("All checks passed", output)
        self.assertNotIn("snap", output)
        self.assertNotIn("NVIDIA", output)
        self.assertNotIn("Docker service", output)

        (self.home / "systemd").mkdir()
        systemctl = self.bin / "systemctl"
        systemctl.write_text('#!/bin/sh\n[ "$*" = "is-active --quiet docker.service" ]\n')
        systemctl.chmod(0o755)
        self.assertIn("[OK] Docker service", self.doctor("debian"))
        systemctl.write_text("#!/bin/sh\nexit 3\n")
        output = self.doctor("debian", status=1)
        self.assertIn("[FAIL] Docker service", output)
        self.assertNotIn("install missing tools", output)

    def test_reports_multiple_issues_and_respects_distribution(self):
        self.settings.write_text("nvidia_enabled: true\npacman_packages_exclude: [kitty]\n")
        (self.bin / "uv").unlink()
        (self.bin / "node").unlink()
        (self.bin / "speedtest").unlink()
        for distro in ("ubuntu", "arch"):
            with self.subTest(distro=distro):
                output = self.doctor(distro, status=1)
                self.assertRegex(output, r"\[FAIL\] Python .*\buv\b")
                self.assertIn("[FAIL] Node.js", output)
                self.assertIn("[FAIL] CLI tools — missing speedtest", output)
                self.assertIn("nvcc", output)
                self.assertNotIn("jetbrains-mono", output)
                self.assertEqual("snap" in output, distro == "ubuntu")
                self.assertEqual("kitty" in output, distro == "ubuntu")
                self.assertEqual("pacman" in output, distro == "arch")

    def test_cargo_and_pnpm_commands_follow_package_selection(self):
        (self.bin / "tsx").unlink()
        (self.bin / "tsc").unlink()
        for distro, exclude in (("debian", "apt_packages_exclude: [cargo]"),
                                ("arch", "pacman_packages_exclude: [rust]")):
            with self.subTest(distro=distro):
                self.settings.write_text("uv_tools: []\n")
                output = self.doctor(distro, status=1)
                self.assertIn("[FAIL] Cargo tools — missing taplo", output)
                self.assertIn("[FAIL] Node.js — missing tsc, tsx", output)
                self.settings.write_text(f"{exclude}\npnpm_global_packages: []\n")
                output = self.doctor(distro, status=1)
                self.assertNotIn("taplo", output)
                self.assertIn("[OK] Node.js", output)

    def test_doctor_rejects_setup_flags_without_saving_them(self):
        self.assertIn("vm-setup doctor", self.doctor("ubuntu", "--help"))
        self.assertIn("takes no arguments", self.doctor("ubuntu", "--nvidia", status=2))
        self.assertIn("takes no arguments", self.doctor("ubuntu", "--plasma", status=2))

    def test_doctor_checks_plasma_only_on_enabled_native_machines(self):
        self.settings.write_text("plasma_enabled: true\nis_wsl: false\n")
        self.assertIn("[FAIL] KDE Plasma — missing dolphin, konsole, plasmashell", self.doctor("arch", status=1))
        for tool in ("plasmashell", "dolphin", "konsole"):
            (self.bin / tool).symlink_to(self.bin / "stub")
        self.assertIn("[OK] KDE Plasma", self.doctor("arch", status=1))
        for settings in ("plasma_enabled: true\nis_wsl: true\n", "plasma_enabled: false\n"):
            self.settings.write_text(settings)
            self.assertNotIn("KDE Plasma", self.doctor("arch", status=1))

    def test_invalid_settings_are_reported(self):
        self.settings.write_text("uv_tools: [\n")
        self.assertIn(str(self.settings), self.doctor("debian", status=1))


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
            "        if arguments == 'systemctl is-active --quiet docker.service':\n"
            "            return dict(changed=False, rc=int(os.environ['TEST_DOCKER_STATUS']))\n"
            "        if self._task.args['module'] == 'ansible.builtin.slurp':\n"
            "            return dict(changed=False, content=os.environ['TEST_DOCKER_DAEMON'])\n"
            "        if isinstance(arguments, dict) and arguments.get('path') == '/usr/bin/mtr':\n"
            "            return dict(changed=False, stat=dict(executable=os.environ['TEST_MTR_INSTALLED'] == '1'))\n"
            "        if isinstance(arguments, dict) and arguments.get('path') == '/usr/bin/rustup':\n"
            "            return dict(changed=False, stat=dict(executable=os.environ['TEST_RUSTUP_INSTALLED'] == '1'))\n"
            "        if self._task.name == 'Check for a configured login manager':\n"
            "            return dict(changed=False, stat=dict(exists=arguments['path'] == os.environ['TEST_LOGIN_MANAGER']))\n"
            "        if self._task.name == 'Preview the Plasma package changes on Ubuntu 24.04':\n"
            "            if not self._task.check_mode: raise AssertionError('The apt preview must only simulate installation')\n"
            "            return dict(changed=False, stdout_lines=os.environ['TEST_PLASMA_PLAN'].splitlines())\n"
            "        if arguments == 'pacman -Qq':\n"
            "            return dict(changed=False, rc=0, stdout_lines=['konsole'])\n"
            "        if self._task.name == 'Check for Kitty on the desktop':\n"
            "            return dict(changed=False, stat=dict(executable=True))\n"
            "        if argv and argv[0] == 'fc-list':\n"
            "            return dict(changed=False, rc=0, stdout=argv[1])\n"
            "        if self._task.args['module'] == 'ansible.builtin.tempfile':\n"
            "            return dict(changed=False, path=os.path.join(os.path.dirname(os.environ['TEST_LOG']), 'release-stage'))\n"
            "        if self._task.args['module'] == 'ansible.builtin.uri':\n"
            "            if 'keyserver.ubuntu.com/' in arguments['url']:\n"
            "                return dict(changed=False, content=os.environ['TEST_FASTFETCH_KEY'])\n"
            "            if '/jgraph/drawio-desktop/' in arguments['url']:\n"
            "                return dict(changed=False, location='https://github.com/jgraph/drawio-desktop/releases/tag/v32.8.8')\n"
            "            if '/bootandy/dust/' in arguments['url']:\n"
            "                return dict(changed=False, location='https://github.com/bootandy/dust/releases/tag/v1.2.8')\n"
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
            "        if argv and argv[0] == 'dpkg-query' and argv[-1] == 'draw.io':\n"
            "            status = os.environ['TEST_DRAWIO_STATUS']\n"
            "            return dict(changed=False, rc=0 if status else 1, stdout=status)\n"
            "        if isinstance(arguments, str) and arguments.endswith('/dust --version'):\n"
            "            version = os.environ['TEST_DUST_VERSION'] if self._task.name == 'Check installed dust' else '1.2.8'\n"
            "            return dict(changed=False, rc=0 if version else 127, stdout=f'Dust {version}')\n"
            "        if isinstance(arguments, str) and arguments.endswith('/lazygit --version'):\n"
            "            return dict(changed=False, rc=0 if os.environ['TEST_LAZYGIT_INSTALLED'] == '1' else 1)\n"
            "        if isinstance(arguments, str) and arguments.endswith('/yq --version'):\n"
            "            return dict(changed=False, rc=0 if os.environ['TEST_YQ_INSTALLED'] == '1' else 1, stdout='yq version')\n"
            "        if arguments == 'speedtest --version':\n"
            "            output = os.environ['TEST_SPEEDTEST_OUTPUT']\n"
            "            return dict(changed=False, rc=0 if output else 127, stdout=output)\n"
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

    def playbook(self, distro="Ubuntu", *, tags="apt,snap,docker,gh,nvidia", success=True,
                 architecture="x86_64", failure_message=None,
                 docker_status=0, docker_daemon=None, drawio_status="", dust_version="",
                 lazygit_installed=True, lazydocker_version="", yq_installed=True, mtr_installed=False,
                 rustup_installed=False, release_installed=("actionlint", "dive"), speedtest_output="",
                 starship_version="", watchexec_version="", rtk_version="", rtk_edition="", empty_font_response=False,
                 gather_facts=False, distribution_release="noble", check_mode=False, login_manager="",
                 plasma_plan="", fastfetch_key=FASTFETCH_KEY, **variables):
        facts = {
            "distribution": distro,
            "os_family": "Archlinux" if distro == "Archlinux" else "Debian",
            "distribution_version": "13" if distro == "Debian" else "24.04",
            "distribution_major_version": "13" if distro == "Debian" else "24",
            "distribution_release": distribution_release, "architecture": architecture,
            "kernel": "test-kernel", "user_id": "dev", "service_mgr": "systemd",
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
             "--tags", tags, "-e", json.dumps(settings), *(["--check"] if check_mode else [])],
            env=dict(os.environ, TEST_LOG=str(self.log), ANSIBLE_NOCOLOR="1",
                     TEST_DOCKER_STATUS=str(docker_status),
                     TEST_LOGIN_MANAGER=login_manager,
                     TEST_PLASMA_PLAN=plasma_plan,
                     TEST_FASTFETCH_KEY=fastfetch_key,
                     TEST_DOCKER_DAEMON=base64.b64encode(json.dumps(docker_daemon or {}).encode()).decode(),
                     TEST_DRAWIO_STATUS=drawio_status, TEST_DUST_VERSION=dust_version,
                     TEST_LAZYGIT_INSTALLED="1" if lazygit_installed else "0",
                     TEST_LAZYDOCKER_VERSION=lazydocker_version,
                     TEST_SPEEDTEST_OUTPUT=speedtest_output,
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
        pnpm_home = str(self.base / "home/.local/share/pnpm")
        self.assertEqual(environment["PNPM_HOME"], pnpm_home)
        self.assertTrue(environment["PATH"].startswith(
            f"{self.base}/home/.local/bin:{pnpm_home}/bin:"))

    def test_environment_paths_on_every_distribution(self):
        for distro in ("Ubuntu", "Debian", "Archlinux"):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="gh")
                pnpm_home = str(self.base / "home/.local/share/pnpm")
                search_path = f"{self.base}/home/.local/bin:{pnpm_home}/bin:"
                expected = dict(PNPM_HOME=pnpm_home, PATH=search_path + os.environ["PATH"])
                self.assertTrue(calls)
                for call in calls:
                    self.assertEqual({key: call["environment"].get(key) for key in expected},
                                     expected, call["name"])
                    if str(call["arguments"]).startswith("pacman "):
                        self.assertEqual(call["environment"]["LC_ALL"], "C")

    def test_shell_tools_on_every_distribution(self):
        for distro, tag, font in (("Ubuntu", "apt", "fonts-jetbrains-mono"),
                                  ("Debian", "apt", "fonts-jetbrains-mono"),
                                  ("Archlinux", "pacman", "ttf-jetbrains-mono")):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags=f"{tag},fonts,shell")
                arguments = next(call["arguments"] for call in calls
                                 if call["name"] == f"Install {tag} packages")
                packages = arguments["argv"][4:] if tag == "pacman" else arguments["name"]
                self.assertTrue({"fish", "kitty", font, "fzf", "zoxide", "direnv"}.issubset(packages))
                names = [call["name"] for call in calls]
                self.assertIn("Install Fish paths and interactive integrations", names)
                self.assertIn("Select the Kitty palette and shell", names)
                kitty_settings = next(call["arguments"]["block"] for call in calls
                                      if call["name"] == "Select the Kitty palette and shell")
                self.assertIn("shell /usr/bin/fish --login", kitty_settings.splitlines())
                probe = names.index("Look for the monospace Nerd Font for Kitty icons")
                self.assertLess(names.index("Record the installed release"), probe)
                self.assertEqual(calls[probe]["arguments"]["argv"], ["fc-list", "JetBrainsMono Nerd Font Mono", "family"])
                icons = next(call for call in calls if call["name"] == "Map Starship icons in Kitty")
                self.assertFalse(icons["become"])
                self.assertEqual(icons["arguments"]["state"], "present")
                self.assertIn("Enable fzf key bindings in bash", names)
                self.assertIn("Enable zoxide in bash", names)
                hook = next(call["arguments"] for call in calls if call["name"] == "Enable direnv in interactive bash")
                self.assertEqual(hook["path"], str(self.base / "home/.bashrc"))
                self.assertIn("direnv hook bash", hook["block"])

    def test_required_cli_packages_on_every_distribution(self):
        systems = [("Ubuntu", "apt", "sqlite3", "openssh-client"),
                   ("Debian", "apt", "sqlite3", "openssh-client"),
                   ("Archlinux", "pacman", "sqlite", "openssh")]
        network_packages = {
            "apt": {"bind9-dnsutils", "lsof", "iptables", "mtr-tiny", "ufw", "fail2ban", "net-tools"},
            "pacman": {"bind", "lsof", "mtr", "ufw", "fail2ban", "net-tools"},
        }
        toolchain_packages = {
            "apt": {"golang-go", "rustc", "cargo"},
            "pacman": {"go", "rust"},
        }
        for distro, tag, sqlite, ssh in systems:
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags=tag)
                packages = []
                for call in calls:
                    if call["name"] in (f"Install {tag} packages", "Install prerequisites"):
                        args = call["arguments"]
                        packages += (shlex.split(args) if isinstance(args, str)
                                     else args.get("name", args.get("argv", [])))
                required = {
                    "tmux", "micro", sqlite, ssh, "wget", "git", "git-delta",
                    "curl", "shellcheck", "shfmt", "just", "fastfetch",
                }
                self.assertTrue(required.issubset(packages), packages)
                self.assertTrue(network_packages[tag].issubset(packages), packages)
                self.assertTrue(toolchain_packages[tag].issubset(packages), packages)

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
                self.assertEqual("Fetch the Fastfetch PPA signing key" in [call["name"] for call in calls], add_ppa)
                self.assertEqual("fastfetch" in install["name"], "fastfetch" not in excludes)
                self.assertEqual(len(ppas), int(add_ppa))
                self.assertEqual(int(install["cache_valid_time"]), 0 if add_ppa else 3600)
                if add_ppa:
                    self.assertEqual(ppas[0]["arguments"]["suites"], "noble")
                    self.assertTrue(install["update_cache"])

    def test_fastfetch_keyserver_header_order_does_not_change_the_ppa(self):
        for headers in ("Comment: Hostname: \nVersion: Hockeypuck 2.2\n",
                        "Version: Hockeypuck 2.2\nComment: Hostname: \n"):
            with self.subTest(headers=headers):
                self.log.unlink(missing_ok=True)
                key = FASTFETCH_KEY.replace("\n\n", f"\n{headers}\n")
                calls = self.playbook(tags="apt", fastfetch_key=key)
                ppa = next(call["arguments"] for call in calls
                           if call["module"] == "ansible.builtin.deb822_repository")
                self.assertEqual(ppa["signed_by"], FASTFETCH_KEY)

    def test_fastfetch_rejects_an_invalid_keyserver_response_before_writing_the_source(self):
        calls = self.playbook(tags="apt", fastfetch_key="<html>Service unavailable</html>",
                              success=False, failure_message="missing the public key")
        self.assertNotIn("ansible.builtin.deb822_repository", [call["module"] for call in calls])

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

    def test_debian_packages_respect_apt_exclusions(self):
        excluded = ["chromium", "btop", "procs", "fonts-jetbrains-mono"]
        calls = self.playbook("Debian", tags="apt", apt_packages_exclude=excluded)
        packages = next(call["arguments"]["name"] for call in calls
                        if call["name"] == "Install apt packages")
        self.assertTrue(set(excluded).isdisjoint(packages))
        self.assertNotIn("Set btop preferences", [call["name"] for call in calls])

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

    def test_default_uv_tools_on_every_distribution(self):
        excluded_packages = {"fastapi", "polars", "polars-cli", "taplo", "typer", "uvicorn", "visidata"}
        for distro in ("Ubuntu", "Debian", "Archlinux"):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="uv")
                installs = [call["arguments"] for call in calls
                            if call["name"] == "Install uv tools"]
                self.assertIn(f"{self.base}/home/.local/bin/uv tool install harlequin --python 3.13", installs)
                self.assertIn(f"{self.base}/home/.local/bin/uv tool install ansible-lint --python 3.13", installs)
                packages = {shlex.split(command)[3].partition("[")[0] for command in installs}
                self.assertEqual(packages & excluded_packages, set())

    def test_cargo_and_pnpm_tools_on_every_distribution(self):
        cargo_home = self.base / "home/.cargo"
        pnpm = self.base / "home/.local/share/pnpm/bin/pnpm"
        for distro in ("Ubuntu", "Debian", "Archlinux"):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = {call["name"]: call for call in self.playbook(
                    distro, tags="cargo,pnpm", cargo_home=str(cargo_home))}
                install = calls["Install or update taplo"]
                self.assertFalse(install["become"])
                self.assertIn(f"cargo install --locked --root {cargo_home} taplo-cli", install["arguments"]["cmd"])
                link = calls["Expose Cargo's Taplo on PATH"]["arguments"]
                self.assertEqual(link["src"], str(cargo_home / "bin/taplo"))
                self.assertEqual(link["dest"], str(self.base / "home/.local/bin/taplo"))
                add = calls["Install missing global pnpm packages"]
                self.assertFalse(add["become"])
                self.assertEqual(add["arguments"]["argv"], [str(pnpm), "add", "-g", "tsx", "typescript"])

    def test_cargo_tools_respect_rust_exclusions(self):
        for distro, exclusions in (("Debian", {"apt_packages_exclude": ["cargo"]}),
                                   ("Archlinux", {"pacman_packages_exclude": ["rust"]})):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="cargo", **exclusions)
                self.assertNotIn("Check installed taplo", [call["name"] for call in calls])

    def test_package_and_snap_routing(self):
        for distro in ("Ubuntu", "Debian", "Archlinux"):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="apt,pacman,snap,drawio,dust,docker,gh,nvidia",
                                      xdg_config_home=str(self.base / "config"))
                names = [call["name"] for call in calls]
                self.assertIn("Install Docker Engine", names)
                self.assertIn("Install GitHub CLI", names)
                self.assertIn("Install NVIDIA driver", names)
                self.assertEqual("Install apt packages" in names, distro != "Archlinux")
                self.assertEqual("Install pacman packages" in names, distro == "Archlinux")
                snaps = [call["arguments"] for call in calls if call["name"] == "Install snaps"]
                expected = ["drawio", "btop", "procs", "dust", "chromium"] if distro == "Ubuntu" else []
                self.assertEqual(snaps, [f"snap install {package}" for package in expected])
                for task in ("Install snapd", "Wait for snapd to finish seeding", "Refresh snaps",
                             "Find the btop snap configuration directory"):
                    self.assertEqual(task in names, distro == "Ubuntu", task)
                for task in ("Install the drawio Debian package", "Install or update dust"):
                    self.assertEqual(task in names, distro == "Debian", task)
                if distro != "Archlinux":
                    packages = next(call["arguments"]["name"] for call in calls
                                    if call["name"] == "Install apt packages")
                    debian = {"btop", "procs", "chromium"}
                    self.assertEqual(debian.intersection(packages), debian if distro == "Debian" else set())
                    self.assertTrue({"snapd", "dust", "du-dust", "drawio"}.isdisjoint(packages))
                if distro == "Debian":
                    settings = [call["arguments"] for call in calls if call["name"] == "Set btop preferences"]
                    self.assertEqual({setting["path"] for setting in settings},
                                     {str(self.base / "config/btop/btop.conf")})
                    self.assertIn('color_theme = "dracula"', [setting["line"] for setting in settings])

    def test_debian_drawio_and_dust_sources(self):
        for arch, deb_arch in (("x86_64", "amd64"), ("aarch64", "arm64")):
            with self.subTest(arch=arch):
                self.log.unlink(missing_ok=True)
                calls = {call["name"]: call for call in self.playbook(
                    "Debian", tags="drawio,dust", architecture=arch, upgrade=False)}
                query = calls["Check installed drawio"]["arguments"]["argv"]
                self.assertEqual(query, ["dpkg-query", "-W", "-f=${db:Status-Status} ${Version}", "draw.io"])
                base_url = "https://github.com/jgraph/drawio-desktop/releases/download/v32.8.8"
                package = f"drawio-{deb_arch}-32.8.8.deb"
                download = calls["Download and verify the drawio archive"]["arguments"]
                self.assertEqual(download["url"], f"{base_url}/{package}?vm_setup=release-stage")
                self.assertEqual(download["checksum"], f"sha256:{base_url}/Files-SHA256-Hashes.txt?vm_setup=release-stage")
                install = calls["Install the drawio Debian package"]
                self.assertEqual(install["module"], "ansible.builtin.apt")
                self.assertEqual(install["arguments"]["deb"], str(self.base / "release-stage" / package))
                self.assertTrue(install["become"])
                self.assertNotIn("Extract the drawio binary", calls)
                self.assertNotIn("Install the drawio binary", calls)

                local_bin = self.base / "home/.local/bin"
                self.assertEqual(calls["Check installed dust"]["arguments"], f"{local_bin}/dust --version")
                dust = calls["Install or update dust"]
                self.assertFalse(dust["become"])
                self.assertEqual(dust["environment"]["DUST_INSTALL"], str(local_bin))
                self.assertIn("https://raw.githubusercontent.com/bootandy/dust/refs/heads/master/install.sh | bash",
                              dust["arguments"]["cmd"])

    def test_debian_drawio_and_dust_upgrade_policy(self):
        for upgrade, status, dust, install_drawio, install_dust in (
            (False, "installed 32.8.7", "1.2.4", False, False),
            (False, "config-files 32.8.7", "1.2.4", True, False),
            (True, "installed 32.8.7", "1.2.8", True, False),
            (True, "installed 32.8.8", "1.2.4", False, True),
            (True, "installed 32.9.0", "1.3.0", False, False),
        ):
            with self.subTest(upgrade=upgrade, status=status):
                self.log.unlink(missing_ok=True)
                calls = self.playbook("Debian", tags="drawio,dust", upgrade=upgrade,
                                      drawio_status=status, dust_version=dust)
                names = [call["name"] for call in calls]
                self.assertEqual("Look up the latest drawio release" in names, upgrade or install_drawio)
                self.assertEqual("Download and verify the drawio archive" in names, install_drawio)
                self.assertEqual("Install the drawio Debian package" in names, install_drawio)
                self.assertEqual("Look up the latest dust release" in names, upgrade)
                self.assertEqual("Install or update dust" in names, install_dust)

    def test_debian_check_mode_skips_release_downloads_and_installer(self):
        calls = self.playbook("Debian", tags="drawio,dust", check_mode=True)
        self.assertFalse(any(call["module"].endswith((".uri", ".get_url", ".shell")) for call in calls))
        self.assertNotIn("Install the drawio Debian package", [call["name"] for call in calls])

    def test_drawio_rejects_unsupported_architecture_before_download(self):
        calls = self.playbook("Debian", tags="drawio", architecture="ppc64le", success=False,
                              failure_message="No drawio release for Debian on ppc64le.")
        self.assertFalse(any(call["module"].endswith((".uri", ".get_url")) for call in calls))

    def test_upgrade_and_nvidia_disabled(self):
        calls = self.playbook(upgrade=False, nvidia_enabled=False)
        self.assertNotIn("Upgrade installed apt packages", [call["name"] for call in calls])
        self.assertNotIn("Refresh snaps", [call["name"] for call in calls])
        self.assertFalse(any("nvidia" in str(call).lower() for call in calls))

    def test_plasma_opt_in_and_wsl(self):
        for overrides in ({}, {"plasma_enabled": True, "is_wsl": True}):
            with self.subTest(overrides=overrides):
                self.log.unlink(missing_ok=True)
                calls = self.playbook("Archlinux", tags="plasma", **overrides)
                self.assertFalse(any("plasma" in call["name"].lower() for call in calls))
                self.assertNotIn("Upgrade installed pacman packages", [call["name"] for call in calls])
                self.assertNotIn("Check for a configured login manager", [call["name"] for call in calls])

    def test_plasma_install_and_user_settings(self):
        for distro, release, version in (("Ubuntu", "noble", "5"), ("Ubuntu", "resolute", "6"),
                                         ("Debian", "trixie", "6"), ("Archlinux", "", "6")):
            with self.subTest(distro=distro, release=release):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="plasma", distribution_release=release, plasma_enabled=True)
                tasks = {call["name"]: call for call in calls}
                arch = distro == "Archlinux"
                self.assertEqual("Preview the Plasma package changes on Ubuntu 24.04" in tasks, release == "noble")
                self.assertNotIn("Replace legacy fuse only when it is the sole removal", tasks)
                if arch:
                    install = tasks["Install the Plasma desktop with pacman"]
                    self.assertLess(calls.index(tasks["Upgrade installed pacman packages"]), calls.index(install))
                    self.assertEqual(install["environment"]["LC_ALL"], "C")
                    argv = install["arguments"]["argv"]
                    self.assertEqual(argv[:4], ["pacman", "-S", "--needed", "--noconfirm"])
                    # The recorder reports Konsole already installed.
                    self.assertEqual(set(argv[4:]), {"plasma-meta", "dolphin", "noto-fonts", "noto-fonts-emoji"})
                else:
                    install = tasks["Install the Plasma desktop with apt"]
                    args = install["arguments"]
                    self.assertEqual(args["state"], "present")
                    self.assertFalse(args["install_recommends"])
                    self.assertTrue(args["fail_on_autoremove"])
                    self.assertEqual(args["policy_rc_d"], 101)
                    self.assertTrue({"kde-plasma-desktop", "sddm", "xserver-xorg",
                                     "fonts-noto-core", "fonts-noto-color-emoji"}.issubset(args["name"]))
                    self.assertIn("kwin-wayland" if release == "resolute" else "kwin-x11", args["name"])
                self.assertTrue(install["become"])
                login = tasks["Enable the login manager for the next boot"]
                self.assertTrue(login["become"])
                self.assertEqual(login["arguments"], {"name": "plasmalogin" if arch else "sddm", "enabled": True})
                apply = tasks["Apply the Plasma color scheme"]
                self.assertFalse(apply["become"])
                self.assertEqual(apply["arguments"]["argv"], ["plasma-apply-colorscheme", "VmSetupDracula"])
                self.assertEqual(apply["environment"]["QT_QPA_PLATFORM"], "offscreen")
                writes = [call for call in calls if call["name"] == "Set changed Plasma preferences"]
                self.assertTrue(all(not call["become"] for call in writes))
                settings = [call["arguments"]["argv"] for call in writes]
                self.assertTrue(all(args[0] == "kwriteconfig" + version for args in settings))
                values = {args[-2]: str(args[-1]) for args in settings}
                self.assertEqual(values["Number"], "4")
                self.assertEqual(values["TerminalService"], "kitty.desktop")
                self.assertIn("JetBrainsMono Nerd Font", values["fixed"])

    def test_noble_plasma_replaces_only_legacy_fuse(self):
        swap = "Remv fuse [2.9.9-8.1build1]\nInst fuse3 (3.14.0-5build1 Ubuntu:24.04/noble [amd64])"
        for plan, replace in ((swap, True), (swap + "\nRemv another-package [1]", False),
                              ("Remv fuse [2.9.9]", False), ("Inst fuse3 (3.14.0)", False)):
            with self.subTest(plan=plan):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(tags="plasma", plasma_enabled=True, upgrade=False, plasma_plan=plan)
                tasks = {call["name"]: call for call in calls}
                preview = tasks["Preview the Plasma package changes on Ubuntu 24.04"]
                desktop = tasks["Install the Plasma desktop with apt"]
                self.assertEqual(preview["arguments"]["name"], desktop["arguments"]["name"])
                self.assertTrue(desktop["arguments"]["fail_on_autoremove"])
                migration = tasks.get("Replace legacy fuse only when it is the sole removal")
                self.assertEqual(migration is not None, replace)
                if replace:
                    self.assertTrue(migration["become"])
                    self.assertEqual(migration["arguments"]["name"], "fuse3")
                    self.assertLess(calls.index(preview), calls.index(migration))
                    self.assertLess(calls.index(migration), calls.index(desktop))

    def test_noble_plasma_check_mode_previews_the_desktop_before_the_fuse_swap(self):
        calls = self.playbook(tags="plasma", plasma_enabled=True, check_mode=True,
                              plasma_plan="Remv fuse [2.9.9]\nInst fuse3 (3.14.0)")
        names = [call["name"] for call in calls]
        self.assertIn("Preview the Plasma package changes on Ubuntu 24.04", names)
        self.assertIn("Replace legacy fuse only when it is the sole removal", names)
        self.assertNotIn("Install the Plasma desktop with apt", names)

    def test_plasma_preserves_login_manager_and_can_skip_customization(self):
        for distro, manager in (("Debian", "/etc/X11/default-display-manager"),
                                ("Archlinux", "/etc/systemd/system/display-manager.service")):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="plasma", login_manager=manager, upgrade=False,
                                      plasma_enabled=True, plasma_customize=False)
                tasks = {call["name"]: call for call in calls}
                self.assertNotIn("Upgrade installed pacman packages", tasks)
                self.assertNotIn("Enable the login manager for the next boot", tasks)
                self.assertNotIn("Install the Plasma Dracula palette", tasks)
                if distro == "Debian":
                    self.assertNotIn("sddm", tasks["Install the Plasma desktop with apt"]["arguments"]["name"])
                else:
                    self.assertIn("Install the Plasma desktop with pacman", tasks)

    def test_plasma_config_tag_respects_exclusions(self):
        for distro in ("Ubuntu", "Archlinux"):
            with self.subTest(distro=distro):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(distro, tags="plasma-config", plasma_enabled=True,
                                      apt_packages_exclude=["kitty"], pacman_packages_exclude=["kitty"],
                                      nerd_fonts=[], plasma_color_scheme="BreezeDark", plasma_virtual_desktops=2)
                names = [call["name"] for call in calls]
                self.assertNotIn("Upgrade installed pacman packages", names)
                self.assertNotIn("Check for a configured login manager", names)
                self.assertNotIn("Check for Kitty on the desktop", names)
                self.assertNotIn("Look for the JetBrainsMono Nerd Font family", names)
                apply = next(call for call in calls if call["name"] == "Apply the Plasma color scheme")
                self.assertEqual(apply["arguments"]["argv"][-1], "BreezeDark")
                values = {args[-2]: str(args[-1]) for args in
                          (call["arguments"]["argv"] for call in calls if call["name"] == "Set changed Plasma preferences")}
                self.assertEqual(values, {"widgetStyle": "Breeze", "SingleClick": "false",
                                          "Number": "2", "loginMode": "emptySession"})

    def test_ubuntu_nvidia_and_wsl(self):
        for wsl in (False, True):
            with self.subTest(wsl=wsl):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(tags="nvidia", is_wsl=wsl)
                names = [call["name"] for call in calls]
                self.assertEqual("Install NVIDIA driver" in names, not wsl)
                self.assertEqual("Install kernel headers for the NVIDIA kernel module" in names, not wsl)
                self.assertIn("Install CUDA toolkit", names)
                self.assertIn("Install NVIDIA Container Toolkit", names)
                self.assertIn("Install nvtop", names)
                repo = next(call["arguments"]["deb"] for call in calls if call["name"] == "Add NVIDIA CUDA apt repository")
                self.assertIn("/wsl-ubuntu/" if wsl else "/ubuntu2404/", repo)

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

    def test_ookla_speedtest_linux_archives(self):
        systems = [("Ubuntu", "x86_64", "x86_64"), ("Debian", "aarch64", "aarch64"),
                   ("Archlinux", "x86_64", "x86_64"), ("Ubuntu", "arm64", "aarch64"),
                   ("Debian", "i686", "i386"), ("Debian", "armv6l", "armel"),
                   ("Debian", "armv7l", "armhf")]
        for distro, architecture, target in systems:
            with self.subTest(distro=distro, architecture=architecture):
                self.log.unlink(missing_ok=True)
                calls = {call["name"]: call for call in self.playbook(
                    distro, tags="speedtest", architecture=architecture, upgrade=False)}
                self.assertEqual(calls["Check installed Ookla Speedtest"]["arguments"], "speedtest --version")
                download = calls["Download and verify the Ookla Speedtest archive"]
                self.assertFalse(download["become"])
                self.assertEqual(download["arguments"]["url"],
                                 f"https://install.speedtest.net/app/cli/ookla-speedtest-1.3.0-linux-{target}.tgz")
                self.assertRegex(download["arguments"]["checksum"], r"^sha256:[0-9a-f]{64}$")
                install = calls["Install the Ookla Speedtest binary"]
                self.assertFalse(install["become"])
                self.assertEqual(install["arguments"]["src"], download["arguments"]["dest"])
                self.assertEqual(install["arguments"]["dest"], str(self.base / "home/.local/bin"))
                self.assertEqual(install["arguments"]["include"], ["speedtest"])
                self.assertEqual(install["arguments"]["mode"], "0755")

    def test_ookla_speedtest_upgrade_policy(self):
        for output, upgrade, download in (
            ("Speedtest by Ookla 1.3.0.102 (bcc05cbb15) Linux/x86_64-linux-musl", True, False),
            ("Speedtest by Ookla 1.4.0", True, False),
            ("Speedtest by Ookla 1.2.0.84", True, True),
            ("Speedtest by Ookla 1.2.0.84", False, False),
            ("speedtest-cli 2.1.3", False, True),
        ):
            with self.subTest(output=output, upgrade=upgrade):
                self.log.unlink(missing_ok=True)
                calls = self.playbook(tags="speedtest", speedtest_output=output, upgrade=upgrade)
                names = [call["name"] for call in calls]
                self.assertEqual("Download and verify the Ookla Speedtest archive" in names, download)
                self.assertEqual("Install the Ookla Speedtest binary" in names, download)

    def test_ookla_speedtest_skips_download_in_check_mode_and_on_unsupported_architectures(self):
        calls = self.playbook(tags="speedtest", check_mode=True)
        self.assertFalse(any(call["module"].endswith((".get_url", ".unarchive")) for call in calls))
        self.log.unlink()
        calls = self.playbook(tags="speedtest", architecture="ppc64le", success=False,
                              failure_message="No Ookla Speedtest release for ppc64le.")
        self.assertFalse(any(call["module"].endswith((".get_url", ".unarchive")) for call in calls))

    def test_lazygit_linux_releases_on_every_distribution(self):
        for distro in ("Ubuntu", "Debian", "Archlinux"):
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
                   ("Archlinux", "x86_64", "x86_64"), ("Ubuntu", "arm64", "arm64"),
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
            ("Ubuntu", "arm64", "aarch64-unknown-linux-musl"),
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
                    system_install = tool == "starship"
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
        for distro in ("Ubuntu", "Debian", "Archlinux"):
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
                   ("Archlinux", "x86_64", "amd64")]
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
                   ("Archlinux", "x86_64", "x86_64"), ("Ubuntu", "arm64", "aarch64")]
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
                                      failure_message="Only Ubuntu, Debian and Arch Linux are supported"), [])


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
            "vars": dict(home=str(self.base), **variables),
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

    def test_taplo_switches_the_uv_link_and_repeats_cleanly(self):
        local_bin = self.base / ".local/bin"
        cargo_home = self.base / "cargo home"
        local_bin.mkdir(parents=True)
        (cargo_home / "bin").mkdir(parents=True)
        old = self.base / "uv-taplo"
        old.write_text("#!/bin/sh\necho taplo 0.9.3\n")
        old.chmod(0o755)
        link = local_bin / "taplo"
        link.symlink_to(old)
        cargo = self.base / "cargo"
        cargo.write_text('#!/bin/sh\ncp "$HOME/build" "$CARGO_HOME/bin/taplo"\n')
        cargo.chmod(0o755)
        build = self.base / "build"
        build.write_text("#!/bin/sh\necho taplo 0.10.0\n")
        build.chmod(0o755)
        options = dict(local_bin=str(local_bin), cargo_home=str(cargo_home),
                       environment={"HOME": str(self.base), "CARGO_HOME": str(cargo_home),
                                    "PATH": f"{self.base}:{os.environ['PATH']}"})
        self.assertRegex(self.playbook("cargo.yml", upgrade=True, **options), r"changed=2\s")
        self.assertEqual(link.resolve(), cargo_home / "bin/taplo")
        self.assertIn("0.9.3", old.read_text())
        self.assertRegex(self.playbook("cargo.yml", upgrade=True, **options), r"changed=0\s")
        build.write_text("#!/bin/sh\necho taplo 0.11.0\n")
        self.assertRegex(self.playbook("cargo.yml", upgrade=False, **options), r"changed=0\s")
        self.assertRegex(self.playbook("cargo.yml", upgrade=True, **options), r"changed=1\s")

    def test_terminal_settings_preserve_user_config_and_respect_package_selection(self):
        for directory in ("files", "templates"):
            (self.base / directory).symlink_to(ROOT / directory, target_is_directory=True)
        xdg = self.base / "config home"
        kitty = self.base / ".config/kitty"
        kitty.mkdir(mode=0o700, parents=True)
        config = kitty / "kitty.conf"
        original = "scrollback_lines 13579\nshell /bin/bash\nfont_family Custom Mono\nsymbol_map U+F418 Custom Icons\n"
        config.write_text(original)
        config.chmod(0o600)
        fc_list = self.base / "fc-list"
        fc_list.write_text('#!/bin/sh\nif [ -f "$0.installed" ]; then echo "$1"; fi\n')
        fc_list.chmod(0o755)
        options = dict(xdg_config_home=str(xdg), ansible_facts={"distribution": "Debian"}, nerd_fonts=["JetBrainsMono"],
                       pnpm_home=str(self.base / "pnpm"), local_bin=str(self.base / ".local/bin"),
                       environment={"KITTY_CONFIG_DIRECTORY": "", "PATH": f"{self.base}:{os.environ['PATH']}"})

        self.playbook("terminal.yml", terminal_packages=["kitty"], **options)
        self.assertFalse((xdg / "fish").exists())
        self.assertTrue((kitty / "vm-setup-dracula.conf").is_file())
        self.assertNotIn("/bin/fish", config.read_text())
        self.assertNotIn("JetBrainsMono Nerd Font Mono", config.read_text())

        (self.base / "fc-list.installed").touch()
        self.playbook("terminal.yml", terminal_packages=["fish", "kitty"], **options)
        fish_config = xdg / "fish/conf.d/vm-setup.fish"
        self.assertNotIn("/snap/bin", fish_config.read_text())
        self.assertIn("/usr/local/cuda/bin /opt/cuda/bin", fish_config.read_text())
        self.assertIn("shell /usr/bin/fish --login", config.read_text())
        self.assertLess(config.read_text().index("JetBrainsMono Nerd Font Mono"), config.read_text().index(original))
        rerun = self.playbook("terminal.yml", terminal_packages=["fish", "kitty"], **options)
        self.assertRegex(rerun, r"changed=0\s")

        options["ansible_facts"] = {"distribution": "Ubuntu"}
        self.playbook("terminal.yml", terminal_packages=["fish"], **options)
        self.assertIn("/snap/bin", fish_config.read_text())
        self.assertIn("JetBrainsMono Nerd Font Mono", config.read_text())

        options["nerd_fonts"] = []
        self.playbook("terminal.yml", terminal_packages=["kitty"], **options)
        self.assertIn(original, config.read_text())
        self.assertNotIn("JetBrainsMono Nerd Font Mono", config.read_text())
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
        self.assertFalse((self.base / ".local/share/fonts").exists())

    def test_plasma_config_on_a_clean_home_in_check_mode(self):
        (self.base / "templates").symlink_to(ROOT / "templates", target_is_directory=True)
        data = self.base / "data home"
        self.playbook("plasma_config.yml", "--check", xdg_data_home=str(data))
        self.assertFalse(data.exists())

    @unittest.skipUnless(shutil.which("plasma-apply-colorscheme"), "requires a Plasma installation")
    def test_plasma_preserves_existing_config_and_repeats_cleanly(self):
        (self.base / "templates").symlink_to(ROOT / "templates", target_is_directory=True)
        config, data = self.base / "config home", self.base / "data home"
        config.mkdir(mode=0o700)
        globals_file = config / "kdeglobals"
        # KDE must reload a stale palette even when the scheme name already matches.
        globals_file.write_text("[General]\nColorScheme=VmSetupDracula\nTerminalService=custom.desktop\n"
                                "[KDE]\nSingleClick=true\nOther=preserve\n")
        globals_file.chmod(0o600)
        options = dict(xdg_data_home=str(data), xdg_config_home=str(config),
                       ansible_facts={"distribution_release": "" if shutil.which("kreadconfig6") else "noble"},
                       terminal_packages=[], nerd_fonts=[], plasma_virtual_desktops=3,
                       plasma_color_scheme="VmSetupDracula",
                       environment={"HOME": str(self.base), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent"})
        self.playbook("plasma_config.yml", **options)
        self.assertTrue((data / "color-schemes/VmSetupDracula.colors").is_file())
        settings = globals_file.read_text().splitlines()
        for line in ("ColorScheme=VmSetupDracula", "BackgroundNormal=40,42,54", "DecorationFocus=189,147,249",
                     "SingleClick=false", "TerminalService=custom.desktop", "Other=preserve"):
            self.assertIn(line, settings)
        self.assertIn("Number=3", (config / "kwinrc").read_text())
        self.assertEqual(config.stat().st_mode & 0o777, 0o700)
        self.assertEqual(globals_file.stat().st_mode & 0o777, 0o600)
        self.assertRegex(self.playbook("plasma_config.yml", **options), r"changed=0\s")

    def test_shell_keeps_private_bashrc(self):
        bashrc = self.base / ".bashrc"
        bashrc.touch(mode=0o600)
        self.playbook("shell.yml", environment={"HOME": str(self.base)})
        self.assertEqual(bashrc.stat().st_mode & 0o777, 0o600)
        self.assertIn("managed by vm-setup", bashrc.read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
