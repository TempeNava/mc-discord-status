#!/usr/bin/env python3
import argparse
import getpass
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "mc-discord"
CONFIG_FILE = CONFIG_DIR / "config.json"
SYSTEMD_DIR = Path.home() / ".config" / "systemd" / "user"
SERVICE_FILE = SYSTEMD_DIR / "mc-discord@.service"

STATES = {
    "starting": {
        "title": "🟡 Server Starting...",
        "description": "World is loading. Hang tight!",
        "color": 0xFEE75C,
    },
    "open": {
        "title": "🟢 Server Online",
        "description": "The server is up and ready for players!",
        "color": 0x57F287,
    },
    "closing": {
        "title": "🔴 Server Offline",
        "description": "The server is shutting down. See you next time!",
        "color": 0xED4245,
    },
}


def load_config() -> dict:
    if not CONFIG_FILE.exists():
        print("Config not found. Run with --setup first.", file=sys.stderr)
        sys.exit(1)
    return json.loads(CONFIG_FILE.read_text())


def send_embed(webhook_url: str, server_name: str, state_key: str, extra: str = ""):
    state = STATES[state_key]
    desc = state["description"]
    if extra:
        desc += f"\n**Details:** `{extra}`"

    payload = {
        "username": "Server Status",
        "embeds": [
            {
                "title": f"{state['title']} — {server_name}",
                "description": desc,
                "color": state["color"],
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "footer": {"text": f"Service: {server_name}.service"},
            }
        ],
    }

    req = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "mc-discord-status/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10):
            pass
    except Exception as e:
        print(f"Failed to send webhook: {e}", file=sys.stderr)


def run_setup():
    print("=== MC Discord Status Setup ===")

    # 1. Ask for Discord Webhook URL in terminal
    while True:
        webhook_url = input("Paste your Discord Webhook URL: ").strip()
        if webhook_url.startswith("https://"):
            break
        print("Invalid URL. It must start with https:// (try again).")

    # 2. Ask which Minecraft systemd services to watch
    servers_raw = input(
        "Enter systemd service names to watch (comma-separated, e.g. linggango,minecraft): "
    ).strip()
    servers = [s.strip() for s in servers_raw.split(",") if s.strip()]
    if not servers:
        print("No services entered. Exiting.")
        sys.exit(1)

    # 3. Save config securely (chmod 600)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps({"webhook_url": webhook_url}, indent=2))
    os.chmod(CONFIG_FILE, 0o600)

    # 4. Install executable to ~/.local/bin/mc-discord
    bin_dir = Path.home() / ".local" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    installed_script = bin_dir / "mc-discord"
    installed_script.write_text(Path(__file__).read_text())
    os.chmod(installed_script, 0o755)

    # 5. Create systemd user service template
    SYSTEMD_DIR.mkdir(parents=True, exist_ok=True)
    unit_content = f"""[Unit]
Description=Discord stylized status messages for %i
After=network-online.target {servers[0]}.service

[Service]
ExecStart={installed_script} --watch %i
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
"""
    SERVICE_FILE.write_text(unit_content)

    # 6. Enable linger so user services start automatically on reboot without login
    user = getpass.getuser()
    subprocess.run(["loginctl", "enable-linger", user], check=False)

    # 7. Reload systemd and enable services now + on boot
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    for srv in servers:
        subprocess.run(
            ["systemctl", "--user", "enable", "--now", f"mc-discord@{srv}"],
            check=True,
        )
        print(f"[OK] Enabled & started mc-discord@{srv} (will auto-start on boot)")

    print("\nAll done! Your server status will post to Discord automatically, even after reboots.")


def watch_server(server_name: str):
    config = load_config()
    webhook_url = config["webhook_url"]

    cmd = ["journalctl", "--user", "-u", server_name, "-f", "-n", "0", "-o", "cat"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)

    re_starting = re.compile(r"\]: Starting minecraft server version (.+)")
    re_done = re.compile(r"\]: Done \(([^)]+)\)")
    re_stopping = re.compile(r"\]: Stopping server")

    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        if m := re_starting.search(line):
            send_embed(webhook_url, server_name, "starting", f"Version {m.group(1)}")
        elif m := re_done.search(line):
            send_embed(webhook_url, server_name, "open", f"Loaded in {m.group(1)}")
        elif re_stopping.search(line):
            send_embed(webhook_url, server_name, "closing")


def main():
    parser = argparse.ArgumentParser(description="Minecraft to Discord Status Notifier")
    parser.add_argument("--setup", action="store_true", help="Run interactive terminal setup")
    parser.add_argument("--watch", metavar="SERVICE", help="Watch a systemd user service")
    args = parser.parse_args()

    if args.setup:
        run_setup()
    elif args.watch:
        watch_server(args.watch)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
