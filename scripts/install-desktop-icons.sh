#!/usr/bin/env bash
# Install custom ANPM icons for WSLg (.desktop + hicolor icon theme) and Windows Start Menu (.lnk + .ico).
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd -P)
assets="$root/web/assets"

# 1. Install hicolor icons for WSLg / Linux desktop entries
for size in 16 32 48 64 128 256; do
    dest="$HOME/.local/share/icons/hicolor/${size}x${size}/apps"
    mkdir -p "$dest"
    cp "$assets/anpm-icon-${size}.png" "$dest/anpm.png"
done
mkdir -p "$HOME/.local/share/icons/hicolor/scalable/apps"
cp "$assets/anpm-icon.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/anpm.svg"
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

# 2. Update WSLg .desktop entry with custom Icon + StartupWMClass (replaces Linux penguin)
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/anpm-path.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ANPM Research Console
Comment=Adaptive Neural Pathway Memory — Live Composition, Memory & Experiments
Exec=/bin/bash "$root/scripts/launch-web-desktop.sh"
Icon=$HOME/.local/share/icons/hicolor/256x256/apps/anpm.png
StartupWMClass=anpm-desktop
Terminal=false
Categories=Science;Development;
EOF

# 3. Install Windows .ico and Start Menu shortcut when running inside WSL
if command -v powershell.exe >/dev/null 2>&1; then
    win_local=$(cmd.exe /C "echo %LOCALAPPDATA%" </dev/null 2>/dev/null | tr -d '\r\n' || true)
    win_roaming=$(cmd.exe /C "echo %APPDATA%" </dev/null 2>/dev/null | tr -d '\r\n' || true)
    if [[ -n "$win_local" && -n "$win_roaming" ]]; then
        wsl_local=$(wslpath -u "$win_local")
        mkdir -p "$wsl_local/ANPM"
        cp "$assets/anpm-icon.ico" "$wsl_local/ANPM/anpm-icon.ico"
        powershell.exe -NoProfile -NonInteractive -Command "
            \$ws = New-Object -ComObject WScript.Shell;
            \$lnk = \$ws.CreateShortcut('${win_roaming}\\Microsoft\\Windows\\Start Menu\\Programs\\ANPM Research Console.lnk');
            \$lnk.TargetPath = 'wsl.exe';
            \$lnk.Arguments = '-e bash -lc \"/bin/bash /home/david/projects/anpm/scripts/launch-web-desktop.sh\"';
            \$lnk.IconLocation = '${win_local}\\ANPM\\anpm-icon.ico,0';
            \$lnk.Description = 'ANPM Research Console';
            \$lnk.WindowStyle = 7;
            \$lnk.Save();
        " </dev/null >/dev/null
    fi
fi

echo "Installed custom ANPM icons for WSLg and Windows Start Menu."
