# mc-discord-status

Posts the status of your Minecraft server to Discord. It watches the logs of a `systemd` user service and uses only Python's standard library.

## What it shows

| Card | When |
| :--- | :--- |
| 🟡 Starting | The service starts. After one full start, shows a countdown based on the last load time. |
| 🟢 Online | ModernFix reports `Dedicated server took … seconds to load`. Without ModernFix, Minecraft's full `Done (…s)! For help, type "help"` line. Lists online players. |
| 🔴 Offline | The server begins a normal stop |
| 💥 Crashed | A fatal log message appears, or the service fails |

- The Online card also shows the next restart (from `<service>-restart.timer`), the newest backup in `~/<service>/backups`, TPS, RAM, free disk, Chunky progress and a map link. It refreshes every 5 minutes. A detail that cannot be read is left out.
- TPS and Chunky progress need a Podman container with the same name as the service, with RCON enabled.
- Set the map link with `mc-discord --set-map http://your-address:8100`, then restart the watcher.
- One status card is edited in place as the server changes state and players join or leave.
- A crash also sends a separate alert, to a second channel if you set one. With one channel, you see both the updated card and the alert.
- Ordinary mod exceptions and player chat do not trigger events.

## Requirements

- Linux with `systemd`, with your server running as a **user** service
- Python 3.8+
- `curl` (for the installer)
- A Discord webhook URL (**Channel Settings → Integrations → Webhooks → New Webhook**)

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/TempeNava/mc-discord-status/main/install.sh | bash
```

Setup asks for:

1. The main webhook URL
2. A crash webhook URL (optional, press Enter to use the main one)
3. Service names, comma-separated (for example `linggango,minecraft`)

It installs the script to `~/.local/bin/mc-discord`, saves the webhooks to `~/.config/mc-discord/config.json` (readable only by you), and starts one watcher per service, also after reboots.

Setup replaces any existing `~/.config/systemd/user/mc-discord@.service`.

## Update

Run the install command again. Setup asks for your settings again.

## Commands

Use `~/.local/bin/mc-discord` if `mc-discord` is not found. Replace `linggango` with your service name.

| Task | Command |
| :--- | :--- |
| Change settings or add servers | `mc-discord --setup` |
| Watcher status | `systemctl --user status mc-discord@linggango` |
| Restart watcher | `systemctl --user restart mc-discord@linggango` |
| Stop and disable watcher | `systemctl --user disable --now mc-discord@linggango` |
| Watcher logs | `journalctl --user -u mc-discord@linggango -f` |

## Troubleshooting

- **No messages:** check the watcher logs. The watcher only sees log lines written while it is running.
- **Wrong or early status:** look at what the server logged with `journalctl --user -u linggango -b`.
- **Notifications appear twice:** another notifier is probably running too. Disable one.

## Tests

```bash
python3 test_mc_discord.py
```
