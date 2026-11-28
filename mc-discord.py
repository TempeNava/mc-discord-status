#!/usr/bin/env python3
import argparse
import getpass
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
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


def send_or_edit_embed(webhook_url: str, server_name: str, server_state: dict, state_key: str,
                       extra: str = "", alert: bool = False):
    """Edit the live status card, or post a new one. alert=True posts a one-off message."""
    state = STATES[state_key]
    desc = state["description"]
    
    players = server_state.get("players", [])
    if state_key == "open":
        if players:
            desc += f"\n\n👥 **Online Players ({len(players)}):** " + ", ".join(f"`{p}`" for p in players)
        else:
            desc += f"\n\n👥 **Online Players (0):** None"
            
    if state_key == "starting" and server_state.get("load_seconds") and server_state.get("started_at"):
        # Discord renders this as a live countdown, so no repeated edits are needed.
        eta = int(server_state["started_at"] + server_state["load_seconds"])
        desc += f"\n\n⏳ **Expected ready:** <t:{eta}:R>"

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

    message_id = None if alert else server_state.get("message_id")
    if message_id:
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
            if method == "POST" and not alert:
                server_state["message_id"] = json.loads(resp.read().decode()).get("id")
                save_server_state(server_name, server_state)
    except Exception as e:
        print(f"Failed to send/edit webhook message: {e}", file=sys.stderr)
        # Post a fresh card only if the old one was deleted, not on a network blip.
        if method == "PATCH" and isinstance(e, urllib.error.HTTPError) and e.code == 404:
            server_state["message_id"] = None
            send_or_edit_embed(webhook_url, server_name, server_state, state_key, extra)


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
After=network-online.target %i.service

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
        subprocess.run(["systemctl", "--user", "enable", f"mc-discord@{srv}"], check=True)
        # restart, so re-running setup also loads the new script
        subprocess.run(["systemctl", "--user", "restart", f"mc-discord@{srv}"], check=True)
        print(f"[OK] Enabled & started mc-discord@{srv}")

    print("\nSetup complete!")


# Server log lines only: no "<" before the message, so player chat cannot fake an event.
LOG = r"^[^<]*\]: "
RE_STARTING = re.compile(LOG + r"Starting minecraft server version (.+)")
# The full vanilla ready line. Mods also print "Done (...)" while still loading.
RE_DONE = re.compile(LOG + r'Done \(([\d.,]+s)\)! For help, type "help"')
# Forge packs refuse logins long after "Done"; with ModernFix, wait for its load report instead.
RE_MODERNFIX = re.compile(r"^[^<]*modernfix", re.IGNORECASE)
RE_LOADED = re.compile(LOG + r"Dedicated server took ([\d.,]+) seconds to load")
RE_STOPPING = re.compile(LOG + r"Stopping server$")
RE_JOIN = re.compile(LOG + r"([A-Za-z0-9_]{3,16}) joined the game$")
RE_LEAVE = re.compile(LOG + r"([A-Za-z0-9_]{3,16}) left the game$")
# Only fatal messages: modded servers log harmless exceptions all the time.
RE_CRASH = re.compile(
    LOG + r"(Encountered an unexpected exception|Failed to start the minecraft server"
    r"|This crash report has been saved to|Considering it to be crashed)"
)
# Written by systemd itself; catches kills and crashes during mod loading.
RE_UNIT_FAILED = re.compile(r"^\S+\.service: Failed with result")
# systemd logs this at once; Minecraft's own first line only comes after Forge loads the mods.
RE_UNIT_START = re.compile(r"^(Starting|Started) \S+\.service\b")


def handle_line(line: str, server_name: str, state: dict, webhook_url: str, crash_webhook: str):
    status = state.get("status")

    def update(new_status: str, extra: str = ""):
        # shortcut: if the watcher is down when a start ends, one estimate can be wrong.
        if new_status == "starting" and state.get("status") != "starting":
            state["started_at"] = time.time()
        elif new_status == "open" and state.get("status") == "starting" and state.get("started_at"):
            state["load_seconds"] = time.time() - state["started_at"]
        state["status"] = new_status
        if new_status != "open":
            state["players"] = []
        if new_status in ("closing", "crashed"):
            state["modernfix"] = False
        save_server_state(server_name, state)
        send_or_edit_embed(webhook_url, server_name, state, new_status, extra)

    if RE_MODERNFIX.search(line) and not state.get("modernfix"):
        state["modernfix"] = True
        save_server_state(server_name, state)

    if m := RE_STARTING.search(line):
        update("starting", f"Version {m.group(1)}")
    elif m := RE_LOADED.search(line):
        update("open", f"Loaded in {m.group(1)}s")
    elif m := RE_DONE.search(line):
        if not state.get("modernfix"):
            update("open", f"Loaded in {m.group(1)}")
    elif RE_STOPPING.search(line):
        if status != "crashed":
            update("closing")
    elif m := RE_JOIN.search(line) or RE_LEAVE.search(line):
        player = m.group(1)
        joined = bool(RE_JOIN.search(line))
        if joined != (player in state["players"]):
            state["players"].append(player) if joined else state["players"].remove(player)
            save_server_state(server_name, state)
            if status == "open":
                send_or_edit_embed(webhook_url, server_name, state, "open")
    elif (status in ("starting", "open") and RE_CRASH.search(line)) or (
        status not in ("closing", "crashed") and RE_UNIT_FAILED.search(line)
    ):
        update("crashed", line[:100])
        send_or_edit_embed(crash_webhook, server_name, state, "crashed", line[:100], alert=True)
    elif status != "starting" and RE_UNIT_START.search(line):
        update("starting")


def watch_server(server_name: str):
    config = load_config()
    webhook_url = config["webhook_url"]
    crash_webhook = config.get("crash_webhook", webhook_url)

    cmd = ["journalctl", "--user", "-u", server_name, "-f", "-n", "0", "-o", "cat"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, errors="replace")

    state = load_server_state(server_name)

    assert proc.stdout is not None
    for line in proc.stdout:
        handle_line(line.strip(), server_name, state, webhook_url, crash_webhook)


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
