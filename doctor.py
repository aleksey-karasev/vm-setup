"""Read-only checks for the tools available in the user's current shell."""

import platform
import shutil
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("vm-setup doctor needs PyYAML from the system ansible-core installation.")


# Packages without a corresponding command have an empty entry.
PACKAGE_COMMANDS = {
    "7zip": "7z",
    "base-devel": "gcc make",
    "bash-completion": "",
    "bind": "dig",
    "bind9-dnsutils": "dig",
    "build-essential": "gcc make",
    "drawio-desktop": "drawio",
    "fail2ban": "fail2ban-client",
    "fd-find": "fd",
    "fonts-jetbrains-mono": "",
    "git-delta": "delta",
    "golang-go": "go",
    "graphviz": "dot",
    "huggingface-hub": "hf",
    "jupyterlab": "jupyter",
    "mtr-tiny": "mtr",
    "net-tools": "netstat",
    "openai-whisper": "whisper",
    "openssh": "ssh",
    "openssh-client": "ssh",
    "pandoc-cli": "pandoc",
    "pkgconf": "pkg-config",
    "postgresql-client": "psql",
    "postgresql-libs": "psql",
    "ripgrep": "rg",
    "rust": "rustc cargo",
    "sqlite": "sqlite3",
    "streamrip": "rip",
    "texlive-full": "pdflatex",
    "texlive-lang": "",
    "texlive-meta": "pdflatex",
    "ttf-jetbrains-mono": "",
    "typescript": "tsc",
}


def read_yaml(path):
    try:
        settings = yaml.safe_load(path.read_text())
    except (OSError, UnicodeError, yaml.YAMLError):
        sys.exit(f"Cannot read vm-setup settings. Check the YAML in {path}.")
    if settings is not None and not isinstance(settings, dict):
        sys.exit(f"Expected a YAML mapping in {path}.")
    return settings or {}


def load_settings(distro, machine_vars):
    settings = read_yaml(Path(__file__).parent / "vars/main.yml")
    # Resolve the distribution-dependent default without evaluating Jinja.
    if settings["chromium_source"].startswith("{{"):
        settings["chromium_source"] = "snap" if distro == "ubuntu" else "apt"
    if machine_vars.is_file():
        for key, value in read_yaml(machine_vars).items():
            if isinstance(settings.get(key), list) and not (
                isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value)
            ):
                sys.exit(f"Expected a list of names for {key} in {machine_vars}.")
            settings[key] = value
    return settings


def enabled(value):
    return str(value).lower() in ("true", "yes", "on", "1")


def command_groups(distro, settings):
    yield "Setup", ["vm-setup", "ansible-pull", "git", "curl"]
    if distro == "arch":
        packages = set(settings["pacman_packages"]) - set(settings["pacman_packages_exclude"])
        yield "pacman", packages
    else:
        packages = set(settings["apt_packages"])
        if distro == "debian":
            packages.update(settings["debian_apt_packages"])
            yield "Debian tools", ["drawio", "dust"]
        if settings["chromium_source"] == "apt":
            packages.add("chromium")
        packages.difference_update(settings["apt_packages_exclude"])
        yield "apt", packages
        if distro == "ubuntu":
            snaps = set(settings["snap_packages"])
            if settings["chromium_source"] == "snap":
                snaps.add("chromium")
            yield "snap", snaps

    yield "Python", ["uv"] + [f"python{version}" for version in settings["uv_python_versions"]]
    yield "uv tools", [tool.split()[0].partition("[")[0] for tool in settings["uv_tools"]]
    if ("rust" if distro == "arch" else "cargo") in packages:
        yield "Cargo tools", ["taplo"]
    yield "Node.js", ["pnpm", "node"] + settings["pnpm_global_packages"]
    yield "CLI tools", ["gh", "docker", "rtk", "rclone", "speedtest", "duckdb", "lazydocker", "lazygit",
                        "yq", "actionlint", "dive", "watchexec", "starship"]
    is_wsl = settings.get("is_wsl", "microsoft" in platform.release().lower())
    if enabled(settings["plasma_enabled"]) and not enabled(is_wsl):
        yield "KDE Plasma", ["plasmashell", "dolphin", "konsole"]
    if enabled(settings["nvidia_enabled"]):
        yield "NVIDIA", ["nvcc", "nvidia-ctk", "nvtop"]


def available(command):
    # Debian can omit sbin from a regular user's PATH.
    return shutil.which(command) or (
        command in ("iptables", "ufw") and shutil.which(command, path="/usr/sbin:/sbin")
    )


def main(distro, machine_vars):
    settings = load_settings(distro, machine_vars)
    print(f"vm-setup doctor ({distro})")
    missing_tools = False
    for label, packages in command_groups(distro, settings):
        commands = {cmd for pkg in packages for cmd in PACKAGE_COMMANDS.get(pkg, pkg).split()}
        if not commands:
            continue
        missing = sorted(cmd for cmd in commands if not available(cmd))
        if missing:
            print(f"[FAIL] {label} — missing {', '.join(missing)}")
            missing_tools = True
        else:
            print(f"[OK] {label}")

    if missing_tools:
        print("Check your PATH and run vm-setup to install missing tools.")

    if Path("/run/systemd/system").is_dir():
        try:
            subprocess.run(["systemctl", "is-active", "--quiet", "docker.service"],
                           check=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            print("[FAIL] Docker service — check systemctl status docker.service")
            return 1
        print("[OK] Docker service")

    if missing_tools:
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
