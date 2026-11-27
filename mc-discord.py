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
STATE_DIR = CONFIG_DIR / "states"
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
    "crashed": {
        "title": "💥 Server Crashed!",
        "description": "The server encountered a fatal error and went down unexpectedly.",
        "color": 0x992D22,
    },
}


def load_config() -> dict:
    if not CONFIG_FILE.exists():
        print("Config not found. Run with --setup first.", file=sys.stderr)
        sys.exit(1)
    return json.loads(CONFIG_FILE.read_text())


def get_state_file(server_name: str) -> Path:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return STATE_DIR / f"{server_name}.json"


def load_server_state(server_name: str) -> dict:
    sf = get_state_file(server_name)
    if sf.exists():
        return json.loads(sf.read_text())
    return {"message_id": None, "players": []}


def save_server_state(server_name: str, state_data: dict):
    sf = get_state_file(server_name)
    sf.write_text(json.dumps(state_data, indent=2))


def send_or_edit_embed(webhook_url: str, server_name: str, state_key: str, extra: str = ""):
    config = load_config()
    server_state = load_server_state(server_name)
    
    state = STATES[state_key]
    desc = state["description"]
    
    players = server_state.get("players", [])
    if state_key == "open":
        if players:
            desc += f"\n\n👥 **Online Players ({len(players)}):** " + ", in `".join(players) + "`"
        else:
            desc += f"\n\n👥 **Online Players (0):** None"
            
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

    message_id = server_state.get("message_id")
    
    # If we have an existing message ID, PATCH (edit) it; otherwise POST a new one
    if message_id and state_key in ["starting", "open", "closing"]:
        target_url = f"{webhook_url}/messages/{message_id}"
        method = "PATCH"
    else:
        target_url = f"{webhook_url}?wait=true"
        method = "POST"

    req = urllib.request.Request(
        target_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "mc-discord-status/1.0",
        },
        method=method,
    )
    
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if method == "POST":
                res_data = json.loads(resp.read().decode())
                server_state["message_id"] = res_data.get("id")
                save_server_state(server_name, server_state)
    except Exception as e:
        print(f"Failed to send/edit webhook message: {e}", file=sys.stderr)
        # If editing failed because message was deleted, reset message_id and post fresh
        if method == "PATCH":
            server_state["message_id"] = None
            save_server_state(server_name, server_state)
            send_or_edit_embed(webhook_url, server_name, state_key, extra)


def run_setup():
    print("=== MC Discord Status Setup ===")
    while True:
        webhook_url = input("Paste your main Discord Webhook URL: ").strip()
        if webhook_url.startswith("https://"):
            break
        print("Invalid URL. Must start with https://")

    crash_webhook = input("Paste a separate Crash Webhook URL (optional, press Enter to use main): ").strip()
    if not crash_webhook:
        crash_webhook = webhook_url

    servers_raw = input("Enter systemd service names to watch (comma-separated, e.g. linggango): ").strip()
    servers = [s.strip() for s in servers_raw.split(",") if s.strip()]
    if not servers:
        print("No services entered. Exiting.")
        sys.exit(1)

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps({"webhook_url": webhook_url, "crash_webhook": crash_webhook}, indent=2))
    os.chmod(CONFIG_FILE, 0o600)

    bin_dir = Path.home() / ".local" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    installed_script = bin_dir / "mc-discord"
    installed_script.write_text(Path(__file__).read_text())
    os.chmod(installed_script, 0o755)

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

    user = getpass.getuser()
    subprocess.run(["loginctl", "enable-linger", user], check=False)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    
    for srv in servers:
        subprocess.run(["systemctl", "--user", "enable", "--now", f"mc-discord@{srv}"], check=True)
        print(f"[OK] Enabled & started mc-discord@{srv}")

    print("\nSetup complete!")


def watch_server(server_name: str):
    config = load_config()
    webhook_url = config["webhook_url"]
    crash_webhook = config.get("crash_webhook", webhook_url)

    cmd = ["journalctl", "--user", "-u", server_name, "-f", "-n", "0", "-o", "cat"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)

    re_starting = re.compile(r"\]: Starting minecraft server version (.+)")
    re_done = re.compile(r"\]: Done \(([^)]+)\)")
    re_stopping = re.compile(r"\]: Stopping server")
    re_join = re.compile(r"\]: ([A-Za-z0-9_]{3,16}) joined the game")
    re_leave = re.compile(r"\]: ([A-Za-z0-9_]{3,16}) left the game")
    re_crash = re.compile(r"(Exception|Error:|FATAL|Crash Report)", re.IGNORECASE)

    server_state = load_server_state(server_name)
    server_state["players"] = []
    save_server_state(server_name, server_state)

    is_running = False

    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        
        if m := re_starting.search(line):
            is_running = True
            server_state["players"] = []
            save_server_state(server_name, server_state)
            send_or_edit_embed(webhook_url, server_name, "starting", f"Version {m.group(1)}")
            
        elif m := re_done.search(line):
            is_running = True
            send_or_edit_embed(webhook_url, server_name, "open", f"Loaded in {m.group(1)}")
            
        elif re_stopping.search(line):
            is_running = False
            server_state["players"] = []
            save_server_state(server_name, server_state)
            send_or_edit_embed(webhook_url, server_name, "closing")
            
        elif m := re_join.search(line):
            player = m.group(1)
            if player not in server_state["players"]:
                server_state["players"].append(player)
                save_server_state(server_name, server_state)
                if is_running:
                    send_or_edit_embed(webhook_url, server_name, "open")
                    
        elif m := re_leave.search(line):
            player = m.group(1)
            if player in server_state["players"]:
                server_state["players"].remove(player)
                save_server_state(server_name, server_state)
                if is_running:
                    send_or_edit_embed(webhook_url, server_name, "open")
                    
        elif is_running and re_crash.search(line):
            # Send crash alert to the separate crash webhook channel
            send_or_edit_embed(crash_webhook, server_name, "crashed", line[:100])
            is_running = False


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