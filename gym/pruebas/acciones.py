"""Pruebas de las acciones del agente contra el gimnasio, sin modelo: el código del agente (OCR, navegar, escribir, clic)
contra la réplica, con la sonda /__ultimo para saber en qué campo cayó cada texto.

  escritura   en cada pantalla con filtros o formulario, `escribir` con "campo":"<etiqueta>" en cada campo de texto
              (lo que pide el modelo desde el hotfix 2), un clic en Filtrar/Aplicar y se compara lo que llegó a la app.
  busquedas   filtrar y leer la tabla en todas sus páginas (leer_tabla); se compara con lo que devuelve la app.
  flujos      tareas reales con los pasos que daría un modelo que no se equivoca; pasan si /__check da pass. Miden
              solo la parte del código: navegar, abrir el registro, escribir, elegir en desplegables y guardar.

Uso (con el escritorio del gimnasio corriendo):
  PYTHONUTF8=1 .venv/Scripts/python gym/pruebas/acciones.py [escritura|busquedas|flujos] [nombres ...] [--json salida.json]
"""
from __future__ import annotations

import asyncio
import html
import json
import os
import re
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
os.environ.setdefault("DATA_DIR", str(Path(tempfile.gettempdir()) / "ghostop-pruebas"))  # sin tocar ./data del agente
if not os.environ.get("TESSERACT_CMD") and Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe").exists():
    os.environ["TESSERACT_CMD"] = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "gym/apps/clinica"))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app as clinica  # noqa: E402
from agent.agent import Session, looks_modal  # noqa: E402
from agent.memory import Memory  # noqa: E402
from agent.rfb import RFBClient  # noqa: E402
from agent.trace import Trace  # noqa: E402

DESKTOP = os.environ.get("GYM_DESKTOP", "http://localhost:6080")
PASSWORD = os.environ.get("GYM_PASSWORD", "gym2026")
H = {"Authorization": f"Bearer {os.environ.get('GYM_TOKEN', 'gym-local')}"}

# pantalla: (ruta de menú, url para leer sus campos, botón que envía)
PANTALLAS = {
    "citas": (["Agenda", "Citas"], "/citas", "Filtrar"),
    "pacientes": (["Pacientes", "Lista de pacientes"], "/pacientes", "Filtrar"),
    "espera": (["Pacientes", "Lista de espera"], "/lista-espera", "Filtrar"),
    "facturas": (["Facturación", "Facturas"], "/facturas", "Filtrar"),
    "pagos": (["Facturación", "Pagos"], "/pagos", "Filtrar"),
    "autorizaciones": (["Facturación", "Autorizaciones"], "/autorizaciones", "Filtrar"),
    "bitacora": (["Herramientas", "Bitácora"], "/bitacora", "Filtrar"),
    "bloqueos": (["Agenda", "Bloqueos de agenda"], "/bloqueos", "Filtrar"),
    "crear_cita": (["Agenda", "Crear cita"], "/citas/nueva", "Aplicar"),
    "crear_paciente": (["Pacientes", "Crear paciente"], "/pacientes/nuevo", "Aplicar"),
    "crear_factura": (["Facturación", "Crear factura"], "/facturas/nueva", "Aplicar"),
}
CAMPO_TEXTO = re.compile(r'<span class="lt">([^<]*)</span><input type="text" name="([^"]+)"')


def campos_de(url: str) -> list[tuple[str, str]]:
    """(etiqueta, name) de cada campo de texto de la pantalla, leídos del HTML de la réplica."""
    c = TestClient(clinica.app)
    c.post("/__reset", headers=H)
    return [(html.unescape(e), n) for e, n in CAMPO_TEXTO.findall(c.get(url).text)]


async def abrir(vnc: RFBClient, nombre: str, op: str = "otra") -> Session:
    """Reset del gimnasio y una sesión del agente lista en la pantalla de inicio (aviso inicial cerrado)."""
    (await asyncio.to_thread(httpx.post, f"{DESKTOP}/__reset", headers=H, timeout=60)).raise_for_status()  # en un hilo: el ping del VNC sigue vivo
    sess = Session(f"prueba {nombre}", vnc, Trace(f"prueba-{nombre}", nombre), asyncio.Event())
    sess.mem = Memory("prueba acciones")
    sess.intent = {"op": op}
    for _ in range(20):  # Chrome tarda en pintar tras el reset: se espera al menú o al aviso
        s = await sess.look("inicio")
        if s.menu or looks_modal(s):
            break
        await asyncio.sleep(0.5)
    if not looks_modal(s):  # el menú se pinta antes que el aviso: una segunda mirada
        await asyncio.sleep(1.0)
        s = await sess.look("inicio")
    for _ in range(3):  # Chrome recién lanzado puede ignorar el primer clic (en el evento el aviso se cerró las 103 veces)
        if not looks_modal(s):
            break
        s = await sess.dismiss_start_modal(s)
        await asyncio.sleep(0.5)
    return sess


async def probar_escritura(vnc: RFBClient, nombre: str) -> dict:
    ruta, url, boton = PANTALLAS[nombre]
    campos = campos_de(url)
    sess = await abrir(vnc, nombre)
    ok, msg = await sess.navigate(ruta)
    if not ok:
        return {"pantalla": nombre, "error": msg, "campos": len(campos), "bien": 0}
    marcas = {}
    pasos = []
    for i, (etq, _) in enumerate(campos, 1):
        marca = f"zq{i:02d}"
        marcas[etq] = marca
        res = await sess.execute({"accion": "escribir", "campo": etq, "texto": marca})
        pasos.append(res.split(". Si querías", 1)[0])
    res = await enviar(sess, boton)
    llegado = (await asyncio.to_thread(httpx.get, f"{DESKTOP}/__ultimo", headers=H, timeout=10)).json()
    datos = llegado.get("form") or llegado.get("query") or {}
    donde = {v: k for k, v in datos.items() if v}
    detalle = []
    for etq, name in campos:
        cayo = donde.get(marcas[etq])
        detalle.append({"etiqueta": etq, "campo": name, "cayo_en": cayo, "ok": cayo == name})
    bien = sum(d["ok"] for d in detalle)
    return {"pantalla": nombre, "campos": len(campos), "bien": bien, "envio": res, "detalle": detalle, "pasos": pasos}


async def enviar(sess: Session, boton: str) -> str:
    """Clic en el botón que envía; si el OCR no lo leyó, Enter (lo que haría el modelo con clic_xy sobre la captura)."""
    visto = [e.text for e in sess.state.elements if e.role != "celda" and 0 < e.cy - 100 < 160]
    res = await sess.execute({"accion": "clic", "texto": boton})
    if "inexistente" in res:
        res = f"'{boton}' no leído por el OCR (veía: {visto}); " + await sess.execute({"accion": "tecla", "tecla": "enter"})
    return res


# ---------------------------------------------------------------------------------------------------- búsquedas
# (pantalla, filtros por etiqueta, los mismos filtros por nombre de parámetro para preguntarle a la app)
BUSQUEDAS = {
    "cita_por_id": ("citas", {"ID": "C-1402"}, {"id": "C-1402"}),
    "homonimos": ("pacientes", {"Nombre": "Carlos Andrés Núñez Vargas"}, {"nombre": "Carlos Andrés Núñez Vargas"}),
    "sin_tildes": ("pacientes", {"Nombre": "Carlos Andres Nunez Vargas"}, {"nombre": "Carlos Andres Nunez Vargas"}),
    "facturas_paciente": ("facturas", {"Paciente": "Héctor Zuluaga Pineda"}, {"paciente": "Héctor Zuluaga Pineda"}),
    "citas_de_un_dia": ("citas", {"Fecha desde": "22/10/2026", "Fecha hasta": "22/10/2026"}, {"desde": "22/10/2026", "hasta": "22/10/2026"}),
    "pago_por_factura": ("pagos", {"Factura": "F-2305"}, {"factura": "F-2305"}),
    "bitacora_registro": ("bitacora", {"Registro": "P-0054"}, {"registro": "P-0054"}),
}
FILA = re.compile(r'<tr><td>(?:<a href="[^"]*">)?([^<]+)')


def ids_esperados(url: str, query: dict) -> list[str]:
    """Primera columna de cada fila, en todas las páginas, según la propia app."""
    c = TestClient(clinica.app)
    c.post("/__reset", headers=H)
    ids, page = [], 1
    while page < 30:
        t = c.get(url, params={**query, "page": page}).text
        t = t[t.find("<table"):t.find("</table>")]
        nuevos = FILA.findall(t)
        if not nuevos or nuevos == ids[-len(nuevos):]:  # pasada la última página, la app repite la última
            break
        ids += nuevos
        page += 1
    return ids


def id_ocr(v: str) -> str:
    """El OCR confunde O y 0 en los códigos (P-0O27)."""
    return re.sub(r"(?<=-)[\dOo]+", lambda m: m.group().replace("O", "0").replace("o", "0"), v.strip())


async def probar_busqueda(vnc: RFBClient, nombre: str) -> dict:
    pantalla, filtros, query = BUSQUEDAS[nombre]
    ruta, url, boton = PANTALLAS[pantalla]
    esperados = ids_esperados(url, query)
    sess = await abrir(vnc, nombre, op="consultar")
    ok, msg = await sess.navigate(ruta)
    if not ok:
        return {"nombre": nombre, "ok": False, "error": msg}
    for etq, v in filtros.items():
        await sess.execute({"accion": "escribir", "campo": etq, "texto": v})
    envio = await enviar(sess, boton)
    leido = await sess.read_all_pages({})
    vistos = [id_ocr(str(next(iter(r.values()), ""))) for r in leido["muestra"]]
    ok = leido["filas_total"] == len(esperados) and vistos == esperados[:len(vistos)] and (leido["completa"] or not esperados)
    return {"nombre": nombre, "ok": ok, "esperadas": len(esperados), "leidas": leido["filas_total"], "completa": leido["completa"],
            "paginas": leido["paginas"], "ids_leidos": vistos, "ids_esperados": esperados[:12], "envio": envio}


# ---------------------------------------------------------------------------------------------------- flujos
# pasos como los devolvería el modelo; "id_de" se resuelve al id del elemento con ese texto en la pantalla de ese momento
# y "enviar" es el clic en un botón de envío con Enter de respaldo
FLUJOS = {
    "C14": ("editar", [
        {"accion": "navegar", "ruta": ["Pacientes", "Lista de pacientes"]},
        {"accion": "escribir", "campo": "Nombre", "texto": "Yolanda Becerra Cuadros"},
        {"enviar": "Filtrar"},
        {"accion": "clic", "texto": "P-0014"},
        {"accion": "escribir", "campo": "Correo", "texto": "yolanda.becerra@correo.co"},
        {"enviar": "Aplicar"}]),
    "C44": ("editar", [
        {"accion": "navegar", "ruta": ["Pacientes", "Lista de pacientes"]},
        {"accion": "escribir", "campo": "Nombre", "texto": "Laura Gómez Parra"},
        {"enviar": "Filtrar"},
        {"accion": "clic", "texto": "P-0008"},
        {"accion": "escribir", "campo": "Teléfono *", "texto": "3001234567"},
        {"enviar": "Aplicar"}]),
    "C32": ("editar", [
        {"accion": "navegar", "ruta": ["Pacientes", "Lista de pacientes"]},
        {"accion": "escribir", "campo": "Nombre", "texto": "Pedro Nel Cifuentes Ayala"},
        {"enviar": "Filtrar"},
        {"accion": "clic", "texto": "P-0030"},
        {"accion": "escribir", "campo": "Número de documento *", "texto": "19222336"},
        {"enviar": "Aplicar"}]),
    "C15": ("editar", [
        {"accion": "navegar", "ruta": ["Agenda", "Citas"]},
        {"accion": "escribir", "campo": "ID", "texto": "C-1030"},
        {"enviar": "Filtrar"},
        {"accion": "clic", "texto": "C-1030"},
        {"accion": "seleccionar", "id_de": "Canal", "opcion": "Página web"},
        {"enviar": "Aplicar"}]),
    "C20": ("editar", [
        {"accion": "navegar", "ruta": ["Agenda", "Citas"]},
        {"accion": "escribir", "campo": "ID", "texto": "C-1045"},
        {"enviar": "Filtrar"},
        {"accion": "clic", "texto": "C-1045"},
        {"accion": "seleccionar", "id_de": "Motivo de cancelación", "opcion": "Solicitud del paciente"},
        {"accion": "clic", "texto": "Cancelar cita"}]),
    "C13": ("crear", [
        {"accion": "navegar", "ruta": ["Facturación", "Pagos"]},
        {"accion": "clic", "texto": "Crear pago"},
        {"accion": "escribir", "campo": "Factura *", "texto": "F-2316"},
        {"accion": "seleccionar", "id_de": "Medio *", "opcion": "Efectivo"},
        {"accion": "escribir", "campo": "Valor *", "texto": "85.000"},
        {"enviar": "Aplicar"}]),
}


async def probar_flujo(vnc: RFBClient, caso: str) -> dict:
    op, pasos = FLUJOS[caso]
    sess = await abrir(vnc, caso, op=op)
    log = []
    for p in pasos:
        if "enviar" in p:
            res = await enviar(sess, p["enviar"])
        else:
            act = dict(p)
            if "id_de" in act:
                e = sess.state.find(act.pop("id_de"), exact=True) or sess.state.find(p["id_de"])
                act["id"] = e.id if e else None
            if act["accion"] == "navegar":
                res = (await sess.navigate(act["ruta"]))[1]
            else:
                res = await sess.execute(act)
        log.append(f"{p} -> {res.split('. Si querías', 1)[0][:160]}")
        if re.search(r"inexistente|no encontré|NO cambió|no leído", res):  # la pantalla tal cual la vio el OCR (la traza guarda JPEG)
            sess.state.view.save(sess.trace.dir / f"fallo_{len(log)}.png")
    k = json.loads((RAIZ / f"eval/cases/clinica/{caso}.json").read_text(encoding="utf-8"))
    r = (await asyncio.to_thread(httpx.post, f"{DESKTOP}/__check?detalle=1", headers=H, json=k, timeout=30)).json()
    return {"nombre": caso, "ok": r["pass"], "checks": r.get("checks"), "detalle": r.get("detalle"), "pasos": log}


async def main(modo: str, nombres: list[str], salida: str | None) -> None:
    vnc = RFBClient(DESKTOP.replace("http", "ws", 1) + "/websockify", PASSWORD)
    await vnc.connect()
    resultados = []
    try:
        for n in nombres:
            if modo == "escritura":
                r = await probar_escritura(vnc, n)
                malos = [f"{d['etiqueta']}→{d['cayo_en'] or 'perdido'}" for d in r.get("detalle", []) if not d["ok"]]
                print(f"{n:15} {r['bien']:2}/{r['campos']:<2}", r.get("error", ""), ("  mal: " + ", ".join(malos)) if malos else "", flush=True)
            elif modo == "busquedas":
                r = await probar_busqueda(vnc, n)
                print(f"{n:18} {'ok ' if r['ok'] else 'MAL'}", r.get("error") or f"leídas {r['leidas']}/{r['esperadas']} en {r['paginas']} "
                      f"pág. ({'completa' if r['completa'] else 'INCOMPLETA'})", flush=True)
            else:
                r = await probar_flujo(vnc, n)
                print(f"{n:6} {'pass' if r['ok'] else 'FALLA'}", "" if r["ok"] else [c["nombre"] for c in r["checks"] or [] if not c["ok"]], flush=True)
            resultados.append(r)
    finally:
        await vnc.close()
    if modo == "escritura":
        total, bien = sum(r["campos"] for r in resultados), sum(r["bien"] for r in resultados)
        print(f"\nescritura: {bien}/{total} campos en su sitio ({100 * bien / max(1, total):.0f} %)")
    else:
        print(f"\n{modo}: {sum(r['ok'] for r in resultados)}/{len(resultados)}")
    if salida:
        Path(salida).write_text(json.dumps(resultados, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    args = sys.argv[1:]
    salida = None
    if "--json" in args:
        i = args.index("--json")
        salida = args[i + 1]
        del args[i:i + 2]
    modo = args.pop(0) if args and args[0] in ("escritura", "busquedas", "flujos") else "escritura"
    todos = {"escritura": PANTALLAS, "busquedas": BUSQUEDAS, "flujos": FLUJOS}[modo]
    asyncio.run(main(modo, args or list(todos), salida))
