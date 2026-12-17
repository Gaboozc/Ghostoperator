#!/usr/bin/env bash
# Levanta el escritorio local del gimnasio en WSL: Xvfb 1280x800 + app + x11vnc + server.py (que lanza Chrome en kiosko).
# Uso (desde Windows):  wsl -d Ubuntu -- bash /mnt/c/.../Ghostoperator/gym/desktop/start.sh [clinica]
# Luego, desde Windows: DESKTOP_URL=ws://localhost:6080/websockify  DESKTOP_PASSWORD=$GYM_PASSWORD  DESKTOP_TOKEN=$GYM_TOKEN
set -euo pipefail

APP_NAME="${1:-clinica}"
AQUI="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$AQUI/../.." && pwd)"
VENV="${VENV:-$HOME/ghostop-venv}"
export GYM_TOKEN="${GYM_TOKEN:-gym-local}"
export GYM_PASSWORD="${GYM_PASSWORD:-gym2026}"   # VNC usa como máximo 8 caracteres
export DISPLAY=:1
# WSLg exporta Wayland: x11vnc se niega a correr y Chrome pintaría en la pantalla de Windows en vez de en Xvfb
unset WAYLAND_DISPLAY XDG_SESSION_TYPE
export APP_URL="http://127.0.0.1:5000"
LOGS="$HOME/gym-logs"
mkdir -p "$LOGS"

pids=()
limpiar() { kill "${pids[@]}" 2>/dev/null || true; pkill -f "gym-chrome" 2>/dev/null || true; }
trap limpiar EXIT INT TERM

pkill -f "Xvfb :1" 2>/dev/null || true
pkill -f "x11vnc.*5900" 2>/dev/null || true
sleep 0.5

Xvfb :1 -screen 0 1280x800x24 -nolisten tcp >"$LOGS/xvfb.log" 2>&1 &
pids+=($!)
sleep 1

(cd "$REPO/gym/apps/$APP_NAME" && exec "$VENV/bin/uvicorn" app:app --host 127.0.0.1 --port 5000 --log-level warning) >"$LOGS/app.log" 2>&1 &
pids+=($!)

x11vnc -storepasswd "$GYM_PASSWORD" "$HOME/.gym-vncpass" >/dev/null 2>&1
x11vnc -display :1 -rfbauth "$HOME/.gym-vncpass" -rfbport 5900 -localhost -forever -shared -noxdamage -nowf -quiet >"$LOGS/x11vnc.log" 2>&1 &
pids+=($!)

for _ in $(seq 1 30); do curl -sf "$APP_URL/health" >/dev/null && break; sleep 0.3; done

echo "escritorio del gimnasio ($APP_NAME): ws://localhost:6080/websockify  (logs en $LOGS)"
cd "$AQUI"
"$VENV/bin/uvicorn" server:app --host 0.0.0.0 --port 6080 --log-level warning
