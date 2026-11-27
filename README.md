# mc-discord-status

A lightweight, zero-dependency Linux daemon that watches your Minecraft `systemd` user services and posts stylized status embeds (Starting, Online, Offline) to a Discord channel via Webhooks.

## Features
- **One-Command Setup:** Downloads, installs, and configures everything in a single terminal command.
- **Rich Discord Embeds:** Color-coded status cards with Minecraft version, world load time, and timestamps.
- **Survives Reboots:** Automatically configures `systemd --user` and enables user lingering so notifications start on boot alongside your server.
- **Zero Dependencies:** Uses only Python 3's built-in standard library.

## Requirements
- Linux with `systemd`
- Python 3.8+
- `curl`
- A Discord Webhook URL (**Channel Settings → Integrations → Webhooks → New Webhook**)

## Quick Install (One-Command Setup)

Run this single command in your terminal:

```bash
curl -fsSL [https://raw.githubusercontent.com/TempeNava/mc-discord-status/main/install.sh](https://raw.githubusercontent.com/TempeNava/mc-discord-status/main/install.sh) | bash
```

The interactive setup will prompt you for:
1. **Discord Webhook URL** (stored privately at `~/.config/mc-discord/config.json` with `chmod 600`).
2. **Service names** to monitor (comma-separated, e.g., `linggango,minecraft`).

Once finished, the watcher starts immediately and is enabled to start automatically every time your machine reboots.

## Command Reference

### CLI Commands (`mc-discord`)
*(Note: If `~/.local/bin` is not in your `$PATH`, use `~/.local/bin/mc-discord` instead.)*

| Command | Description |
| :--- | :--- |
| `mc-discord --setup` | Re-run the setup wizard to change your Webhook URL or add new servers. |
| `mc-discord --watch <service>` | Run the log watcher manually in the foreground (useful for debugging). |
| `mc-discord --help` | Show available CLI options. |

### Service Management (`systemd`)
Replace `<service>` with your Minecraft service name (for example, `linggango`):

| Task | Command |
| :--- | :--- |
| **Check watcher status** | `systemctl --user status mc-discord@<service>` |
| **Start notifications** | `systemctl --user start mc-discord@<service>` |
| **Stop notifications** | `systemctl --user stop mc-discord@<service>` |
| **Restart watcher** | `systemctl --user restart mc-discord@<service>` |
| **Enable on boot** | `systemctl --user enable --now mc-discord@<service>` |
| **Disable on boot** | `systemctl --user disable --now mc-discord@<service>` |
| **View live watcher logs** | `journalctl --user -u mc-discord@<service> -f` |
| **Verify boot persistence** | `loginctl show-user $USER \| grep Linger` (should output `Linger=yes`) |

## Uninstall

To completely remove the service, binary, and stored webhook URL:

```bash
systemctl --user disable --now "mc-discord@*"
rm -f ~/.config/systemd/user/mc-discord@.service ~/.local/bin/mc-discord
rm -rf ~/.config/mc-discord
systemctl --user daemon-reload
```