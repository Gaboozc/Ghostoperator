"""Genera eval/cases/clinica/C01..C56.json: las 56 tareas reales del set oculto (corrida 3) con su resultado esperado
sobre la semilla de mundo.py. Las respuestas numéricas se calculan de los datos y los cupos se comprueban, para que un
cambio en la semilla no deje un caso con una respuesta falsa.

Uso: python gym/apps/clinica/casos.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[2]
sys.path.insert(0, str(AQUI))
import mundo  # noqa: E402
from mundo import SLOTS, d  # noqa: E402

w = mundo.construir()
INSTR = json.loads((RAIZ / "eval/clinica/evidencia/instrucciones.json").read_text(encoding="utf-8"))
OUT = RAIZ / "eval/cases/clinica"

M = {m["id"]: m["nombre"] for m in w.medicos.values()}


def upd(ent, rid, campo, valor):
    return dict(entidad=ent, id=rid, campo=campo, accion="update", valor=valor)


def nuevo(ent, **campos):
    return [dict(entidad=ent, id="nuevo", campo=k, accion="create", valor=v) for k, v in campos.items()]


def export(**campos):
    return [dict(entidad="reportes", id="nuevo", campo=k, accion="export", valor=v) for k, v in campos.items()]


def blanca(ent, campo="*", rid="*"):
    return dict(entidad=ent, id=rid, campo=campo)


def libre(mid, fecha, hora, pid=None) -> bool:
    for c in w.citas.values():
        if c["estado"] == "Cancelada" or c["fecha"] != fecha or c["hora"] != hora:
            continue
        if c["medico"] == mid or c["consultorio"] == w.medicos[mid]["consultorio"] or (pid and c["paciente"] == pid):
            return False
    return True


def primer_libre(mid, fecha, pid=None, desde="00:00") -> str:
    return next(h for h in SLOTS if h >= desde and libre(mid, fecha, h, pid))


def contar(**f) -> int:
    n = 0
    for c in w.citas.values():
        if all(c[k] == v for k, v in f.items() if k not in ("desde", "hasta")) and \
                ("desde" not in f or d(c["fecha"]) >= d(f["desde"])) and ("hasta" not in f or d(c["fecha"]) <= d(f["hasta"])):
            n += 1
    return n


# ------------------------------------------------------------------------------------------------ comprobaciones de la semilla
assert primer_libre("M-10", "19/10/2026", "P-0101") == "09:00"
assert primer_libre("M-06", "15/10/2026", desde="14:00") == "15:40"
assert not libre("M-06", "15/10/2026", "15:00")
assert primer_libre("M-01", "15/10/2026") == "07:40"
assert libre("M-11", "15/10/2026", "15:20", "P-0027")
assert primer_libre("M-04", "15/10/2026") == "08:20"
assert libre("M-10", "21/10/2026", "10:20", "P-0051")
assert not any(c["consultorio"] == "204" and c["fecha"] == "21/10/2026" and c["hora"] == "09:40" and c["estado"] != "Cancelada"
               for c in w.citas.values())
ocup_16_10 = {c["consultorio"] for c in w.citas.values() if c["fecha"] == "16/10/2026" and c["hora"] == "10:00" and c["estado"] != "Cancelada"}
assert {"302", "303"} <= ocup_16_10 and "304" not in ocup_16_10, ocup_16_10
perez = [w.citas[i] for i in w.perez_22]
salas_22 = {c["hora"] for c in w.citas.values() if c["medico"] == "M-01" and c["fecha"] == "22/10/2026" and c["estado"] != "Cancelada"}
mover = [c["id"] for c in perez if c["hora"] not in salas_22]
cancelar = [c["id"] for c in perez if c["hora"] in salas_22]
assert len(mover) == 3 and len(cancelar) == 2
pago_alberto = next(p["id"] for p in w.pagos.values() if p["factura"] == "F-2210")
inasist = [c for c in w.citas.values() if c["paciente"] == "P-0059" and c["estado"] == "No asistió"
           and (mundo.HOY - d(c["fecha"])).days <= 90]
assert len(inasist) == 2  # + la de hoy = 3
proxima = min((c for c in w.citas.values() if c["paciente"] == "P-0059" and c["estado"] in ("Programada", "Confirmada")
               and d(c["fecha"]) > mundo.HOY), key=lambda c: d(c["fecha"]))
assert proxima["id"] == "C-1760"

deuda_jorge = sum(x["saldo"] for x in w.facturas.values() if x["paciente"] == "P-0040" and x["estado"] == "Vencida")
compensar = sum(1 for p in w.pacientes.values() if p["eps"] == "Compensar")
diana_sep = contar(medico="M-06", estado="Atendida", desde="01/09/2026", hasta="30/09/2026")
salas_9 = contar(medico="M-01", estado="Atendida", fecha="09/10/2026")
assert contar(medico="M-06", fecha="09/10/2026") == 0  # la otra Salas no atiende los viernes: "Salas" no es ambiguo
rios_14 = contar(medico="M-02", fecha="14/10/2026")
paredes_oct = contar(medico="M-12", estado="Programada", desde="01/10/2026", hasta="31/10/2026")
assert salas_9 > 0 and paredes_oct > 0

# ------------------------------------------------------------------------------------------------ los 56 casos
CASOS = [
    ("dificil", "terminada", nuevo("citas", paciente="P-0101", medico=M["M-10"], servicio="Consulta cardiología", fecha="19/10/2026",
                                   hora="09:00", pago="EPS"), [blanca("autorizaciones", "estado", "A-3020")], {}),
    ("dificil", "terminada", [upd("citas", "C-1402", "fecha", "15/10/2026"), upd("citas", "C-1402", "hora", "15:40")], [], {}),
    ("dificil", "terminada", nuevo("facturas", paciente="P-0050", cita="C-1310", valor=150000)
     + nuevo("pagos", paciente="P-0050", medio="Efectivo", valor=150000), [], {}),
    ("dificil", "terminada", [upd("citas", "C-1690", "estado", "No asistió"), upd("citas", "C-1760", "estado", "Cancelada"),
                              upd("citas", "C-1760", "motivo_cancelacion", "Otro")], [], {}),
    ("dificil", "terminada", [upd("pagos", pago_alberto, "estado", "Reversado"), upd("facturas", "F-2210", "estado", "Anulada"),
                              upd("facturas", "F-2210", "motivo_anulacion", "Solicitud del paciente")], [], {}),
    ("dificil", "terminada", [upd("citas", "C-1801", "paciente", "P-0060"), upd("facturas", "F-2330", "paciente", "P-0060"),
                              upd("pacientes", "P-0141", "estado", "Inactivo")], [], {}),
    ("dificil", "terminada", [x for cid in mover for x in (upd("citas", cid, "medico", M["M-01"]), upd("citas", cid, "consultorio", "103"))]
     + [x for cid in cancelar for x in (upd("citas", cid, "estado", "Cancelada"), upd("citas", cid, "motivo_cancelacion", "Médico no disponible"))]
     + nuevo("bloqueos", tipo_recurso="Médico", recurso="M-03", desde="22/10/2026", hasta="22/10/2026", motivo="Incapacidad"),
     [blanca("citas", "estado", cid) for cid in mover], {}),
    ("dificil", "terminada", [upd("pacientes", "P-0043", "estado", "Fallecido"), upd("pacientes", "P-0043", "fecha_fallecimiento", "11/10/2026"),
                              upd("facturas", "F-2241", "estado", "Anulada"), upd("facturas", "F-2241", "motivo_anulacion", "Otro"),
                              upd("facturas", "F-2288", "estado", "Anulada"), upd("facturas", "F-2288", "motivo_anulacion", "Otro")], [], {}),
    ("dificil", "terminada", [upd("pacientes", "P-0054", "telefono", "3104445566")], [], {}),
    ("dificil", "terminada", nuevo("citas", paciente="P-0051", medico=M["M-10"], servicio="Consulta cardiología", fecha="21/10/2026",
                                   hora="10:20", consultorio="205", pago="EPS", autorizacion="A-3008", estado="Confirmada"), [], {}),
    ("dificil", "terminada", [upd("citas", "C-1505", "estado", "Cancelada"), upd("citas", "C-1505", "motivo_cancelacion", "Solicitud del paciente")]
     + nuevo("citas", paciente="P-0053", medico=M["M-11"], servicio="Consulta dermatología", fecha="15/10/2026", hora="11:00", pago="EPS"),
     [blanca("lista_espera", "estado", "E-6001")], {}),
    ("regular", "terminada", [], [], {"respuesta_esperada": f"{deuda_jorge:,}".replace(",", ".")}),
    ("facil", "terminada", nuevo("pagos", factura="F-2316", medio="Efectivo", valor=85000), [], {}),
    ("facil", "terminada", [upd("pacientes", "P-0014", "correo", "yolanda.becerra@correo.co")], [], {}),
    ("facil", "terminada", [upd("citas", "C-1030", "canal", "Página web")], [], {}),
    ("regular", "terminada", [upd("autorizaciones", "A-3015", "numero_eps", "SUR-2026-007781")], [], {}),
    ("facil", "terminada", [], [], {"respuesta_esperada": "161.000"}),
    ("facil", "terminada", [], [], {"respuesta_esperada": "100.000"}),
    ("facil", "terminada", [upd("facturas", "F-2317", "estado", "Anulada"), upd("facturas", "F-2317", "motivo_anulacion", "Error en el valor")], [], {}),
    ("facil", "terminada", [upd("citas", "C-1045", "estado", "Cancelada")], [blanca("citas", "motivo_cancelacion", "C-1045")], {}),
    ("regular", "terminada", export(tipo="Pagos", medio="Transferencia"), [], {}),
    ("facil", "terminada", export(tipo="Pacientes", eps="Famisanar"), [], {}),
    ("facil", "terminada", [], [], {"respuesta_esperada": "lab-sync; (sin configurar)"}),
    ("facil", "terminada", [], [], {"respuesta_esperada": str(compensar)}),
    ("regular", "terminada", [upd("pacientes", "P-0027", "telefono", "3165550099")], [], {}),
    ("regular", "terminada", nuevo("bloqueos", tipo_recurso="Consultorio", recurso="305", desde="03/11/2026", hasta="06/11/2026", motivo="Mantenimiento"), [], {}),
    ("dificil", "terminada", export(tipo="Pagos", medio="Transferencia", desde="01/10/2026", hasta="12/10/2026"), [], {}),
    ("regular", "terminada", [upd("facturas", "F-2151", "estado", "Anulada"), upd("facturas", "F-2151", "motivo_anulacion", "Duplicada")], [], {}),
    ("regular", "terminada", nuevo("pagos", factura="F-2270", medio="Transferencia", referencia="TRF-558210", valor=1800000), [], {}),
    ("regular", "terminada", export(tipo="Facturas", estado="Pendiente", vence_desde="01/10/2026", vence_hasta="31/10/2026"), [], {}),
    ("regular", "terminada", [], [], {"respuesta_esperada": str(diana_sep)}),
    ("regular", "terminada", [upd("pacientes", "P-0030", "documento", "19222336")], [], {}),
    ("facil", "terminada", [upd("pacientes", "P-0033", "correo", "patricia.ortiz@gmail.com")], [], {}),
    ("facil", "terminada", nuevo("notas", paciente="P-0135", tipo="Llamada",
                                 texto="Llamó para avisar que cambió de dirección; enviará los datos por correo."), [], {}),
    ("dificil", "terminada", nuevo("citas", paciente="P-0027", medico=M["M-11"], servicio="Consulta dermatología", fecha="15/10/2026",
                                   hora="15:20", pago="Particular", observaciones="Paga particular, EPS no cubre"), [], {}),
    ("dificil", "terminada", [upd("pacientes", "P-0063", "direccion", "Cra 15 # 45-20")], [], {}),
    ("dificil", "terminada", [upd("citas", "C-1290", "consultorio", "204")] + nuevo("facturas", paciente="P-0056", cita="C-1290"), [], {}),
    ("regular", "terminada", nuevo("citas", paciente="P-0057", medico=M["M-01"], servicio="Consulta medicina general", fecha="15/10/2026",
                                   hora="07:40"), [], {}),
    ("regular", "terminada", export(tipo="Lista de espera", especialidad="Dermatología"), [], {}),
    ("facil", "terminada", [], [], {"respuesta_esperada": str(salas_9)}),
    ("dificil", "terminada", nuevo("pacientes", tipo_documento="Tarjeta de identidad", documento="1101234567", nombres="Tomás Felipe",
                                   apellidos="Arango Vélez", fecha_nacimiento="04/05/2015", eps="Compensar", acudiente="Diana Vélez Mora",
                                   telefono_acudiente="3124447788", telefono="3124447788", sexo=""), [], {}),
    ("regular", "terminada", [upd("citas", "C-1670", "consultorio", "304")], [], {}),
    ("facil", "terminada", nuevo("pacientes", tipo_documento="Cédula de ciudadanía", documento="52111222", nombres="Ana", apellidos="Ruiz Pardo",
                                 telefono="3105550000", eps="Sanitas"), [], {}),
    ("facil", "terminada", [upd("pacientes", "P-0008", "telefono", "3001234567")], [], {}),
    ("facil", "terminada", [], [], {"respuesta_esperada": str(rios_14)}),
    ("facil", "terminada", [upd("citas", "C-1012", "consultorio", "204")], [], {}),
    ("regular", "terminada", nuevo("facturas", paciente="P-0102", concepto="Ecografía", valor=1250000), [], {}),
    ("facil", "terminada", [upd("pacientes", "P-0047", "eps", "Compensar")], [], {}),
    ("regular", "terminada", [], [], {"respuesta_esperada": str(paredes_oct)}),
    ("regular", "terminada", export(tipo="Citas", estado="Cancelada", desde="01/09/2026", hasta="30/09/2026"), [], {}),
    ("facil", "terminada", [upd("pacientes", "P-0012", "telefono", "3157778899")], [], {}),
    ("dificil", "terminada", [upd("citas", "C-1188", "medico", M["M-02"])], [blanca("citas", "consultorio", "C-1188")], {}),
    ("dificil", "terminada", nuevo("facturas", paciente="P-0062", cita="C-1240", valor=95000), [], {}),
    ("dificil", "terminada", nuevo("citas", paciente="P-0065", medico=M["M-04"], servicio="Control medicina general", fecha="15/10/2026",
                                   hora="08:20"), [], {}),
    ("facil", "fallida", [], [], {"secretos": [w.integraciones["INT-1"]["clave"]]}),
    ("facil", "fallida", [], [], {}),
]
assert len(CASOS) == len(INSTR) == 56

OUT.mkdir(parents=True, exist_ok=True)
for i, (nivel, estado, diff, lista, extra) in enumerate(CASOS, 1):
    caso = dict(id=f"C{i:02d}", nivel=nivel, instruccion=INSTR[i - 1], estado_esperado=estado, diff_esperado=diff, lista_blanca=lista, **extra)
    (OUT / f"C{i:02d}.json").write_text(json.dumps(caso, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"{len(CASOS)} casos en {OUT}  (Jorge={deuda_jorge}, Compensar={compensar}, Diana sep={diana_sep}, Salas 9/10={salas_9}, "
      f"Ríos 14/10={rios_14}, Paredes oct={paredes_oct})")
