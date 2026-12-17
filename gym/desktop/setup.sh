#!/usr/bin/env bash
# Instala el escritorio local del gimnasio en WSL (Ubuntu): Xvfb + x11vnc + Google Chrome + venv propio.
# Uso (desde Windows):  wsl -d Ubuntu -- bash /mnt/c/.../Ghostoperator/gym/desktop/setup.sh
set -euo pipefail

VENV="$HOME/ghostop-venv"

sudo apt-get update
sudo apt-get install -y --no-install-recommends \
    xvfb x11vnc xdotool curl fonts-dejavu-core fonts-liberation \
    python3-venv python3-pip wget ca-certificates

# Chrome desde el .deb oficial (el chromium de Ubuntu es snap y no corre bien en WSL)
if ! command -v google-chrome >/dev/null; then
    tmp=$(mktemp -d)
    wget -q -O "$tmp/chrome.deb" https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
    sudo apt-get install -y "$tmp/chrome.deb"
    rm -rf "$tmp"
fi

# venv propio del gimnasio (nunca pip a secas)
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install fastapi "uvicorn[standard]" websockets httpx python-multipart

echo "listo: $(google-chrome --version), venv en $VENV"
