"""Escritorio local del gimnasio: imita el escritorio del evento en un solo puerto.

  /websockify   WebSocket (subprotocolo "binary") que reenvía bytes al x11vnc local (RFB real, con contraseña)
  GET  /health  {"ok": true}
  POST /__reset recarga la semilla de la app y reinicia el navegador en kiosko  (Authorization: Bearer <GYM_TOKEN>)
  POST /__check reenvía la prueba a la app                                       (mismo token)

Lo arranca start.sh; vive en WSL junto a Xvfb, x11vnc, Chrome y la app.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time

import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

TOKEN = os.environ.get("GYM_TOKEN", "gym-local")
APP_URL = os.environ.get("APP_URL", "http://127.0.0.1:5000")
VNC_PORT = int(os.environ.get("VNC_PORT", "5900"))
DISPLAY = os.environ.get("DISPLAY", ":1")
CHROME_PROFILE = os.environ.get("CHROME_PROFILE", "/tmp/gym-chrome")

app = FastAPI(title="Escritorio local del gimnasio")
_chrome: subprocess.Popen | None = None


def cerrar_chrome() -> None:
    if _chrome and _chrome.poll() is None:
        _chrome.terminate()
        try:
            _chrome.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _chrome.kill()


def lanzar_chrome() -> None:
    """Chrome en kiosko a pantalla completa (1280×800), perfil limpio en cada reset."""
    global _chrome
    cerrar_chrome()
    subprocess.run(["rm", "-rf", CHROME_PROFILE], check=False)
    # sin la burbuja de Google Translate (la UI de Chrome queda en inglés y ofrece traducir la página en español)
    os.makedirs(f"{CHROME_PROFILE}/Default", exist_ok=True)
    with open(f"{CHROME_PROFILE}/Default/Preferences", "w") as fh:
        json.dump({"translate": {"enabled": False}, "translate_blocked_languages": ["es"]}, fh)
    _chrome = subprocess.Popen(
        ["google-chrome", "--kiosk", f"--user-data-dir={CHROME_PROFILE}", "--no-first-run", "--no-default-browser-check",
         "--disable-translate", "--disable-features=Translate,TranslateUI", "--disable-infobars", "--disable-session-crashed-bubble",
         "--password-store=basic", "--window-position=0,0", "--window-size=1280,800", "--force-device-scale-factor=1",
         "--ozone-platform=x11", "--lang=es-CO", APP_URL + "/"],
        env={**os.environ, "DISPLAY": DISPLAY, "LANGUAGE": "es"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def autorizado(request: Request) -> bool:
    return request.headers.get("authorization", "") == f"Bearer {TOKEN}"


@app.on_event("startup")
def arrancar() -> None:
    lanzar_chrome()


@app.get("/health")
def health():
    return {"ok": True, "ranuras": 1}


@app.post("/__reset")
async def reset(request: Request):
    if not autorizado(request):
        return JSONResponse({"error": "token"}, 401)
    cerrar_chrome()  # antes del reset: un último pedido del Chrome viejo haría creer que el nuevo ya cargó
    async with httpx.AsyncClient() as c:
        r = await c.post(f"{APP_URL}/__reset", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=30)
        r.raise_for_status()
    lanzar_chrome()
    t0 = time.time()
    # Chrome recién lanzado ignora clics durante unos segundos aunque ya se vea: se espera a que pida la página
    # (la sonda /__ultimo de la app lo registra) y un margen para que pinte y tome el foco
    async with httpx.AsyncClient() as c:
        while time.time() - t0 < 20:
            await asyncio.sleep(0.3)
            u = (await c.get(f"{APP_URL}/__ultimo", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=5)).json()
            if u:  # cualquier pedido (después de "/" llega /favicon.ico y la sonda guarda solo el último)
                break
    await asyncio.sleep(2.0)
    return {"ok": True, "s": round(time.time() - t0, 1)}


@app.post("/__check")
async def check(request: Request):
    if not autorizado(request):
        return JSONResponse({"error": "token"}, 401)
    async with httpx.AsyncClient() as c:
        r = await c.post(f"{APP_URL}/__check", headers={"Authorization": f"Bearer {TOKEN}"}, content=await request.body(),
                         params=dict(request.query_params), timeout=30)
    return JSONResponse(r.json(), r.status_code)


@app.get("/__ultimo")
async def ultimo(request: Request):
    """Último envío del navegador a la app (lo usan las pruebas de acciones, no el arnés del evento)."""
    if not autorizado(request):
        return JSONResponse({"error": "token"}, 401)
    async with httpx.AsyncClient() as c:
        r = await c.get(f"{APP_URL}/__ultimo", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10)
    return JSONResponse(r.json(), r.status_code)


@app.websocket("/websockify")
async def websockify(ws: WebSocket):
    pedidos = ws.headers.get("sec-websocket-protocol", "")
    await ws.accept(subprotocol="binary" if "binary" in pedidos else None)
    reader, writer = await asyncio.open_connection("127.0.0.1", VNC_PORT)

    async def ws_a_vnc():
        try:
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                data = msg.get("bytes") or (msg.get("text") or "").encode()
                writer.write(data)
                await writer.drain()
        except (WebSocketDisconnect, ConnectionError):
            pass

    async def vnc_a_ws():
        try:
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                await ws.send_bytes(data)
        except (WebSocketDisconnect, ConnectionError, RuntimeError):
            pass

    tareas = [asyncio.create_task(ws_a_vnc()), asyncio.create_task(vnc_a_ws())]
    await asyncio.wait(tareas, return_when=asyncio.FIRST_COMPLETED)
    for t in tareas:
        t.cancel()
    writer.close()
    try:
        await ws.close()
    except RuntimeError:
        pass
