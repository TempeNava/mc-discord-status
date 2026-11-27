#!/usr/bin/env bash
set -euo pipefail

REPO_RAW="https://raw.githubusercontent.com/TempeNava/mc-discord-status/main"
BIN_DIR="$HOME/.local/bin"
TARGET="$BIN_DIR/mc-discord"

mkdir -p "$BIN_DIR"
echo "Downloading mc-discord..."
curl -fsSL "$REPO_RAW/mc-discord.py" -o "$TARGET"
chmod +x "$TARGET"

# Reconnect stdin to /dev/tty so interactive prompts work during curl | bash
"$TARGET" --setup < /dev/tty