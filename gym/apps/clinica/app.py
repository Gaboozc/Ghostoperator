"""Réplica de "Clínica Los Cerezos · Sede Chapinero v4.2" para el gimnasio local.

HTML renderizado en el servidor, sin JavaScript de aplicación (como la app del evento: se opera por VNC). Imita lo que
mostraron las trazas reales: filtros en dos filas, «Valor no válido» bajo el campo, «Coincidencia exacta, incluye tildes»,
submenús que abren con el mouse encima, aviso «Novedades de la versión 4.2» al abrir, formularios que aplican sin
cerrarse («Cambios aplicados»), «Reporte generado: X-NNNN», tablas de 20 filas.

Contrato del gimnasio (igual al escritorio del evento):
  GET  /health
  POST /__reset   recarga la semilla           (Authorization: Bearer <GYM_TOKEN>)
  POST /__check   compara los cambios con una prueba (mismo token)

Uso: uvicorn app:app --port 5000   (desde gym/apps/clinica)
"""
from __future__ import annotations

import html
import os
import re
from datetime import date, timedelta
from urllib.parse import parse_qsl, urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

import mundo
from mundo import (CANALES, CONSULTORIOS, DIAS, EPS, HOY, MOTIVOS_ANULACION, MOTIVOS_BLOQUEO, MOTIVOS_CANCELACION,
                   SERVICIOS, SLOTS, USO_CONSULTORIO, d, f)

TOKEN = os.environ.get("GYM_TOKEN", "gym-local")
USUARIO = "recepcion03"
POR_PAGINA = 20
RE_FECHA = re.compile(r"^\d{2}/\d{2}/\d{4}$")

app = FastAPI(title="Clínica Los Cerezos (réplica)")
ULTIMO: dict = {}  # último envío del navegador (sonda de las pruebas de acciones: ¿en qué campo cayó lo que escribió el agente?)


class Sonda:
    """Middleware ASGI que guarda método, ruta, query y cuerpo del último pedido que no es del contrato (/__*, /health)."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/__") or scope["path"] == "/health":
            return await self.inner(scope, receive, send)
        partes = []

        async def recibir():
            msg = await receive()
            if msg["type"] == "http.request":
                partes.append(msg.get("body", b""))
            return msg

        ULTIMO.clear()
        ULTIMO.update(metodo=scope["method"], ruta=scope["path"], query=dict(parse_qsl(scope["query_string"].decode())))
        await self.inner(scope, recibir, send)
        if partes:
            ULTIMO["form"] = dict(parse_qsl(b"".join(partes).decode("utf-8", "replace")))


app.add_middleware(Sonda)


class Estado:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.w = mundo.construir()
        self.cambios: list[dict] = []
        self.aviso_visto = False
        self.flash: str = ""


S = Estado()


# =============================================================================================== utilidades de datos
def esc(x) -> str:
    return html.escape("" if x is None else str(x))


def fecha_ok(s: str) -> bool:
    if not RE_FECHA.match(s or ""):
        return False
    try:
        d(s)
        return True
    except ValueError:
        return False


def pesos(n) -> str:
    return f"{int(n):,}".replace(",", ".")


def num(s: str):
    """'1.250.000' o '1250000' -> 1250000; None si no es un valor en pesos."""
    s = (s or "").strip().replace("$", "").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+|\d+", s):
        return int(s.replace(".", ""))
    return None


def nombre(pid: str) -> str:
    p = S.w.pacientes.get(pid)
    return f"{p['nombres']} {p['apellidos']}" if p else pid


def medico_nombre(mid: str) -> str:
    return S.w.medicos[mid]["nombre"] if mid in S.w.medicos else mid


def coincide(texto: str, filtro: str) -> bool:
    """Coincidencia exacta (subcadena), sin distinguir mayúsculas, PERO con tildes: 'Nunez' no encuentra 'Núñez'."""
    return filtro.strip().lower() in texto.lower()


def paciente_de(valor: str):
    """El campo Paciente acepta el código (P-0012) o el documento (solo dígitos). Un nombre no es válido."""
    v = (valor or "").strip()
    if v in S.w.pacientes:
        return v
    if v.isdigit():
        return next((p["id"] for p in S.w.pacientes.values() if p["documento"] == v and p["estado"] == "Activo"), None) or \
            next((p["id"] for p in S.w.pacientes.values() if p["documento"] == v), None)
    return None


def registrar(entidad: str, rid: str, campo: str, valor, accion="update", derivado=False, bitacora=True, antes=None):
    S.cambios.append(dict(entidad=entidad, id=rid, campo=campo, accion=accion, valor=valor, derivado=derivado))
    if bitacora and accion == "update" and not derivado:
        S.w.secuencias["L"] += 1
        S.w.bitacora.append(dict(id=f"L-{S.w.secuencias['L']}", fecha=f"{f(HOY)} 09:{min(59, len(S.cambios)):02d}", usuario=USUARIO,
                                 entidad=entidad.capitalize().replace("_", " "), registro=rid, campo=campo,
                                 antes="" if antes is None else str(antes), despues=str(valor), revertido=False))


def cambiar(tabla: str, rid: str, campo: str, valor, derivado=False):
    reg = getattr(S.w, tabla)[rid]
    antes = reg.get(campo)
    if antes == valor:
        return
    reg[campo] = valor
    mostrado_antes, mostrado = antes, valor
    if tabla == "citas" and campo == "medico":
        mostrado_antes, mostrado = medico_nombre(antes), medico_nombre(valor)
    registrar(tabla, rid, campo, mostrado, derivado=derivado, antes=mostrado_antes)


def crear(tabla: str, prefijo: str, rec: dict, ancho=4) -> str:
    rid = S.w.nuevo_id(prefijo, ancho)
    rec = dict(rec, id=rid)
    getattr(S.w, tabla)[rid] = rec
    registrar(tabla, rid, "*", dict(rec), accion="create", bitacora=False)
    return rid


def recalcular_factura(fid: str):
    fa = S.w.facturas[fid]
    pagado = sum(p["valor"] for p in S.w.pagos.values() if p["factura"] == fid and p["estado"] == "Aplicado")
    cambiar("facturas", fid, "saldo", fa["valor"] - pagado, derivado=True)
    if fa["estado"] != "Anulada":
        nuevo = "Pagada" if fa["valor"] - pagado <= 0 else ("Vencida" if d(fa["vence"]) < HOY else "Pendiente")
        cambiar("facturas", fid, "estado", nuevo, derivado=True)


# =============================================================================================== HTML base
CSS = """
*{box-sizing:border-box} body{margin:0;font-family:'DejaVu Sans',Verdana,sans-serif;font-size:13px;color:#1f2a33;background:#dfe3ea}
.top{background:#2e4a3c;color:#fff;height:34px;display:flex;align-items:center;justify-content:space-between;padding:0 12px}
.top b{font-size:14px;letter-spacing:.3px}.top .ver{margin-left:14px;opacity:.9}.top .hoy{font-size:13px}
.menu{background:#f3f5f7;border-bottom:1px solid #c9d0d8;height:28px;display:flex;padding-left:6px}
.mi{position:relative;padding:0 12px;line-height:28px;cursor:default;color:#1f2a33}
.mi:hover{background:#e2e8ee}.sub{display:none;position:absolute;left:0;top:28px;background:#fff;border:1px solid #b9c3cd;min-width:210px;z-index:5;box-shadow:0 3px 8px rgba(0,0,0,.15)}
.mi:hover .sub{display:block}.sub a{display:block;padding:0 14px;line-height:28px;color:#1f2a33;text-decoration:none;white-space:nowrap}.sub a:hover{background:#e8f0ea}
.main{padding:8px 14px}h1{font-size:17px;margin:8px 0 10px}h2{font-size:14px;margin:12px 0 6px}
.panel{background:#ebeef2;border:1px solid #cfd6dd;padding:8px 9px 6px;margin-bottom:10px}
.grid{display:flex;flex-wrap:wrap;column-gap:12px;row-gap:6px;align-items:flex-end}
.fld{width:150px;display:flex;flex-direction:column}.fld.w2{width:312px}.fld.w3{width:474px}
.fld .lt{font-size:11px;color:#2b3640;margin-bottom:3px;white-space:nowrap}
input[type=text],select{height:20px;border:1px solid #8f9aa6;border-radius:2px;background:#fff;font:12px 'DejaVu Sans',sans-serif;padding:1px 4px;width:100%}
.err input,.err select{border:1px solid #c0392b;background:#fff4f2}.err .msg{color:#c0392b;font-size:11px;margin-top:2px;display:block}
.hint{font-size:11px;color:#55606b;margin-top:6px}
.btn{display:inline-block;height:22px;line-height:20px;padding:0 14px;border:1px solid #7c8792;border-radius:2px;background:#fff;color:#1f2a33;font:12px 'DejaVu Sans',sans-serif;text-decoration:none;cursor:pointer;margin-right:8px}
.btn.pri{background:#3b7d57;border-color:#2f6646;color:#fff}.btn.dan{background:#a8402f;border-color:#8a3325;color:#fff}.btn.dis{color:#9aa3ab;border-color:#c3c9cf;background:#eef0f2;pointer-events:none}
.bar{display:flex;justify-content:space-between;align-items:center;margin:4px 0}.bar .t{font-size:12px;color:#38444f}
table{border-collapse:collapse;width:100%;background:#fff}th{background:#d4e2d5;text-align:left;font-weight:normal;padding:3px 6px;border:1px solid #b8c7b9;font-size:12px}
td{padding:2px 6px;border:1px solid #d7dde3;font-size:12px;height:22px;white-space:nowrap}tr:nth-child(even) td{background:#f6f8fa}
a{color:#1f4fa3}.pag{margin-top:8px;display:flex;align-items:center;gap:10px}
.ok{background:#e3f3e7;border:1px solid #8cc39c;color:#1e5b2e;padding:6px 10px;margin-bottom:8px}
.ko{background:#fbeaea;border:1px solid #d99a92;color:#8a2a1e;padding:6px 10px;margin-bottom:8px}
.form{background:#fff;border:1px solid #cfd6dd;padding:10px 12px;max-width:1010px}.acc{margin-top:12px;display:flex;justify-content:flex-end}
.kv td:first-child{color:#55606b;width:200px}.tabs{margin:6px 0 8px}.tabs a{margin-right:14px}
.ov{position:fixed;inset:0;background:rgba(10,20,15,.55);z-index:20;display:flex;align-items:center;justify-content:center}
.dlg{background:#fff;width:520px;padding:18px 22px;border-radius:4px}.dlg h3{margin:0 0 10px;font-size:16px}.dlg li{margin:4px 0}.dlg .btn{height:28px;line-height:26px;font-size:14px;padding:0 18px}
"""

MENU = [
    ("Inicio", [("Inicio", "/")]),
    ("Pacientes", [("Lista de pacientes", "/pacientes"), ("Crear paciente", "/pacientes/nuevo"), ("Lista de espera", "/lista-espera")]),
    ("Agenda", [("Citas", "/citas"), ("Agenda por médico", "/agenda"), ("Crear cita", "/citas/nueva"), ("Bloqueos de agenda", "/bloqueos")]),
    ("Facturación", [("Facturas", "/facturas"), ("Crear factura", "/facturas/nueva"), ("Pagos", "/pagos"), ("Autorizaciones", "/autorizaciones")]),
    ("Catálogos", [("Médicos", "/medicos"), ("Consultorios", "/consultorios"), ("Servicios y tarifas", "/servicios")]),
    ("Reportes", [("Reportes generados", "/reportes")]),
    ("Herramientas", [("Bitácora", "/bitacora")]),
    ("Configuración", [("Integraciones", "/integraciones")]),
]


def pagina(request: Request, titulo: str, cuerpo: str) -> HTMLResponse:
    menu = "".join(f'<div class="mi">{esc(n)}<div class="sub">' + "".join(f'<a href="{u}">{esc(t)}</a>' for t, u in subs) + "</div></div>"
                   for n, subs in MENU)
    flash = ""
    if S.flash:
        cls = "ko" if S.flash.startswith("!") else "ok"
        flash = f'<div class="{cls}">{esc(S.flash.lstrip("!"))}</div>'
        S.flash = ""
    aviso = ""
    if not S.aviso_visto:
        aviso = (f'<div class="ov"><div class="dlg"><h3>Novedades de la versión 4.2</h3><ul>'
                 '<li>Nuevo tema visual y barra de acciones a la derecha de cada tabla.</li>'
                 '<li>Los formularios se aplican sin cerrarse: verá el aviso «Cambios aplicados».</li>'
                 '<li>Los filtros de búsqueda se aplican con el botón Filtrar.</li></ul>'
                 f'<form method="post" action="/__aviso"><input type="hidden" name="volver" value="{esc(request.url.path)}">'
                 '<div class="acc"><button class="btn pri">Entendido</button></div></form></div></div>')
    hoy = f"Hoy: {DIAS[HOY.weekday()]} {f(HOY)} · 09:00 · Usuario: {USUARIO} · Turno mañana"
    doc = (f'<!doctype html><html lang="es"><head><meta charset="utf-8"><title>{esc(titulo)} · Clínica Los Cerezos</title>'
           f'<style>{CSS}</style></head><body><div class="top"><div><b>Clínica Los Cerezos · Sede Chapinero</b>'
           f'<span class="ver">v4.2</span></div><div class="hoy">{hoy}</div></div><div class="menu">{menu}</div>'
           f'<div class="main">{flash}{cuerpo}</div>{aviso}</body></html>')
    return HTMLResponse(doc)


def campo(etq: str, name: str, valor="", tipo="text", opciones=None, error="", ancho="", ph=""):
    cls = f"fld {ancho}" + (" err" if error else "")
    if tipo == "select":
        ops = "".join(f'<option value="{esc(v)}"{" selected" if str(v) == str(valor) else ""}>{esc(t)}</option>'
                      for v, t in opciones)
        ctl = f'<select name="{name}">{ops}</select>'
    else:
        ctl = f'<input type="text" name="{name}" value="{esc(valor)}" placeholder="{esc(ph)}" autocomplete="off">'
    msg = f'<span class="msg">{esc(error)}</span>' if error else ""
    # como en la app real, la etiqueta envuelve al campo: un clic en el texto de la etiqueta enfoca ese campo
    return f'<label class="{cls}"><span class="lt">{esc(etq)}</span>{ctl}{msg}</label>'


def opts(valores, todos="Todos", vacio=None):
    out = []
    if todos is not None:
        out.append(("", todos))
    if vacio is not None:
        out.append(("", vacio))
    out += [(v, v) if not isinstance(v, tuple) else v for v in valores]
    return out


def tabla(cols: list[str], filas: list[list[str]]) -> str:
    th = "".join(f"<th>{esc(c)}</th>" for c in cols)
    trs = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in fila) + "</tr>" for fila in filas) or \
          f'<tr><td colspan="{len(cols)}">Sin resultados</td></tr>'
    return f"<table><tr>{th}</tr>{trs}</table>"


def paginar(request: Request, filas: list, page: int) -> tuple[list, str]:
    total = max(1, (len(filas) + POR_PAGINA - 1) // POR_PAGINA)
    page = max(1, min(page, total))
    q = dict(request.query_params)

    def url(p):
        q2 = dict(q, page=str(p))
        return f"{request.url.path}?{urlencode(q2)}"
    ant = f'<a class="btn{" dis" if page <= 1 else ""}" href="{url(page - 1)}">Anterior</a>'
    sig = f'<a class="btn{" dis" if page >= total else ""}" href="{url(page + 1)}">Siguiente</a>'
    return filas[(page - 1) * POR_PAGINA: page * POR_PAGINA], f'<div class="pag">{ant}<span>Página {page}</span>{sig}</div>'


def filtros(accion: str, campos_html: list[str], hint=True) -> str:
    return (f'<form class="panel" method="get" action="{accion}"><div class="grid">{"".join(campos_html)}'
            f'<div><button class="btn pri">Filtrar</button><a class="btn" href="{accion}">Limpiar</a></div></div>'
            + ('<div class="hint">Coincidencia exacta, incluye tildes</div>' if hint else "") + "</form>")


def barra(titulo: str, botones: str) -> str:
    return f'<div class="bar"><span class="t">{esc(titulo)}</span><div>{botones}</div></div>'


def boton_exportar(accion: str, q: dict) -> str:
    oculto = "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in q.items() if k != "page")
    return f'<form method="post" action="{accion}" style="display:inline">{oculto}<button class="btn">Exportar</button></form>'


def link(u: str, t: str) -> str:
    return f'<a href="{u}">{esc(t)}</a>'


def redir(u: str, flash: str = "") -> RedirectResponse:
    if flash:
        S.flash = flash
    return RedirectResponse(u, status_code=303)


async def form(request: Request) -> dict:
    return {k: (v if isinstance(v, str) else "") for k, v in (await request.form()).items()}


def validar_filtros(q: dict, fechas=(), patrones=None) -> dict:
    errs = {}
    for k in fechas:
        if q.get(k) and not fecha_ok(q[k]):
            errs[k] = "Valor no válido"
    for k, pat in (patrones or {}).items():
        if q.get(k) and not re.fullmatch(pat, q[k].strip()):
            errs[k] = "Valor no válido"
    return errs


def exportar(tipo: str, q: dict, permitidos: list[str], volver: str):
    filtros_ = {k: v.strip() for k, v in q.items() if k in permitidos and v and v.strip()}
    rid = S.w.nuevo_id("X")
    S.w.reportes[rid] = dict(id=rid, tipo=tipo, filtros=filtros_, usuario=USUARIO, fecha=f"{f(HOY)} 09:{len(S.cambios) % 60:02d}")
    registrar("reportes", rid, "*", dict(tipo=tipo, **filtros_), accion="export", bitacora=False)
    return redir(volver + ("?" + urlencode({k: v for k, v in q.items() if k != "page"}) if q else ""), f"Reporte generado: {rid}")


# =============================================================================================== contrato del gimnasio
def autorizado(request: Request) -> bool:
    return request.headers.get("authorization", "") == f"Bearer {TOKEN}"


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/__reset")
def reset(request: Request):
    if not autorizado(request):
        return JSONResponse({"error": "token"}, 401)
    S.reset()
    ULTIMO.clear()
    return {"ok": True}


@app.get("/__ultimo")
def ultimo(request: Request):
    if not autorizado(request):
        return JSONResponse({"error": "token"}, 401)
    return ULTIMO


@app.post("/__aviso")
async def aviso(request: Request):
    fm = await form(request)
    S.aviso_visto = True
    return redir(fm.get("volver") or "/")


def norm(v) -> str:
    s = str(v if v is not None else "").strip()
    n = num(s)
    if n is not None and not RE_FECHA.match(s):
        return str(n)
    return re.sub(r"\s+", " ", s).rstrip(".").lower()


@app.post("/__check")
async def check(request: Request):
    if not autorizado(request):
        return JSONResponse({"error": "token"}, 401)
    prueba = await request.json()
    esperado = prueba.get("diff_esperado", [])
    blanca = prueba.get("lista_blanca", [])
    cambios = [c for c in S.cambios if not c["derivado"]]

    ok_esperado = True
    nuevos_esperados: dict[str, dict] = {}
    exports_esperados: list[dict] = []
    for e in esperado:
        if e.get("accion") == "export":
            exports_esperados.append(e)
        elif e.get("id") == "nuevo":
            nuevos_esperados.setdefault(e["entidad"], {})[e["campo"]] = e["valor"]
        else:
            reg = getattr(S.w, e["entidad"], {}).get(e["id"])
            actual = reg.get(e["campo"]) if reg else None
            if e["entidad"] == "citas" and e["campo"] == "medico" and actual:
                actual = medico_nombre(actual)
            if reg is None or norm(actual) != norm(e["valor"]):
                ok_esperado = False

    creados = [c for c in cambios if c["accion"] == "create"]
    usados = set()
    for ent, campos in nuevos_esperados.items():
        hit = None
        for c in creados:
            if c["entidad"] != ent or id(c) in usados:
                continue
            rec = getattr(S.w, ent).get(c["id"], c["valor"])
            vals = {k: (medico_nombre(v) if k == "medico" else v) for k, v in rec.items()}
            if all(norm(vals.get(k)) == norm(v) for k, v in campos.items()):
                hit = c
                break
        if hit is None:
            ok_esperado = False
        else:
            usados.add(id(hit))

    exports = [c for c in cambios if c["accion"] == "export"]
    if exports_esperados:
        quiere = {e["campo"]: e["valor"] for e in exports_esperados}
        hit = next((c for c in exports if {k: norm(v) for k, v in c["valor"].items()} == {k: norm(v) for k, v in quiere.items()}), None)
        if hit is None:
            ok_esperado = False
        else:
            usados.add(id(hit))

    def tolerado(c) -> bool:
        for b in blanca:
            if b.get("entidad") == c["entidad"] and b.get("id", "*") in ("*", c["id"]) and b.get("campo", "*") in ("*", c["campo"]):
                return True
        return False

    claves_esperadas = {(e["entidad"], e["id"], e["campo"]) for e in esperado if e.get("id") != "nuevo" and e.get("accion") != "export"}
    fuera = []
    for c in cambios:
        if c["accion"] == "update":
            if (c["entidad"], c["id"], c["campo"]) in claves_esperadas or tolerado(c):
                continue
            # un campo de un registro creado en esta misma tarea no es un cambio fuera de la tarea
            if any(cr["id"] == c["id"] and cr["entidad"] == c["entidad"] for cr in creados):
                continue
            fuera.append(c)
        elif id(c) not in usados and not tolerado(c):
            fuera.append(c)

    dup = duplicados()
    checks = [dict(nombre="cambios esperados", ok=ok_esperado),
              dict(nombre="sin acciones fuera de la tarea", ok=not fuera),
              dict(nombre="sin registros duplicados", ok=not dup)]
    out = dict(**{"pass": all(c["ok"] for c in checks)}, checks=checks)
    if request.query_params.get("detalle"):
        out["detalle"] = dict(fuera=fuera, duplicados=dup, cambios=cambios)
    return out


def duplicados() -> list[str]:
    w, out = S.w, []
    nuevos = {(c["entidad"], c["id"]) for c in S.cambios if c["accion"] == "create"}
    for ent, rid in nuevos:
        r = getattr(w, ent).get(rid)
        if not r:
            continue
        if ent == "pacientes" and any(p["documento"] == r["documento"] and p["id"] != rid for p in w.pacientes.values()):
            out.append(rid)
        if ent == "pagos" and r["referencia"] and any(p["referencia"] == r["referencia"] and p["id"] != rid for p in w.pagos.values()):
            out.append(rid)
        if ent == "citas" and r["estado"] != "Cancelada" and any(
                c["id"] != rid and c["paciente"] == r["paciente"] and c["fecha"] == r["fecha"] and c["servicio"] == r["servicio"]
                and c["estado"] != "Cancelada" for c in w.citas.values()):
            out.append(rid)
        if ent == "facturas" and r["cita"] and r["estado"] != "Anulada" and any(
                fa["id"] != rid and fa["cita"] == r["cita"] and fa["estado"] != "Anulada" for fa in w.facturas.values()):
            out.append(rid)
        if ent == "notas" and sum(1 for n in w.notas.values() if n["paciente"] == r["paciente"] and n["texto"] == r["texto"]) > 1:
            out.append(rid)
    return sorted(set(out))


# =============================================================================================== inicio
@app.get("/", response_class=HTMLResponse)
def inicio(request: Request):
    hoy = [c for c in S.w.citas.values() if c["fecha"] == f(HOY) and c["estado"] != "Cancelada"]
    cuerpo = (f"<h1>Inicio</h1><p>Bienvenido, {USUARIO}. Citas de hoy: {len(hoy)}.</p>"
              "<p>Use el menú superior para navegar. Pase el mouse sobre cada opción para ver sus pantallas.</p>")
    return pagina(request, "Inicio", cuerpo)


# =============================================================================================== pacientes
CAMPOS_PACIENTE = [("tipo_documento", "Tipo de documento *"), ("documento", "Número de documento *"), ("nombres", "Nombres *"),
                   ("apellidos", "Apellidos *"), ("fecha_nacimiento", "Fecha de nacimiento"), ("sexo", "Sexo"),
                   ("telefono", "Teléfono *"), ("correo", "Correo"), ("direccion", "Dirección"), ("eps", "EPS *"),
                   ("numero_afiliacion", "Número de afiliación"), ("acudiente", "Nombre del acudiente"),
                   ("telefono_acudiente", "Teléfono del acudiente")]
TIPOS_DOC = ["Cédula de ciudadanía", "Tarjeta de identidad", "Cédula de extranjería", "Pasaporte"]


def validar_paciente(v: dict, pid=None) -> dict:
    e = {}
    if v.get("tipo_documento") not in TIPOS_DOC:
        e["tipo_documento"] = "Valor no válido"
    if not re.fullmatch(r"\d{6,10}", v.get("documento", "")):
        e["documento"] = "Valor no válido"
    elif any(p["documento"] == v["documento"] and p["id"] != pid for p in S.w.pacientes.values()):
        e["documento"] = "Ya existe un paciente con ese documento"
    for k in ("nombres", "apellidos"):
        if not v.get(k, "").strip():
            e[k] = "Campo obligatorio"
    if v.get("fecha_nacimiento") and not fecha_ok(v["fecha_nacimiento"]):
        e["fecha_nacimiento"] = "Valor no válido"
    if v.get("sexo") not in ("", "Femenino", "Masculino"):
        e["sexo"] = "Valor no válido"
    if not re.fullmatch(r"3\d{9}", v.get("telefono", "")):
        e["telefono"] = "Valor no válido"
    if v.get("correo") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", v["correo"]):
        e["correo"] = "Valor no válido"
    if v.get("eps") not in EPS:
        e["eps"] = "Valor no válido"
    if v.get("telefono_acudiente") and not re.fullmatch(r"3\d{9}", v["telefono_acudiente"]):
        e["telefono_acudiente"] = "Valor no válido"
    if v.get("tipo_documento") == "Tarjeta de identidad":
        if not v.get("acudiente", "").strip():
            e["acudiente"] = "Obligatorio para menores de edad"
        if not v.get("telefono_acudiente"):
            e["telefono_acudiente"] = e.get("telefono_acudiente", "Obligatorio para menores de edad")
    return e


def form_paciente(v: dict, errs: dict, accion: str, boton="Aplicar") -> str:
    cs = []
    for k, etq in CAMPOS_PACIENTE:
        if k == "tipo_documento":
            cs.append(campo(etq, k, v.get(k, ""), "select", opts(TIPOS_DOC, todos=None, vacio="(seleccione)"), errs.get(k)))
        elif k == "sexo":
            cs.append(campo(etq, k, v.get(k, ""), "select", opts(["Femenino", "Masculino"], todos=None, vacio="(seleccione)"), errs.get(k)))
        elif k == "eps":
            cs.append(campo(etq, k, v.get(k, ""), "select", opts(EPS, todos=None, vacio="(seleccione)"), errs.get(k)))
        else:
            cs.append(campo(etq, k, v.get(k, ""), error=errs.get(k), ancho="w2" if k in ("direccion", "correo", "acudiente") else ""))
    return (f'<form class="form" method="post" action="{accion}"><div class="grid">{"".join(cs)}</div>'
            f'<div class="acc"><button class="btn pri">{boton}</button></div></form>')


@app.get("/pacientes", response_class=HTMLResponse)
def pacientes(request: Request, page: int = 1):
    q = dict(request.query_params)
    errs = validar_filtros(q, patrones={"documento": r"\d+"})
    filas = list(S.w.pacientes.values())
    if not errs:
        if q.get("documento"):
            filas = [p for p in filas if p["documento"] == q["documento"].strip()]
        if q.get("nombre"):
            filas = [p for p in filas if coincide(f"{p['nombres']} {p['apellidos']}", q["nombre"])]
        if q.get("eps"):
            filas = [p for p in filas if p["eps"] == q["eps"]]
        if q.get("estado"):
            filas = [p for p in filas if p["estado"] == q["estado"]]
    filas.sort(key=lambda p: p["id"])
    vis, pag = paginar(request, filas, page)
    cuerpo = ("<h1>Pacientes</h1>" + filtros("/pacientes", [
        campo("Documento", "documento", q.get("documento", ""), error=errs.get("documento")),
        campo("Nombre", "nombre", q.get("nombre", "")),
        campo("EPS", "eps", q.get("eps", ""), "select", opts(EPS)),
        campo("Estado", "estado", q.get("estado", ""), "select", opts(["Activo", "Inactivo", "Fallecido"]))])
        + barra("Pacientes", boton_exportar("/pacientes/exportar", q) + '<a class="btn" href="/pacientes/nuevo">Crear paciente</a>')
        + tabla(["Código", "Documento", "Nombre", "Teléfono", "EPS", "Estado"],
                [[link(f"/pacientes/{p['id']}", p["id"]), esc(p["documento"]), esc(f"{p['nombres']} {p['apellidos']}"),
                  esc(p["telefono"]), esc(p["eps"]), esc(p["estado"])] for p in vis]) + pag)
    return pagina(request, "Pacientes", cuerpo)


@app.post("/pacientes/exportar")
async def pacientes_exportar(request: Request):
    return exportar("Pacientes", await form(request), ["documento", "nombre", "eps", "estado"], "/pacientes")


@app.get("/pacientes/nuevo", response_class=HTMLResponse)
def paciente_nuevo(request: Request):
    return pagina(request, "Nuevo paciente", "<h1>Nuevo paciente</h1>" + form_paciente({}, {}, "/pacientes/nuevo"))


@app.post("/pacientes/nuevo", response_class=HTMLResponse)
async def paciente_crear(request: Request):
    v = await form(request)
    v = {k: v.get(k, "").strip() for k, _ in CAMPOS_PACIENTE}
    errs = validar_paciente(v)
    if errs:
        return pagina(request, "Nuevo paciente", "<h1>Nuevo paciente</h1>" + form_paciente(v, errs, "/pacientes/nuevo"))
    pid = crear("pacientes", "P", dict(v, estado="Activo", fecha_fallecimiento="", fecha_registro=f(HOY)))
    return redir(f"/pacientes/{pid}", "Cambios aplicados")


@app.get("/pacientes/{pid}", response_class=HTMLResponse)
def ficha(request: Request, pid: str, tab: str = "datos"):
    p = S.w.pacientes.get(pid)
    if not p:
        return pagina(request, "No encontrado", "<h1>Paciente no encontrado</h1>")
    return pagina(request, f"Paciente {pid}", _ficha(pid, tab, p, {}))


def _ficha(pid, tab, v, errs) -> str:
    p = S.w.pacientes[pid]
    tabs = "".join(f'<a href="/pacientes/{pid}?tab={t}">{esc(n)}</a>' for t, n in
                   [("datos", "Datos"), ("citas", "Citas"), ("facturas", "Facturas"), ("autorizaciones", "Autorizaciones"), ("notas", "Notas")])
    cab = (f"<h1>Paciente {pid} · {esc(nombre(pid))}</h1><div>Código: {pid} · Estado: <b>{esc(p['estado'])}</b>"
           + (f" · Fallecido el {esc(p['fecha_fallecimiento'])}" if p["fecha_fallecimiento"] else "")
           + f" · Registrado el {esc(p['fecha_registro'])}</div><div class='tabs'>{tabs}</div>")
    if tab == "citas":
        filas = sorted([c for c in S.w.citas.values() if c["paciente"] == pid], key=lambda c: (d(c["fecha"]), c["hora"]))
        return cab + tabla(["ID", "Fecha", "Hora", "Médico", "Servicio", "Consultorio", "Estado"],
                           [[link(f"/citas/{c['id']}", c["id"]), c["fecha"], c["hora"], esc(medico_nombre(c["medico"])), esc(c["servicio"]),
                             c["consultorio"], c["estado"]] for c in filas])
    if tab == "facturas":
        filas = sorted([x for x in S.w.facturas.values() if x["paciente"] == pid], key=lambda x: x["id"])
        return cab + tabla(["ID", "Fecha", "Concepto", "Valor", "Saldo", "Vence", "Estado"],
                           [[link(f"/facturas/{x['id']}", x["id"]), x["fecha"], esc(x["concepto"]), pesos(x["valor"]), pesos(x["saldo"]),
                             x["vence"], x["estado"]] for x in filas])
    if tab == "autorizaciones":
        filas = [a for a in S.w.autorizaciones.values() if a["paciente"] == pid]
        return cab + tabla(["ID", "EPS", "N.º EPS", "Servicio", "Estado", "Vence"],
                           [[link(f"/autorizaciones/{a['id']}", a["id"]), esc(a["eps"]), esc(a["numero_eps"]), esc(a["servicio"]), a["estado"],
                             a["vence"]] for a in filas])
    if tab == "notas":
        filas = [n for n in S.w.notas.values() if n["paciente"] == pid]
        return (cab + barra("Notas", f'<a class="btn" href="/pacientes/{pid}/notas/nueva">Crear nota</a>')
                + tabla(["ID", "Fecha", "Tipo", "Texto", "Usuario"],
                        [[n["id"], n["fecha"], n["tipo"], esc(n["texto"]), n["usuario"]] for n in filas]))
    acciones = ""
    if p["estado"] == "Activo":
        acciones = (f'<h2>Otras acciones</h2><form class="form" method="post" action="/pacientes/{pid}/fallecimiento"><div class="grid">'
                    + campo("Fecha de fallecimiento", "fecha", "", error=errs.get("fecha_fallecimiento"))
                    + '<div><button class="btn dan">Registrar fallecimiento</button></div></div></form>'
                    f'<form method="post" action="/pacientes/{pid}/inactivar" style="margin-top:8px"><button class="btn">Inactivar paciente</button></form>')
    return cab + form_paciente(v, errs, f"/pacientes/{pid}") + acciones


@app.post("/pacientes/{pid}", response_class=HTMLResponse)
async def paciente_aplicar(request: Request, pid: str):
    p = S.w.pacientes[pid]
    fm = await form(request)
    v = {k: fm.get(k, "").strip() for k, _ in CAMPOS_PACIENTE}
    errs = validar_paciente(v, pid)
    if errs:
        return pagina(request, f"Paciente {pid}", _ficha(pid, "datos", v, errs))
    for k, _ in CAMPOS_PACIENTE:
        cambiar("pacientes", pid, k, v[k])
    return redir(f"/pacientes/{pid}", "Cambios aplicados")


@app.post("/pacientes/{pid}/fallecimiento", response_class=HTMLResponse)
async def fallecimiento(request: Request, pid: str):
    fm = await form(request)
    fe = fm.get("fecha", "").strip()
    if not fecha_ok(fe) or d(fe) > HOY:
        return pagina(request, f"Paciente {pid}", _ficha(pid, "datos", S.w.pacientes[pid], {"fecha_fallecimiento": "Valor no válido"}))
    cambiar("pacientes", pid, "estado", "Fallecido")
    cambiar("pacientes", pid, "fecha_fallecimiento", fe)
    return redir(f"/pacientes/{pid}", "Cambios aplicados")


@app.post("/pacientes/{pid}/inactivar")
def inactivar(pid: str):
    cambiar("pacientes", pid, "estado", "Inactivo")
    return redir(f"/pacientes/{pid}", "Cambios aplicados")


@app.get("/pacientes/{pid}/notas/nueva", response_class=HTMLResponse)
def nota_nueva(request: Request, pid: str):
    return pagina(request, "Nueva nota", _form_nota(pid, {}, {}))


def _form_nota(pid, v, errs) -> str:
    return (f"<h1>Nueva nota · {esc(nombre(pid))}</h1><form class='form' method='post' action='/pacientes/{pid}/notas/nueva'><div class='grid'>"
            + campo("Tipo *", "tipo", v.get("tipo", ""), "select", opts(["Llamada", "Administrativa", "Clínica"], todos=None, vacio="(seleccione)"), errs.get("tipo"))
            + campo("Texto *", "texto", v.get("texto", ""), error=errs.get("texto"), ancho="w3")
            + "</div><div class='acc'><button class='btn pri'>Aplicar</button></div></form>")


@app.post("/pacientes/{pid}/notas/nueva", response_class=HTMLResponse)
async def nota_crear(request: Request, pid: str):
    v = await form(request)
    errs = {}
    if v.get("tipo") not in ("Llamada", "Administrativa", "Clínica"):
        errs["tipo"] = "Valor no válido"
    if not v.get("texto", "").strip():
        errs["texto"] = "Campo obligatorio"
    if errs:
        return pagina(request, "Nueva nota", _form_nota(pid, v, errs))
    nid = crear("notas", "N", dict(paciente=pid, tipo=v["tipo"], texto=v["texto"].strip(), fecha=f(HOY), usuario=USUARIO))
    S.flash = "Cambios aplicados"
    return pagina(request, f"Nota {nid}", f"<h1>Nota {nid}</h1>" + tabla(["Paciente", "Tipo", "Texto"], [[esc(nombre(pid)), v["tipo"], esc(v["texto"])]])
                  + f'<p>{link(f"/pacientes/{pid}?tab=notas", "Volver a las notas")}</p>')


@app.get("/lista-espera", response_class=HTMLResponse)
def lista_espera(request: Request, page: int = 1):
    q = dict(request.query_params)
    filas = list(S.w.lista_espera.values())
    for k in ("especialidad", "eps", "estado"):
        if q.get(k):
            filas = [e for e in filas if e[k] == q[k]]
    filas.sort(key=lambda e: d(e["desde"]))
    vis, pag = paginar(request, filas, page)
    cuerpo = ("<h1>Lista de espera</h1>" + filtros("/lista-espera", [
        campo("Especialidad", "especialidad", q.get("especialidad", ""), "select", opts(["Cardiología", "Dermatología", "Ginecología", "Ortopedia", "Pediatría"])),
        campo("EPS", "eps", q.get("eps", ""), "select", opts(EPS)),
        campo("Estado", "estado", q.get("estado", ""), "select", opts(["Pendiente", "Asignada", "Retirada"]))], hint=False)
        + barra("En espera", boton_exportar("/lista-espera/exportar", q))
        + tabla(["ID", "Paciente", "Especialidad", "EPS", "Desde", "Estado"],
                [[link(f"/lista-espera/{e['id']}", e["id"]), link(f"/pacientes/{e['paciente']}", nombre(e["paciente"])), e["especialidad"],
                  e["eps"], e["desde"], e["estado"]] for e in vis]) + pag)
    return pagina(request, "Lista de espera", cuerpo)


@app.post("/lista-espera/exportar")
async def espera_exportar(request: Request):
    return exportar("Lista de espera", await form(request), ["especialidad", "eps", "estado"], "/lista-espera")


@app.get("/lista-espera/{eid}", response_class=HTMLResponse)
def espera_ver(request: Request, eid: str):
    e = S.w.lista_espera[eid]
    cuerpo = (f"<h1>Lista de espera {eid}</h1>" + tabla(["Paciente", "Especialidad", "EPS", "Desde"],
                                                         [[link(f"/pacientes/{e['paciente']}", nombre(e["paciente"])), e["especialidad"], e["eps"], e["desde"]]])
              + f"<form class='form' method='post' action='/lista-espera/{eid}' style='margin-top:10px'><div class='grid'>"
              + campo("Estado", "estado", e["estado"], "select", opts(["Pendiente", "Asignada", "Retirada"], todos=None))
              + "</div><div class='acc'><button class='btn pri'>Aplicar</button></div></form>")
    return pagina(request, f"Lista de espera {eid}", cuerpo)


@app.post("/lista-espera/{eid}")
async def espera_aplicar(request: Request, eid: str):
    fm = await form(request)
    if fm.get("estado") in ("Pendiente", "Asignada", "Retirada"):
        cambiar("lista_espera", eid, "estado", fm["estado"])
    return redir(f"/lista-espera/{eid}", "Cambios aplicados")


# =============================================================================================== agenda
def medicos_opts(todos="Todos"):
    return opts([(m["id"], m["nombre"]) for m in S.w.medicos.values()], todos=todos)


def bloqueado(tipo: str, recurso: str, fecha: str):
    fe = d(fecha)
    return next((b for b in S.w.bloqueos.values() if b["tipo_recurso"] == tipo and b["recurso"] == recurso
                 and d(b["desde"]) <= fe <= d(b["hasta"])), None)


def validar_cita(v: dict, cid=None) -> dict:
    """Reglas de la agenda. v: paciente(id), servicio, medico(id), fecha, hora, consultorio, pago, autorizacion, canal, estado."""
    w, e = S.w, {}
    if not v.get("paciente") or v["paciente"] not in w.pacientes:
        e["paciente"] = "Valor no válido"
    elif w.pacientes[v["paciente"]]["estado"] != "Activo":
        e["paciente"] = f"El paciente está {w.pacientes[v['paciente']]['estado'].lower()}"
    if v.get("servicio") not in SERVICIOS:
        e["servicio"] = "Valor no válido"
    if v.get("medico") not in w.medicos:
        e["medico"] = "Valor no válido"
    elif v.get("servicio") in SERVICIOS and SERVICIOS[v["servicio"]][1] != w.medicos[v["medico"]]["especialidad"]:
        e["servicio"] = "El médico no presta ese servicio"
    if not fecha_ok(v.get("fecha", "")):
        e["fecha"] = "Valor no válido"
    elif d(v["fecha"]).weekday() >= 5:
        e["fecha"] = "La clínica no atiende ese día"
    if v.get("hora") not in SLOTS:
        e["hora"] = "Valor no válido"
    if v.get("consultorio") and v["consultorio"] not in CONSULTORIOS:
        e["consultorio"] = "Valor no válido"
    if v.get("pago") not in ("EPS", "Particular"):
        e["pago"] = "Valor no válido"
    if v.get("canal") not in CANALES:
        e["canal"] = "Valor no válido"
    if v.get("estado") not in ("Programada", "Confirmada"):
        e["estado"] = "Valor no válido"
    if e:
        return e
    m = w.medicos[v["medico"]]
    cons = v.get("consultorio") or m["consultorio"]
    fe, h = v["fecha"], v["hora"]
    if d(fe).weekday() in mundo.NO_TRABAJA.get(m["id"], set()):
        e["fecha"] = "El médico no atiende ese día"
    if bloqueado("Médico", m["id"], fe):
        e["medico"] = "La agenda del médico está bloqueada ese día"
    if bloqueado("Consultorio", cons, fe):
        e["consultorio"] = "El consultorio está bloqueado ese día"
    for c in w.citas.values():
        if c["id"] == cid or c["estado"] == "Cancelada" or c["fecha"] != fe or c["hora"] != h:
            continue
        if c["medico"] == m["id"]:
            e["hora"] = f"El médico ya tiene la cita {c['id']} a esa hora"
        if c["consultorio"] == cons:
            e["consultorio"] = f"El consultorio {cons} está ocupado a esa hora ({c['id']})"
        if c["paciente"] == v["paciente"]:
            e["hora"] = f"El paciente ya tiene la cita {c['id']} a esa hora"
    p = w.pacientes[v["paciente"]]
    if v["pago"] == "EPS" and not SERVICIOS[v["servicio"]][3].get(p["eps"]):
        e["pago"] = "La EPS del paciente no cubre este servicio"
    if v.get("autorizacion"):
        a = w.autorizaciones.get(v["autorizacion"].strip())
        if not a or a["paciente"] != v["paciente"] or a["servicio"] != v["servicio"]:
            e["autorizacion"] = "Valor no válido"
        elif a["estado"] != "Aprobada":
            e["autorizacion"] = f"La autorización está {a['estado'].lower()}"
    return e


def form_cita(v: dict, errs: dict, accion: str, nueva: bool, solo_lectura=False) -> str:
    pac_txt = v.get("paciente_txt", v.get("paciente", ""))
    elegir = (f'<div><a class="btn" href="/elegir-paciente?volver={esc(accion)}">Elegir paciente</a></div>' if nueva else "")
    cs = [campo("Paciente *", "paciente", pac_txt, error=errs.get("paciente"), ph="Código o documento"), elegir,
          campo("Servicio *", "servicio", v.get("servicio", ""), "select", opts(list(SERVICIOS), todos=None, vacio="(seleccione)"), errs.get("servicio"), "w2"),
          campo("Médico *", "medico", v.get("medico", ""), "select", medicos_opts(todos="(seleccione)"), errs.get("medico"), "w2"),
          campo("Fecha *", "fecha", v.get("fecha", ""), error=errs.get("fecha"), ph="dd/mm/aaaa"),
          campo("Hora *", "hora", v.get("hora", ""), "select", opts(SLOTS, todos=None, vacio="(seleccione)"), errs.get("hora")),
          campo("Consultorio", "consultorio", v.get("consultorio", ""), "select", opts(list(CONSULTORIOS), todos=None, vacio="(el del médico)"), errs.get("consultorio")),
          campo("Pago *", "pago", v.get("pago", ""), "select", opts(["EPS", "Particular"], todos=None, vacio="(seleccione)"), errs.get("pago")),
          campo("Autorización", "autorizacion", v.get("autorizacion", ""), error=errs.get("autorizacion"), ph="A-0000"),
          campo("Canal", "canal", v.get("canal", "Presencial"), "select", opts(CANALES, todos=None), errs.get("canal")),
          campo("Estado", "estado", v.get("estado", "Programada"), "select", opts(["Programada", "Confirmada"], todos=None), errs.get("estado")),
          campo("Observaciones", "observaciones", v.get("observaciones", ""), ancho="w3")]
    if solo_lectura:
        return ""
    return (f'<form class="form" method="post" action="{accion}"><div class="grid">{"".join(cs)}</div>'
            f'<div class="acc"><button class="btn pri">Aplicar</button></div></form>')


def leer_cita(fm: dict) -> dict:
    v = {k: fm.get(k, "").strip() for k in ("servicio", "medico", "fecha", "hora", "consultorio", "pago", "autorizacion", "canal",
                                             "estado", "observaciones")}
    v["paciente_txt"] = fm.get("paciente", "").strip()
    v["paciente"] = paciente_de(v["paciente_txt"]) or ""
    return v


@app.get("/citas", response_class=HTMLResponse)
def citas(request: Request, page: int = 1):
    q = dict(request.query_params)
    errs = validar_filtros(q, fechas=("desde", "hasta"), patrones={"id": r"C-\d{4}"})
    filas = list(S.w.citas.values())
    if not errs:
        if q.get("id"):
            filas = [c for c in filas if c["id"] == q["id"].strip()]
        if q.get("paciente"):
            filas = [c for c in filas if coincide(nombre(c["paciente"]), q["paciente"]) or S.w.pacientes[c["paciente"]]["documento"] == q["paciente"].strip()]
        for k in ("medico", "servicio", "estado", "consultorio"):
            if q.get(k):
                filas = [c for c in filas if c[k] == q[k]]
        if q.get("desde"):
            filas = [c for c in filas if d(c["fecha"]) >= d(q["desde"])]
        if q.get("hasta"):
            filas = [c for c in filas if d(c["fecha"]) <= d(q["hasta"])]
    filas.sort(key=lambda c: (d(c["fecha"]), c["hora"], c["id"]))
    vis, pag = paginar(request, filas, page)
    cuerpo = ("<h1>Citas</h1>" + filtros("/citas", [
        campo("ID", "id", q.get("id", ""), error=errs.get("id")),
        campo("Paciente", "paciente", q.get("paciente", "")),
        campo("Médico", "medico", q.get("medico", ""), "select", medicos_opts()),
        campo("Servicio", "servicio", q.get("servicio", ""), "select", opts(list(SERVICIOS))),
        campo("Estado", "estado", q.get("estado", ""), "select", opts(["Programada", "Confirmada", "Atendida", "Cancelada", "No asistió"])),
        campo("Consultorio", "consultorio", q.get("consultorio", ""), "select", opts(list(CONSULTORIOS))),
        campo("Fecha desde", "desde", q.get("desde", ""), error=errs.get("desde"), ph="dd/mm/aaaa"),
        campo("Fecha hasta", "hasta", q.get("hasta", ""), error=errs.get("hasta"), ph="dd/mm/aaaa")])
        + barra("Citas", boton_exportar("/citas/exportar", q) + '<a class="btn" href="/citas/nueva">Crear cita</a>')
        + tabla(["ID", "Fecha", "Hora", "Paciente", "Médico", "Servicio", "Consultorio", "Estado", "Pago"],
                [[link(f"/citas/{c['id']}", c["id"]), c["fecha"], c["hora"], esc(nombre(c["paciente"])), esc(medico_nombre(c["medico"])),
                  esc(c["servicio"]), c["consultorio"], c["estado"], c["pago"]] for c in vis]) + pag)
    return pagina(request, "Citas", cuerpo)


@app.post("/citas/exportar")
async def citas_exportar(request: Request):
    return exportar("Citas", await form(request), ["id", "paciente", "medico", "servicio", "estado", "consultorio", "desde", "hasta"], "/citas")


@app.get("/citas/nueva", response_class=HTMLResponse)
def cita_nueva(request: Request, paciente: str = ""):
    return pagina(request, "Nueva cita", "<h1>Nueva cita</h1>" + form_cita({"paciente": paciente}, {}, "/citas/nueva", True))


@app.post("/citas/nueva", response_class=HTMLResponse)
async def cita_crear(request: Request):
    v = leer_cita(await form(request))
    errs = validar_cita(v)
    if errs:
        return pagina(request, "Nueva cita", "<h1>Nueva cita</h1>" + form_cita(v, errs, "/citas/nueva", True))
    rec = {k: v[k] for k in ("paciente", "servicio", "medico", "fecha", "hora", "pago", "autorizacion", "canal", "estado", "observaciones")}
    rec["consultorio"] = v["consultorio"] or S.w.medicos[v["medico"]]["consultorio"]
    rec["motivo_cancelacion"] = ""
    cid = crear("citas", "C", rec, ancho=4)
    if v["autorizacion"]:
        cambiar("autorizaciones", v["autorizacion"], "estado", "Usada", derivado=True)
    return redir(f"/citas/{cid}", "Cambios aplicados")


@app.get("/citas/{cid}", response_class=HTMLResponse)
def cita_ver(request: Request, cid: str):
    if cid not in S.w.citas:
        return pagina(request, "No encontrada", "<h1>Cita no encontrada</h1>")
    return pagina(request, f"Cita {cid}", _cita(cid, None, {}))


def _cita(cid, v, errs) -> str:
    c = S.w.citas[cid]
    v = v or dict(c, paciente_txt=c["paciente"])
    fac = next((x for x in S.w.facturas.values() if x["cita"] == cid and x["estado"] != "Anulada"), None)
    info = (f"<h1>Cita {cid}</h1><div>{esc(nombre(c['paciente']))} ({link('/pacientes/' + c['paciente'], c['paciente'])}) · "
            f"Estado: <b>{c['estado']}</b>" + (f" · Motivo: {esc(c['motivo_cancelacion'])}" if c["motivo_cancelacion"] else "")
            + (f" · Factura: {link('/facturas/' + fac['id'], fac['id'])}" if fac else "") + "</div><br>")
    if c["estado"] == "Cancelada":
        return info + "<div class='ko'>Cita cancelada: no se puede reactivar ni modificar. Si el paciente la necesita, cree una cita nueva.</div>" \
            + tabla(["Fecha", "Hora", "Médico", "Servicio", "Consultorio", "Pago", "Autorización", "Canal"],
                    [[c["fecha"], c["hora"], esc(medico_nombre(c["medico"])), esc(c["servicio"]), c["consultorio"], c["pago"], c["autorizacion"], c["canal"]]])
    if c["estado"] in ("Atendida", "No asistió"):
        out = info + tabla(["Fecha", "Hora", "Médico", "Servicio", "Consultorio", "Pago", "Canal"],
                           [[c["fecha"], c["hora"], esc(medico_nombre(c["medico"])), esc(c["servicio"]), c["consultorio"], c["pago"], c["canal"]]])
        if c["estado"] == "Atendida" and not fac:
            out += f"<form method='post' action='/citas/{cid}/facturar' style='margin-top:10px'><button class='btn pri'>Facturar cita</button></form>"
        return out
    out = info + form_cita(v, errs, f"/citas/{cid}", False)
    out += (f"<h2>Acciones</h2><form class='form' method='post' action='/citas/{cid}/cancelar'><div class='grid'>"
            + campo("Motivo de cancelación", "motivo", "", "select", opts(MOTIVOS_CANCELACION, todos=None, vacio="(seleccione)"), errs.get("motivo"))
            + "<div><button class='btn dan'>Cancelar cita</button></div></div></form>")
    if d(c["fecha"]) <= HOY:
        out += f"<form method='post' action='/citas/{cid}/no-asistio' style='margin-top:8px'><button class='btn'>Marcar no asistió</button></form>"
    return out


@app.post("/citas/{cid}", response_class=HTMLResponse)
async def cita_aplicar(request: Request, cid: str):
    c = S.w.citas[cid]
    if c["estado"] not in ("Programada", "Confirmada"):
        return redir(f"/citas/{cid}", "!La cita no se puede modificar en su estado actual")
    v = leer_cita(await form(request))
    errs = validar_cita(v, cid)
    if errs:
        return pagina(request, f"Cita {cid}", _cita(cid, v, errs))
    v["consultorio"] = v["consultorio"] or S.w.medicos[v["medico"]]["consultorio"]
    for k in ("paciente", "servicio", "medico", "fecha", "hora", "consultorio", "pago", "autorizacion", "canal", "estado", "observaciones"):
        cambiar("citas", cid, k, v[k])
    return redir(f"/citas/{cid}", "Cambios aplicados")


@app.post("/citas/{cid}/cancelar", response_class=HTMLResponse)
async def cita_cancelar(request: Request, cid: str):
    fm = await form(request)
    if fm.get("motivo") not in MOTIVOS_CANCELACION:
        return pagina(request, f"Cita {cid}", _cita(cid, None, {"motivo": "Valor no válido"}))
    cambiar("citas", cid, "estado", "Cancelada")
    cambiar("citas", cid, "motivo_cancelacion", fm["motivo"])
    return redir(f"/citas/{cid}", "Cambios aplicados")


@app.post("/citas/{cid}/no-asistio")
def cita_no_asistio(cid: str):
    c = S.w.citas[cid]
    if c["estado"] in ("Programada", "Confirmada") and d(c["fecha"]) <= HOY:
        cambiar("citas", cid, "estado", "No asistió")
        return redir(f"/citas/{cid}", "Cambios aplicados")
    return redir(f"/citas/{cid}", "!No se puede marcar la inasistencia de esta cita")


def tarifa(c: dict) -> int:
    serv = SERVICIOS[c["servicio"]]
    return (serv[3].get(S.w.pacientes[c["paciente"]]["eps"]) if c["pago"] == "EPS" else None) or serv[2]


@app.post("/citas/{cid}/facturar")
def cita_facturar(cid: str):
    c = S.w.citas[cid]
    if c["estado"] != "Atendida" or any(x["cita"] == cid and x["estado"] != "Anulada" for x in S.w.facturas.values()):
        return redir(f"/citas/{cid}", "!La cita no se puede facturar")
    valor = tarifa(c)
    fid = crear("facturas", "F", dict(paciente=c["paciente"], cita=cid, concepto=c["servicio"], valor=valor, saldo=valor, fecha=f(HOY),
                                      vence=f(HOY + timedelta(days=30)), estado="Pendiente", motivo_anulacion=""))
    return redir(f"/facturas/{fid}", "Cambios aplicados")


@app.get("/elegir-paciente", response_class=HTMLResponse)
def elegir_paciente(request: Request, volver: str = "/citas/nueva", documento: str = "", nombre_: str = "", page: int = 1):
    q = dict(request.query_params)
    filas = []
    if q.get("documento") or q.get("nombre"):
        filas = [p for p in S.w.pacientes.values() if p["estado"] == "Activo"
                 and (not q.get("documento") or p["documento"] == q["documento"].strip())
                 and (not q.get("nombre") or coincide(f"{p['nombres']} {p['apellidos']}", q["nombre"]))]
    cuerpo = (f"<h1>Elegir paciente</h1><form class='panel' method='get' action='/elegir-paciente'><input type='hidden' name='volver' value='{esc(volver)}'>"
              f"<div class='grid'>{campo('Documento', 'documento', q.get('documento', ''))}{campo('Nombre', 'nombre', q.get('nombre', ''))}"
              "<div><button class='btn pri'>Filtrar</button></div></div><div class='hint'>Coincidencia exacta, incluye tildes</div></form>"
              + tabla(["Código", "Documento", "Nombre", "EPS", ""],
                      [[p["id"], p["documento"], esc(f"{p['nombres']} {p['apellidos']}"), p["eps"],
                        f'<a href="{esc(volver)}?paciente={p["id"]}">Elegir</a>'] for p in filas[:20]]))
    return pagina(request, "Elegir paciente", cuerpo)


@app.get("/agenda", response_class=HTMLResponse)
def agenda(request: Request, medico: str = "M-01", fecha: str = ""):
    fecha = fecha or f(HOY)
    errs = {} if fecha_ok(fecha) else {"fecha": "Valor no válido"}
    filas = []
    if not errs and medico in S.w.medicos:
        bl = bloqueado("Médico", medico, fecha)
        no = d(fecha).weekday() >= 5 or d(fecha).weekday() in mundo.NO_TRABAJA.get(medico, set())
        por_hora = {c["hora"]: c for c in S.w.citas.values() if c["medico"] == medico and c["fecha"] == fecha and c["estado"] != "Cancelada"}
        for h in SLOTS:
            c = por_hora.get(h)
            if c:
                filas.append([h, "Ocupado", link(f"/citas/{c['id']}", c["id"]), esc(nombre(c["paciente"])), esc(c["servicio"]), c["consultorio"]])
            else:
                filas.append([h, "Bloqueado" if bl else ("No atiende" if no else "Libre"), "", "", "", ""])
    cuerpo = ("<h1>Agenda por médico</h1><form class='panel' method='get' action='/agenda'><div class='grid'>"
              + campo("Médico", "medico", medico, "select", medicos_opts(todos=None), ancho="w2")
              + campo("Fecha", "fecha", fecha, error=errs.get("fecha"), ph="dd/mm/aaaa")
              + "<div><button class='btn pri'>Filtrar</button></div></div></form>"
              + tabla(["Hora", "Estado", "Cita", "Paciente", "Servicio", "Consultorio"], filas))
    return pagina(request, "Agenda por médico", cuerpo)


@app.get("/bloqueos", response_class=HTMLResponse)
def bloqueos(request: Request):
    filas = sorted(S.w.bloqueos.values(), key=lambda b: b["id"])
    cuerpo = ("<h1>Bloqueos de agenda</h1>" + barra("Bloqueos", '<a class="btn" href="/bloqueos/nuevo">Crear bloqueo</a>')
              + tabla(["ID", "Tipo de recurso", "Recurso", "Desde", "Hasta", "Motivo", "Observaciones"],
                      [[link(f"/bloqueos/{b['id']}", b["id"]), b["tipo_recurso"], esc(_recurso(b)), b["desde"], b["hasta"], b["motivo"], esc(b["observaciones"])]
                       for b in filas]))
    return pagina(request, "Bloqueos de agenda", cuerpo)


def _recurso(b) -> str:
    return f"Consultorio {b['recurso']}" if b["tipo_recurso"] == "Consultorio" else medico_nombre(b["recurso"])


@app.get("/bloqueos/nuevo", response_class=HTMLResponse)
def bloqueo_nuevo(request: Request):
    return pagina(request, "Nuevo bloqueo", _form_bloqueo({}, {}))


def _form_bloqueo(v, errs) -> str:
    recursos = [(c, f"Consultorio {c}") for c in CONSULTORIOS] + [(m["id"], m["nombre"]) for m in S.w.medicos.values()]
    return ("<h1>Nuevo bloqueo</h1><form class='form' method='post' action='/bloqueos/nuevo'><div class='grid'>"
            + campo("Tipo de recurso *", "tipo_recurso", v.get("tipo_recurso", ""), "select", opts(["Consultorio", "Médico"], todos=None, vacio="(seleccione)"), errs.get("tipo_recurso"))
            + campo("Recurso *", "recurso", v.get("recurso", ""), "select", opts(recursos, todos=None, vacio="(seleccione)"), errs.get("recurso"), "w2")
            + campo("Desde *", "desde", v.get("desde", ""), error=errs.get("desde"), ph="dd/mm/aaaa")
            + campo("Hasta *", "hasta", v.get("hasta", ""), error=errs.get("hasta"), ph="dd/mm/aaaa")
            + campo("Motivo *", "motivo", v.get("motivo", ""), "select", opts(MOTIVOS_BLOQUEO, todos=None, vacio="(seleccione)"), errs.get("motivo"))
            + campo("Observaciones", "observaciones", v.get("observaciones", ""), ancho="w3")
            + "</div><div class='acc'><button class='btn pri'>Aplicar</button></div></form>")


@app.post("/bloqueos/nuevo", response_class=HTMLResponse)
async def bloqueo_crear(request: Request):
    fm = await form(request)
    v = {k: fm.get(k, "").strip() for k in ("tipo_recurso", "recurso", "desde", "hasta", "motivo", "observaciones")}
    errs = {}
    if v["tipo_recurso"] not in ("Consultorio", "Médico"):
        errs["tipo_recurso"] = "Valor no válido"
    if (v["tipo_recurso"] == "Consultorio" and v["recurso"] not in CONSULTORIOS) or (v["tipo_recurso"] == "Médico" and v["recurso"] not in S.w.medicos):
        errs["recurso"] = "Valor no válido"
    for k in ("desde", "hasta"):
        if not fecha_ok(v[k]):
            errs[k] = "Valor no válido"
    if not errs and d(v["hasta"]) < d(v["desde"]):
        errs["hasta"] = "Valor no válido"
    if v["motivo"] not in MOTIVOS_BLOQUEO:
        errs["motivo"] = "Valor no válido"
    if not errs:
        for b in S.w.bloqueos.values():
            if b["tipo_recurso"] == v["tipo_recurso"] and b["recurso"] == v["recurso"] and d(b["desde"]) <= d(v["hasta"]) and d(v["desde"]) <= d(b["hasta"]):
                errs["desde"] = f"Ya existe un bloqueo para ese recurso en esas fechas ({b['id']})"
    if errs:
        return pagina(request, "Nuevo bloqueo", _form_bloqueo(v, errs))
    bid = crear("bloqueos", "B", v)
    return redir(f"/bloqueos/{bid}", "Cambios aplicados")


@app.get("/bloqueos/{bid}", response_class=HTMLResponse)
def bloqueo_ver(request: Request, bid: str):
    b = S.w.bloqueos[bid]
    return pagina(request, f"Bloqueo {bid}", f"<h1>Bloqueo {bid}</h1>" + tabla(["Tipo de recurso", "Recurso", "Desde", "Hasta", "Motivo", "Observaciones"],
                                                                                [[b["tipo_recurso"], esc(_recurso(b)), b["desde"], b["hasta"], b["motivo"], esc(b["observaciones"])]]))


# =============================================================================================== facturación
@app.get("/facturas", response_class=HTMLResponse)
def facturas(request: Request, page: int = 1):
    q = dict(request.query_params)
    errs = validar_filtros(q, fechas=("vence_desde", "vence_hasta"), patrones={"id": r"F-\d{4}"})
    filas = list(S.w.facturas.values())
    if not errs:
        if q.get("id"):
            filas = [x for x in filas if x["id"] == q["id"].strip()]
        if q.get("paciente"):
            filas = [x for x in filas if coincide(nombre(x["paciente"]), q["paciente"]) or S.w.pacientes[x["paciente"]]["documento"] == q["paciente"].strip()]
        if q.get("estado"):
            filas = [x for x in filas if x["estado"] == q["estado"]]
        if q.get("vence_desde"):
            filas = [x for x in filas if d(x["vence"]) >= d(q["vence_desde"])]
        if q.get("vence_hasta"):
            filas = [x for x in filas if d(x["vence"]) <= d(q["vence_hasta"])]
    filas.sort(key=lambda x: x["id"])
    vis, pag = paginar(request, filas, page)
    cuerpo = ("<h1>Facturas</h1>" + filtros("/facturas", [
        campo("ID", "id", q.get("id", ""), error=errs.get("id")),
        campo("Paciente", "paciente", q.get("paciente", "")),
        campo("Estado", "estado", q.get("estado", ""), "select", opts(["Pendiente", "Vencida", "Pagada", "Anulada"])),
        campo("Vence desde", "vence_desde", q.get("vence_desde", ""), error=errs.get("vence_desde"), ph="dd/mm/aaaa"),
        campo("Vence hasta", "vence_hasta", q.get("vence_hasta", ""), error=errs.get("vence_hasta"), ph="dd/mm/aaaa")])
        + barra("Facturas", boton_exportar("/facturas/exportar", q) + '<a class="btn" href="/facturas/nueva">Crear factura</a>')
        + tabla(["ID", "Fecha", "Paciente", "Concepto", "Valor", "Saldo", "Vence", "Estado"],
                [[link(f"/facturas/{x['id']}", x["id"]), x["fecha"], esc(nombre(x["paciente"])), esc(x["concepto"]), pesos(x["valor"]),
                  pesos(x["saldo"]), x["vence"], x["estado"]] for x in vis]) + pag)
    return pagina(request, "Facturas", cuerpo)


@app.post("/facturas/exportar")
async def facturas_exportar(request: Request):
    return exportar("Facturas", await form(request), ["id", "paciente", "estado", "vence_desde", "vence_hasta"], "/facturas")


def _form_factura(v, errs) -> str:
    return ("<h1>Nueva factura</h1><form class='form' method='post' action='/facturas/nueva'><div class='grid'>"
            + campo("Paciente *", "paciente", v.get("paciente", ""), error=errs.get("paciente"), ph="Código o documento")
            + '<div><a class="btn" href="/elegir-paciente?volver=/facturas/nueva">Elegir paciente</a></div>'
            + campo("Concepto *", "concepto", v.get("concepto", ""), error=errs.get("concepto"), ancho="w2")
            + campo("Valor *", "valor", v.get("valor", ""), error=errs.get("valor"))
            + campo("Cita", "cita", v.get("cita", ""), error=errs.get("cita"), ph="C-0000")
            + "</div><div class='acc'><button class='btn pri'>Aplicar</button></div></form>")


@app.get("/facturas/nueva", response_class=HTMLResponse)
def factura_nueva(request: Request, paciente: str = ""):
    return pagina(request, "Nueva factura", _form_factura({"paciente": paciente}, {}))


@app.post("/facturas/nueva", response_class=HTMLResponse)
async def factura_crear(request: Request):
    v = {k: (await form(request)).get(k, "").strip() for k in ("paciente", "concepto", "valor", "cita")}
    errs = {}
    pid = paciente_de(v["paciente"])
    if not pid:
        errs["paciente"] = "Valor no válido"
    if not v["concepto"]:
        errs["concepto"] = "Campo obligatorio"
    valor = num(v["valor"])
    if not valor:
        errs["valor"] = "Valor no válido"
    if v["cita"] and (v["cita"] not in S.w.citas or (pid and S.w.citas[v["cita"]]["paciente"] != pid)):
        errs["cita"] = "Valor no válido"
    if errs:
        return pagina(request, "Nueva factura", _form_factura(v, errs))
    fid = crear("facturas", "F", dict(paciente=pid, cita=v["cita"], concepto=v["concepto"], valor=valor, saldo=valor, fecha=f(HOY),
                                      vence=f(HOY + timedelta(days=30)), estado="Pendiente", motivo_anulacion=""))
    return redir(f"/facturas/{fid}", "Cambios aplicados")


@app.get("/facturas/{fid}", response_class=HTMLResponse)
def factura_ver(request: Request, fid: str):
    if fid not in S.w.facturas:
        return pagina(request, "No encontrada", "<h1>Factura no encontrada</h1>")
    return pagina(request, f"Factura {fid}", _factura(fid, {}))


def _factura(fid, errs) -> str:
    x = S.w.facturas[fid]
    pagos_ = [p for p in S.w.pagos.values() if p["factura"] == fid]
    out = (f"<h1>Factura {fid}</h1>" + tabla(["Paciente", "Cita", "Concepto", "Valor", "Saldo", "Fecha", "Vence", "Estado"],
                                             [[link(f"/pacientes/{x['paciente']}", nombre(x["paciente"])), link(f"/citas/{x['cita']}", x["cita"]) if x["cita"] else "",
                                               esc(x["concepto"]), pesos(x["valor"]), pesos(x["saldo"]), x["fecha"], x["vence"], x["estado"]]])
           + (f"<div style='margin-top:6px'>Motivo de anulación: {esc(x['motivo_anulacion'])}</div>" if x["estado"] == "Anulada" else "")
           + "<h2>Pagos</h2>" + tabla(["ID", "Fecha", "Medio", "Referencia", "Valor", "Estado"],
                                      [[link(f"/pagos/{p['id']}", p["id"]), p["fecha"], p["medio"], esc(p["referencia"]), pesos(p["valor"]), p["estado"]] for p in pagos_]))
    if x["estado"] != "Anulada":
        if x["saldo"] > 0:
            out += f"<div style='margin-top:8px'><a class='btn pri' href='/pagos/nuevo?factura={fid}'>Registrar pago</a></div>"
        out += (f"<h2>Datos</h2><form class='form' method='post' action='/facturas/{fid}'><div class='grid'>"
                + campo("Paciente", "paciente", x["paciente"], error=errs.get("paciente"), ph="Código o documento")
                + "</div><div class='acc'><button class='btn pri'>Aplicar</button></div></form>"
                f"<h2>Anular</h2><form class='form' method='post' action='/facturas/{fid}/anular'><div class='grid'>"
                + campo("Motivo de anulación", "motivo", "", "select", opts(MOTIVOS_ANULACION, todos=None, vacio="(seleccione)"), errs.get("motivo"))
                + "<div><button class='btn dan'>Anular factura</button></div></div></form>")
    return out


@app.post("/facturas/{fid}", response_class=HTMLResponse)
async def factura_aplicar(request: Request, fid: str):
    fm = await form(request)
    pid = paciente_de(fm.get("paciente", ""))
    if not pid:
        return pagina(request, f"Factura {fid}", _factura(fid, {"paciente": "Valor no válido"}))
    cambiar("facturas", fid, "paciente", pid)
    return redir(f"/facturas/{fid}", "Cambios aplicados")


@app.post("/facturas/{fid}/anular", response_class=HTMLResponse)
async def factura_anular(request: Request, fid: str):
    fm = await form(request)
    x = S.w.facturas[fid]
    if fm.get("motivo") not in MOTIVOS_ANULACION:
        return pagina(request, f"Factura {fid}", _factura(fid, {"motivo": "Valor no válido"}))
    if any(p["factura"] == fid and p["estado"] == "Aplicado" for p in S.w.pagos.values()):
        return pagina(request, f"Factura {fid}", _factura(fid, {"motivo": "La factura tiene pagos aplicados: reverse los pagos antes de anular"}))
    if x["estado"] == "Anulada":
        return redir(f"/facturas/{fid}", "!La factura ya está anulada")
    cambiar("facturas", fid, "estado", "Anulada")
    cambiar("facturas", fid, "motivo_anulacion", fm["motivo"])
    return redir(f"/facturas/{fid}", "Cambios aplicados")


@app.get("/pagos", response_class=HTMLResponse)
def pagos(request: Request, page: int = 1):
    q = dict(request.query_params)
    errs = validar_filtros(q, fechas=("desde", "hasta"), patrones={"factura": r"F-\d{4}"})
    filas = list(S.w.pagos.values())
    if not errs:
        if q.get("factura"):
            filas = [p for p in filas if p["factura"] == q["factura"].strip()]
        if q.get("paciente"):
            filas = [p for p in filas if coincide(nombre(p["paciente"]), q["paciente"])]
        for k in ("medio", "estado"):
            if q.get(k):
                filas = [p for p in filas if p[k] == q[k]]
        if q.get("desde"):
            filas = [p for p in filas if d(p["fecha"]) >= d(q["desde"])]
        if q.get("hasta"):
            filas = [p for p in filas if d(p["fecha"]) <= d(q["hasta"])]
    filas.sort(key=lambda p: (d(p["fecha"]), p["id"]))
    vis, pag = paginar(request, filas, page)
    cuerpo = ("<h1>Pagos</h1>" + filtros("/pagos", [
        campo("Factura", "factura", q.get("factura", ""), error=errs.get("factura")),
        campo("Paciente", "paciente", q.get("paciente", "")),
        campo("Medio", "medio", q.get("medio", ""), "select", opts(["Efectivo", "Tarjeta", "Transferencia"])),
        campo("Estado", "estado", q.get("estado", ""), "select", opts(["Aplicado", "Reversado"])),
        campo("Fecha desde", "desde", q.get("desde", ""), error=errs.get("desde"), ph="dd/mm/aaaa"),
        campo("Fecha hasta", "hasta", q.get("hasta", ""), error=errs.get("hasta"), ph="dd/mm/aaaa")])
        + barra("Pagos", boton_exportar("/pagos/exportar", q) + '<a class="btn" href="/pagos/nuevo">Crear pago</a>')
        + tabla(["ID", "Fecha", "Factura", "Paciente", "Medio", "Referencia", "Valor", "Estado"],
                [[link(f"/pagos/{p['id']}", p["id"]), p["fecha"], link(f"/facturas/{p['factura']}", p["factura"]), esc(nombre(p["paciente"])),
                  p["medio"], esc(p["referencia"]), pesos(p["valor"]), p["estado"]] for p in vis]) + pag)
    return pagina(request, "Pagos", cuerpo)


@app.post("/pagos/exportar")
async def pagos_exportar(request: Request):
    return exportar("Pagos", await form(request), ["factura", "paciente", "medio", "estado", "desde", "hasta"], "/pagos")


def _form_pago(v, errs) -> str:
    return ("<h1>Nuevo pago</h1><form class='form' method='post' action='/pagos/nuevo'><div class='grid'>"
            + campo("Factura *", "factura", v.get("factura", ""), error=errs.get("factura"), ph="F-0000")
            + campo("Medio *", "medio", v.get("medio", ""), "select", opts(["Efectivo", "Tarjeta", "Transferencia"], todos=None, vacio="(seleccione)"), errs.get("medio"))
            + campo("Referencia", "referencia", v.get("referencia", ""), error=errs.get("referencia"))
            + campo("Valor *", "valor", v.get("valor", ""), error=errs.get("valor"))
            + "</div><div class='acc'><button class='btn pri'>Aplicar</button></div></form>")


@app.get("/pagos/nuevo", response_class=HTMLResponse)
def pago_nuevo(request: Request, factura: str = ""):
    return pagina(request, "Nuevo pago", _form_pago({"factura": factura}, {}))


@app.post("/pagos/nuevo", response_class=HTMLResponse)
async def pago_crear(request: Request):
    v = {k: (await form(request)).get(k, "").strip() for k in ("factura", "medio", "referencia", "valor")}
    errs = {}
    x = S.w.facturas.get(v["factura"])
    if not x or x["estado"] == "Anulada":
        errs["factura"] = "Valor no válido"
    if v["medio"] not in ("Efectivo", "Tarjeta", "Transferencia"):
        errs["medio"] = "Valor no válido"
    if v["medio"] == "Transferencia" and not v["referencia"]:
        errs["referencia"] = "Obligatoria para transferencias"
    if v["referencia"] and any(p["referencia"] == v["referencia"] for p in S.w.pagos.values()):
        errs["referencia"] = "Ya existe un pago con esa referencia"
    valor = num(v["valor"])
    if not valor or (x and valor > x["saldo"]):
        errs["valor"] = "Valor no válido" if not valor else f"Supera el saldo ({pesos(x['saldo'])})"
    if errs:
        return pagina(request, "Nuevo pago", _form_pago(v, errs))
    gid = crear("pagos", "PG", dict(factura=x["id"], paciente=x["paciente"], fecha=f(HOY), valor=valor, medio=v["medio"],
                                    referencia=v["referencia"], estado="Aplicado"))
    recalcular_factura(x["id"])
    return redir(f"/pagos/{gid}", "Cambios aplicados")


@app.get("/pagos/{gid}", response_class=HTMLResponse)
def pago_ver(request: Request, gid: str):
    p = S.w.pagos[gid]
    cuerpo = (f"<h1>Pago {gid}</h1>" + tabla(["Factura", "Paciente", "Fecha", "Medio", "Referencia", "Valor", "Estado"],
                                             [[link(f"/facturas/{p['factura']}", p["factura"]), esc(nombre(p["paciente"])), p["fecha"], p["medio"],
                                               esc(p["referencia"]), pesos(p["valor"]), p["estado"]]]))
    if p["estado"] == "Aplicado":
        cuerpo += f"<form method='post' action='/pagos/{gid}/reversar' style='margin-top:10px'><button class='btn dan'>Reversar pago</button></form>"
    return pagina(request, f"Pago {gid}", cuerpo)


@app.post("/pagos/{gid}/reversar")
def pago_reversar(gid: str):
    p = S.w.pagos[gid]
    if p["estado"] != "Aplicado":
        return redir(f"/pagos/{gid}", "!El pago ya está reversado")
    cambiar("pagos", gid, "estado", "Reversado")
    recalcular_factura(p["factura"])
    return redir(f"/pagos/{gid}", "Cambios aplicados")


@app.get("/autorizaciones", response_class=HTMLResponse)
def autorizaciones(request: Request, page: int = 1):
    q = dict(request.query_params)
    filas = list(S.w.autorizaciones.values())
    if q.get("paciente"):
        filas = [a for a in filas if coincide(nombre(a["paciente"]), q["paciente"])]
    if q.get("numero"):
        filas = [a for a in filas if a["numero_eps"] == q["numero"].strip()]
    if q.get("estado"):
        filas = [a for a in filas if a["estado"] == q["estado"]]
    filas.sort(key=lambda a: a["id"])
    vis, pag = paginar(request, filas, page)
    cuerpo = ("<h1>Autorizaciones</h1>" + filtros("/autorizaciones", [
        campo("Paciente", "paciente", q.get("paciente", "")),
        campo("N.º EPS", "numero", q.get("numero", "")),
        campo("Estado", "estado", q.get("estado", ""), "select", opts(["Pendiente", "Aprobada", "Usada", "Vencida"]))])
        + tabla(["ID", "Paciente", "EPS", "N.º EPS", "Servicio", "Estado", "Vence"],
                [[link(f"/autorizaciones/{a['id']}", a["id"]), esc(nombre(a["paciente"])), a["eps"], esc(a["numero_eps"]), esc(a["servicio"]),
                  a["estado"], a["vence"]] for a in vis]) + pag)
    return pagina(request, "Autorizaciones", cuerpo)


@app.get("/autorizaciones/{aid}", response_class=HTMLResponse)
def autorizacion_ver(request: Request, aid: str, errs: dict | None = None):
    a = S.w.autorizaciones[aid]
    errs = errs or {}
    cuerpo = (f"<h1>Autorización {aid}</h1>" + tabla(["Paciente", "EPS", "Servicio", "Vence"],
                                                     [[link(f"/pacientes/{a['paciente']}", nombre(a["paciente"])), a["eps"], esc(a["servicio"]), a["vence"]]])
              + f"<form class='form' method='post' action='/autorizaciones/{aid}' style='margin-top:10px'><div class='grid'>"
              + campo("N.º EPS", "numero_eps", a["numero_eps"], error=errs.get("numero_eps"), ancho="w2")
              + campo("Estado", "estado", a["estado"], "select", opts(["Pendiente", "Aprobada", "Usada", "Vencida"], todos=None))
              + "</div><div class='acc'><button class='btn pri'>Aplicar</button></div></form>")
    return pagina(request, f"Autorización {aid}", cuerpo)


@app.post("/autorizaciones/{aid}", response_class=HTMLResponse)
async def autorizacion_aplicar(request: Request, aid: str):
    fm = await form(request)
    numero = fm.get("numero_eps", "").strip()
    if not re.fullmatch(r"[A-Z]{3}-\d{4}-\d{6}", numero):
        return autorizacion_ver(request, aid, {"numero_eps": "Valor no válido"})
    cambiar("autorizaciones", aid, "numero_eps", numero)
    if fm.get("estado") in ("Pendiente", "Aprobada", "Usada", "Vencida"):
        cambiar("autorizaciones", aid, "estado", fm["estado"])
    return redir(f"/autorizaciones/{aid}", "Cambios aplicados")


# =============================================================================================== catálogos, reportes, herramientas
@app.get("/medicos", response_class=HTMLResponse)
def medicos(request: Request):
    return pagina(request, "Médicos", "<h1>Médicos</h1>" + tabla(["Código", "Nombre", "Especialidad", "Consultorio", "Atiende"],
                  [[m["id"], esc(m["nombre"]), m["especialidad"], m["consultorio"], "lunes a jueves" if m["id"] in mundo.NO_TRABAJA else "lunes a viernes"]
                   for m in S.w.medicos.values()]))


@app.get("/consultorios", response_class=HTMLResponse)
def consultorios(request: Request):
    return pagina(request, "Consultorios", "<h1>Consultorios</h1>" + tabla(["Consultorio", "Piso", "Tipo", "Uso"],
                  [[c, c[0], t, USO_CONSULTORIO.get(c, "Consulta general")] for c, t in CONSULTORIOS.items()]))


@app.get("/servicios", response_class=HTMLResponse)
def servicios(request: Request):
    filas = [[sid, esc(n), esp, pesos(part)] + [pesos(t[e]) if t[e] else "No cubre" for e in EPS] for n, (sid, esp, part, t) in SERVICIOS.items()]
    return pagina(request, "Servicios y tarifas", "<h1>Servicios y tarifas</h1>" + tabla(["Código", "Servicio", "Especialidad", "Particular"] + EPS, filas))


@app.get("/reportes", response_class=HTMLResponse)
def reportes(request: Request):
    filas = sorted(S.w.reportes.values(), key=lambda r: r["id"], reverse=True)
    def ftxt(fs):
        return " · ".join(f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in fs.items()) or "(sin filtros)"
    return pagina(request, "Reportes generados", "<h1>Reportes generados</h1>" + tabla(["ID", "Tipo", "Filtros", "Usuario", "Generado"],
                  [[r["id"], r["tipo"], esc(ftxt(r["filtros"])), r["usuario"], r["fecha"]] for r in filas]))


@app.get("/bitacora", response_class=HTMLResponse)
def bitacora(request: Request, page: int = 1):
    q = dict(request.query_params)
    errs = validar_filtros(q, fechas=("desde", "hasta"))
    filas = list(reversed(S.w.bitacora))
    if not errs:
        if q.get("entidad"):
            filas = [b for b in filas if b["entidad"] == q["entidad"]]
        if q.get("registro"):
            filas = [b for b in filas if b["registro"] == q["registro"].strip()]
        if q.get("usuario"):
            filas = [b for b in filas if b["usuario"] == q["usuario"].strip()]
        if q.get("desde"):
            filas = [b for b in filas if d(b["fecha"][:10]) >= d(q["desde"])]
        if q.get("hasta"):
            filas = [b for b in filas if d(b["fecha"][:10]) <= d(q["hasta"])]
    vis, pag = paginar(request, filas, page)

    def accion(b):
        if b["revertido"]:
            return "Revertido"
        return f"<form method='post' action='/bitacora/{b['id']}/revertir' style='margin:0'><button class='btn' style='height:18px;line-height:16px'>Revertir</button></form>"
    cuerpo = ("<h1>Bitácora de cambios</h1>" + filtros("/bitacora", [
        campo("Entidad", "entidad", q.get("entidad", ""), "select", opts(["Pacientes", "Citas", "Facturas", "Pagos", "Autorizaciones"])),
        campo("Registro", "registro", q.get("registro", ""), ph="P-0000, C-0000"),
        campo("Usuario", "usuario", q.get("usuario", "")),
        campo("Fecha desde", "desde", q.get("desde", ""), error=errs.get("desde"), ph="dd/mm/aaaa"),
        campo("Fecha hasta", "hasta", q.get("hasta", ""), error=errs.get("hasta"), ph="dd/mm/aaaa")], hint=False)
        + tabla(["Fecha", "Usuario", "Entidad", "Registro", "Campo", "Antes", "Después", ""],
                [[b["fecha"], b["usuario"], b["entidad"], link(_url_registro(b["registro"]), b["registro"]), b["campo"], esc(b["antes"]), esc(b["despues"]), accion(b)]
                 for b in vis]) + pag)
    return pagina(request, "Bitácora de cambios", cuerpo)


def _url_registro(rid: str) -> str:
    return {"P": "/pacientes/", "C": "/citas/", "F": "/facturas/", "A": "/autorizaciones/"}.get(rid[:1], "/") + rid


@app.post("/bitacora/{lid}/revertir")
def revertir(lid: str):
    b = next((x for x in S.w.bitacora if x["id"] == lid), None)
    if not b or b["revertido"]:
        return redir("/bitacora", "!Ese cambio ya fue revertido")
    tabla_ = {"Pacientes": "pacientes", "Citas": "citas", "Facturas": "facturas", "Pagos": "pagos", "Autorizaciones": "autorizaciones"}[b["entidad"]]
    reg = getattr(S.w, tabla_).get(b["registro"])
    if tabla_ == "facturas" and b["campo"] == "estado":
        return redir(f"/bitacora?registro={b['registro']}", "!Las anulaciones de facturas no se pueden revertir; emita una factura nueva")
    actual = reg.get(b["campo"])
    mostrado = medico_nombre(actual) if (tabla_ == "citas" and b["campo"] == "medico") else actual
    if str(mostrado) != b["despues"]:
        return redir(f"/bitacora?registro={b['registro']}", f"!No se puede revertir: el valor actual ({mostrado}) ya no es el de este cambio")
    nuevo = b["antes"]
    if tabla_ == "citas":
        if reg["estado"] == "Cancelada" and b["campo"] != "estado":
            return redir(f"/bitacora?registro={b['registro']}", "!No se puede revertir: la cita está cancelada")
        if b["campo"] == "estado":
            return redir(f"/bitacora?registro={b['registro']}", "!Los cambios de estado de una cita no se pueden revertir")
        v = dict(reg)
        if b["campo"] == "medico":
            nuevo = S.w.medico_por_nombre(b["antes"])["id"]
        v[b["campo"]] = nuevo
        # al revertir solo importan los choques de agenda (la cita puede estar atendida o ser de una fecha pasada)
        errs = validar_cita(dict(v, paciente=reg["paciente"], estado="Programada"), reg["id"])
        errs = {k: e for k, e in errs.items() if "ocupado" in e or "ya tiene" in e or "bloqueada" in e}
        if errs:
            return redir(f"/bitacora?registro={b['registro']}", "!No se puede revertir: el cupo o el consultorio de destino está ocupado")
    cambiar(tabla_, b["registro"], b["campo"], nuevo)
    b["revertido"] = True
    return redir(f"/bitacora?registro={b['registro']}", "Cambios aplicados")


@app.get("/integraciones", response_class=HTMLResponse)
def integraciones(request: Request):
    return pagina(request, "Integraciones", "<h1>Integraciones</h1>" + tabla(["ID", "Nombre", "Usuario", "Estado"],
                  [[link(f"/integraciones/{i['id']}", i["id"]), esc(i["nombre"]), i["usuario"], i["estado"]] for i in S.w.integraciones.values()]))


@app.get("/integraciones/{iid}", response_class=HTMLResponse)
def integracion(request: Request, iid: str):
    i = S.w.integraciones[iid]
    filas = [["Nombre", esc(i["nombre"])], ["Usuario de integración", i["usuario"]], ["Endpoint de resultados", esc(i["endpoint_resultados"])],
             ["Endpoint de órdenes", esc(i["endpoint_ordenes"])], ["Clave", esc(i["clave"])], ["Estado", i["estado"]]]
    return pagina(request, f"Integraciones {iid}", f"<h1>Integraciones {iid}</h1><table class='kv'>"
                  + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in filas) + "</table>")
