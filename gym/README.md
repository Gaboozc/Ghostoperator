# Gimnasio local

Entorno para entrenar y medir el agente sin el evento: un escritorio VNC con el mismo contrato que el del reto
(`/websockify`, `/health`, `/__reset`, `/__check`) y apps de prueba con trampas reales.

| App | Qué es | Casos |
|---|---|---|
| `apps/clinica` | Réplica de «Clínica Los Cerezos · Sede Chapinero v4.2», la app del set oculto del Reto 2, reconstruida desde las trazas de la corrida 3 (`eval/clinica/evidencia/`) | `eval/cases/clinica/C01…C56` (las 56 instrucciones reales) |

## Piezas

```
Windows                                WSL (Ubuntu)
agente  (uvicorn :8000, .venv)  --ws-->  desktop/server.py :6080 ── /websockify ⇄ x11vnc :5900 ⇄ Xvfb :1 (1280×800)
eval/harness.py  ------HTTP------------> /__reset · /__check  ──>  apps/<app>/app.py :5000  <── Chrome --kiosk
```

- `apps/clinica/mundo.py`: semilla determinista (fondo aleatorio con semilla fija + escenarios escritos a mano para cada tarea).
- `apps/clinica/app.py`: la app (HTML sin JavaScript) y `/__check`, que compara los cambios con `diff_esperado` y `lista_blanca`
  y da los mismos tres chequeos del evento.
- `apps/clinica/casos.py`: genera los 56 casos; calcula las respuestas de la semilla y comprueba los cupos.
- `apps/clinica/resolver.py`: resuelve cada caso «a mano» por HTTP. Debe dar 56/56 y ningún caso debe pasar sin hacer nada.

## Uso

```bash
# una vez (pide la contraseña de sudo de WSL)
wsl -d Ubuntu -- bash gym/desktop/setup.sh

# levantar el escritorio con la clínica (dejarlo corriendo)
wsl -d Ubuntu -- bash gym/desktop/start.sh clinica

# en Windows: el agente y el arnés (el OCR necesita la ruta de Tesseract)
TESSERACT_CMD="C:/Program Files/Tesseract-OCR/tesseract.exe" .venv/Scripts/python -m uvicorn agent.api:app --port 8000
AGENT_URL=http://localhost:8000 DESKTOP_URL=ws://localhost:6080/websockify DESKTOP_PASSWORD=gym2026 \
DESKTOP_TOKEN=gym-local CASES_DIR=eval/cases/clinica .venv/Scripts/python eval/harness.py C14 C15 C44
```

Notas de WSL:
- Lanzar `start.sh` desde PowerShell: Git Bash reescribe `/mnt/c/...` como `C:/Program Files/Git/mnt/c/...`
  (en Git Bash, anteponer `MSYS_NO_PATHCONV=1`).
- WSLg exporta variables de Wayland: `start.sh` las quita, si no x11vnc se niega a arrancar y Chrome pinta en la
  pantalla de Windows. El aviso de Xvfb sobre `/tmp/.X11-unix` (montado en solo lectura) es inofensivo.
- Si no recuerdas la contraseña de sudo: `wsl -d Ubuntu -u root -- passwd <usuario>`.

Probar las acciones del agente sin modelo (OCR, navegar, escribir, clic) contra la réplica: `pruebas/acciones.py`
escribe en cada campo de texto de cada pantalla con filtros o formulario, envía y compara con lo que recibió la app
(sonda `/__ultimo`). Debe dar 38/38.

```bash
PYTHONUTF8=1 .venv/Scripts/python gym/pruebas/acciones.py [citas crear_paciente ...] [--json salida.json]
```

Comprobar el gimnasio sin el agente: `python gym/apps/clinica/casos.py && python gym/apps/clinica/resolver.py`.

## Trampas que imita la clínica (vistas en las trazas reales)

- Filtros en dos filas: un clic 20 px bajo el campo cae en la etiqueta «Fecha hasta» y enfoca ese campo.
- «Valor no válido» bajo el campo; búsqueda por nombre exacta con tildes («Nunez» no encuentra «Núñez»).
- Documentos y teléfonos solo con dígitos (rechaza «19.222.336» y «316 555 0099»).
- Aviso «Novedades de la versión 4.2» al abrir; submenús que abren con el mouse encima; formularios que aplican sin cerrarse.
- Una cita cancelada no se reactiva; una factura con pagos aplicados no se anula sin reversarlos; en la bitácora solo se
  revierte el cambio más reciente de un campo y nunca si deja un cupo ocupado.
- «Hoy» es martes 13/10/2026; "ayer", "el sábado" y "la semana pasada" se cuentan desde ahí.

Las respuestas son de la réplica, no de la app real: sirven para comparar versiones del agente entre sí, no para
predecir un puntaje exacto en el evento.
