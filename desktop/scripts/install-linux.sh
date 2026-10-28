#!/usr/bin/env sh
# Install an already-extracted application for the current user, without sudo.
set -eu
SOURCE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DESTINATION="${XDG_DATA_HOME:-$HOME/.local/share}/tea-vpn"
APPLICATIONS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$DESTINATION" "$APPLICATIONS"
if [ "$SOURCE" != "$DESTINATION" ]; then cp -R "$SOURCE"/. "$DESTINATION"/; fi
chmod +x "$DESTINATION/tea-vpn"
# Escape desktop-entry quoted command arguments.
ESCAPED_DESTINATION=$(printf '%s' "$DESTINATION" | sed 's/\\/\\\\/g; s/"/\\"/g; s/`/\\`/g; s/\$/\\$/g; s/%/%%/g')
cat > "$APPLICATIONS/tea-vpn.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=TEA VPN
Comment=TEA VPN offline demo
Exec="$ESCAPED_DESTINATION/tea-vpn"
Icon=$DESTINATION/tea-vpn.png
Terminal=false
Categories=Network;
StartupWMClass=tea-vpn
DESKTOP
printf 'TEA VPN installed for this user: %s\n' "$DESTINATION"
