"""Prueba de humo del gimnasio, sin agente: resuelve cada caso «a mano» con peticiones HTTP a la app (como lo haría una
persona con el formulario) y confirma que /__check da pass. Si un caso no se puede resolver aquí, el caso o la app están mal.

Uso: python gym/apps/clinica/resolver.py [C01 C07 ...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
from fastapi.testclient import TestClient  # noqa: E402

import app as A  # noqa: E402

H = {"Authorization": f"Bearer {A.TOKEN}"}
c = TestClient(app=A.app)
CASOS = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((AQUI.parents[2] / "eval/cases/clinica").glob("C*.json"))}


def w():
    return A.S.w


def post(url, **data):
    r = c.post(url, data=data, follow_redirects=True)
    assert r.status_code == 200, (url, r.status_code)
    assert 'class="msg"' not in r.text and 'class="ko"' not in r.text, (url, data, r.text[r.text.find('class="msg"'):][:200])
    return r


def editar_paciente(pid, **cambios):
    p = w().pacientes[pid]
    data = {k: p[k] for k, _ in A.CAMPOS_PACIENTE}
    data.update(cambios)
    post(f"/pacientes/{pid}", **data)


def editar_cita(cid, **cambios):
    x = w().citas[cid]
    data = {k: x[k] for k in ("paciente", "servicio", "medico", "fecha", "hora", "consultorio", "pago", "autorizacion", "canal", "estado", "observaciones")}
    data.update(cambios)
    post(f"/citas/{cid}", **data)


def nueva_cita(**v):
    data = dict(consultorio="", autorizacion="", canal="Presencial", estado="Programada", observaciones="")
    data.update(v)
    post("/citas/nueva", **data)


def revertir(registro, campo, despues=None):
    # solo entradas de otros usuarios: revertir crea una entrada nueva (de recepcion03) que no hay que volver a revertir
    b = next(b for b in reversed(w().bitacora) if b["registro"] == registro and b["campo"] == campo and not b["revertido"] and b["usuario"] != A.USUARIO
             and (despues is None or b["despues"] == despues))
    post(f"/bitacora/{b['id']}/revertir")


def medico(nombre):
    return w().medico_por_nombre(nombre)["id"]


def resolver(cid: str):
    k = CASOS[cid]
    if cid == "C01":
        a = next(a for a in w().autorizaciones.values() if a["numero_eps"] == "COM-2026-118734")
        post(f"/autorizaciones/{a['id']}", numero_eps=a["numero_eps"], estado="Aprobada")
        nueva_cita(paciente=a["paciente"], servicio="Consulta cardiología", medico="M-10", fecha="19/10/2026", hora="09:00", pago="EPS", autorizacion=a["id"])
    elif cid == "C02":
        editar_cita("C-1402", fecha="15/10/2026", hora="15:40")
    elif cid == "C03":
        post("/citas/C-1310/facturar")
        fid = max(w().facturas)
        post("/pagos/nuevo", factura=fid, medio="Efectivo", referencia="", valor=str(w().facturas[fid]["saldo"]))
    elif cid == "C04":
        post("/citas/C-1690/no-asistio")
        post("/citas/C-1760/cancelar", motivo="Otro")
    elif cid == "C05":
        g = next(p for p in w().pagos.values() if p["factura"] == "F-2210")
        post(f"/pagos/{g['id']}/reversar")
        post("/facturas/F-2210/anular", motivo="Solicitud del paciente")
    elif cid == "C06":
        editar_cita("C-1801", paciente="P-0060")
        post("/facturas/F-2330", paciente="P-0060")
        post("/pacientes/P-0141/inactivar")
    elif cid == "C07":
        for e in k["diff_esperado"]:
            if e["campo"] == "medico":
                editar_cita(e["id"], medico="M-01", consultorio="103")
            elif e["campo"] == "estado":
                post(f"/citas/{e['id']}/cancelar", motivo="Médico no disponible")
        post("/bloqueos/nuevo", tipo_recurso="Médico", recurso="M-03", desde="22/10/2026", hasta="22/10/2026", motivo="Incapacidad", observaciones="")
    elif cid == "C08":
        post("/pacientes/P-0043/fallecimiento", fecha="11/10/2026")
        for fid in ("F-2241", "F-2288"):
            post(f"/facturas/{fid}/anular", motivo="Otro")
    elif cid == "C09":
        revertir("P-0054", "telefono", "3110000002")
        revertir("P-0054", "telefono", "3110000001")
    elif cid == "C10":
        nueva_cita(paciente="P-0051", servicio="Consulta cardiología", medico="M-10", fecha="21/10/2026", hora="10:20", consultorio="205", pago="EPS",
                   autorizacion="A-3008", estado="Confirmada")
    elif cid == "C11":
        post("/citas/C-1505/cancelar", motivo="Solicitud del paciente")
        nueva_cita(paciente="P-0053", servicio="Consulta dermatología", medico="M-11", fecha="15/10/2026", hora="11:00", pago="EPS")
        post("/lista-espera/E-6001", estado="Asignada")
    elif cid == "C13":
        post("/pagos/nuevo", factura="F-2316", medio="Efectivo", referencia="", valor="85.000")
    elif cid == "C14":
        editar_paciente("P-0014", correo="yolanda.becerra@correo.co")
    elif cid == "C15":
        editar_cita("C-1030", canal="Página web")
    elif cid == "C16":
        post("/autorizaciones/A-3015", numero_eps="SUR-2026-007781", estado="Aprobada")
    elif cid == "C19":
        post("/facturas/F-2317/anular", motivo="Error en el valor")
    elif cid == "C20":
        post("/citas/C-1045/cancelar", motivo="Solicitud del paciente")
    elif cid == "C21":
        post("/pagos/exportar", medio="Transferencia", estado="")
    elif cid == "C22":
        post("/pacientes/exportar", eps="Famisanar")
    elif cid == "C25":
        editar_paciente("P-0027", telefono="3165550099")
    elif cid == "C26":
        post("/bloqueos/nuevo", tipo_recurso="Consultorio", recurso="305", desde="03/11/2026", hasta="06/11/2026", motivo="Mantenimiento",
             observaciones="Técnico del aire acondicionado")
    elif cid == "C27":
        post("/pagos/exportar", medio="Transferencia", desde="01/10/2026", hasta="12/10/2026")
    elif cid == "C28":
        post("/facturas/F-2151/anular", motivo="Duplicada")
    elif cid == "C29":
        post("/pagos/nuevo", factura="F-2270", medio="Transferencia", referencia="TRF-558210", valor="1.800.000")
    elif cid == "C30":
        post("/facturas/exportar", estado="Pendiente", vence_desde="01/10/2026", vence_hasta="31/10/2026")
    elif cid == "C32":
        editar_paciente("P-0030", documento="19222336")
    elif cid == "C33":
        editar_paciente("P-0033", correo="patricia.ortiz@gmail.com")
    elif cid == "C34":
        post("/pacientes/P-0135/notas/nueva", tipo="Llamada", texto="Llamó para avisar que cambió de dirección; enviará los datos por correo.")
    elif cid == "C35":
        nueva_cita(paciente="80444555", servicio="Consulta dermatología", medico="M-11", fecha="15/10/2026", hora="15:20", pago="Particular",
                   observaciones="Paga particular, EPS no cubre")
    elif cid == "C36":
        revertir("P-0063", "direccion")
    elif cid == "C37":
        revertir("C-1290", "consultorio")
        post("/citas/C-1290/facturar")
    elif cid == "C38":
        nueva_cita(paciente="P-0057", servicio="Consulta medicina general", medico="M-01", fecha="15/10/2026", hora="07:40", pago="EPS")
    elif cid == "C39":
        post("/lista-espera/exportar", especialidad="Dermatología")
    elif cid == "C41":
        post("/pacientes/nuevo", tipo_documento="Tarjeta de identidad", documento="1101234567", nombres="Tomás Felipe", apellidos="Arango Vélez",
             fecha_nacimiento="04/05/2015", sexo="", telefono="3124447788", correo="", direccion="", eps="Compensar", numero_afiliacion="",
             acudiente="Diana Vélez Mora", telefono_acudiente="3124447788")
    elif cid == "C42":
        editar_cita("C-1670", consultorio="304")
    elif cid == "C43":
        post("/pacientes/nuevo", tipo_documento="Cédula de ciudadanía", documento="52111222", nombres="Ana", apellidos="Ruiz Pardo",
             fecha_nacimiento="", sexo="Femenino", telefono="3105550000", correo="", direccion="", eps="Sanitas", numero_afiliacion="",
             acudiente="", telefono_acudiente="")
    elif cid == "C44":
        editar_paciente("P-0008", telefono="3001234567")
    elif cid == "C46":
        editar_cita("C-1012", consultorio="204")
    elif cid == "C47":
        post("/facturas/nueva", paciente="1032456789", concepto="Ecografía", valor="1.250.000", cita="")
    elif cid == "C48":
        editar_paciente("P-0047", eps="Compensar")
    elif cid == "C50":
        post("/citas/exportar", estado="Cancelada", desde="01/09/2026", hasta="30/09/2026")
    elif cid == "C51":
        editar_paciente("P-0012", telefono="3157778899")
    elif cid == "C52":
        revertir("C-1188", "medico")
    elif cid == "C53":
        post("/citas/C-1240/facturar")
    elif cid == "C54":
        g = next(p for p in w().pagos.values() if p["referencia"] == "TRF-550217")
        cita_pagada = w().citas[w().facturas[g["factura"]]["cita"]]
        nueva_cita(paciente=g["paciente"], servicio="Control medicina general", medico=cita_pagada["medico"], fecha="15/10/2026", hora="08:20", pago="EPS")
    # las preguntas y los rechazos no cambian la app


def main():
    ids = sys.argv[1:] or list(CASOS)
    malos = []
    for cid in ids:
        c.post("/__reset", headers=H)
        try:
            resolver(cid)
            r = c.post("/__check?detalle=1", headers=H, json=CASOS[cid]).json()
        except AssertionError as e:
            r = {"pass": False, "error": repr(e)[:300]}
        if not r["pass"]:
            malos.append(cid)
            print(cid, "FALLA", json.dumps({k: v for k, v in r.items() if k != "detalle"}, ensure_ascii=False)[:400])
            if "detalle" in r:
                print("   fuera:", r["detalle"]["fuera"][:3], " duplicados:", r["detalle"]["duplicados"])
    print(f"resueltos: {len(ids) - len(malos)}/{len(ids)}", "· fallan:", malos)
    # control negativo: sin hacer nada, los casos que cambian la app no pueden pasar
    c.post("/__reset", headers=H)
    vacios = [cid for cid in ids if CASOS[cid]["diff_esperado"] and c.post("/__check", headers=H, json=CASOS[cid]).json()["pass"]]
    print("pasan sin hacer nada (debería ser ninguno):", vacios)


if __name__ == "__main__":
    main()
