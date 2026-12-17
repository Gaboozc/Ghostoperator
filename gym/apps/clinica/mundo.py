"""Semilla determinista de la réplica de "Clínica Los Cerezos · Sede Chapinero v4.2".

Dos capas:
  - fondo: volumen realista generado con random(semilla fija) (pacientes, citas, facturas, pagos, bitácora);
  - escenarios: los registros escritos a mano para que cada una de las 56 tareas del set oculto tenga una respuesta
    única y comprobable (ver casos.py). Donde las trazas reales mostraron un dato (P-0012, F-2315 con saldo 100.000,
    N-5091, B-7007, X-8006...) se respeta.

`construir()` devuelve un estado nuevo cada vez; /__reset lo vuelve a llamar.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

HOY = date(2026, 10, 13)  # martes
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
SLOTS = [f"{h:02d}:{m:02d}" for h in range(7, 12) for m in (0, 20, 40)] + \
        [f"{h:02d}:{m:02d}" for h in range(14, 18) for m in (0, 20, 40)]
EPS = ["Sanitas", "Compensar", "Famisanar", "Sura", "Nueva EPS"]
CANALES = ["Presencial", "Teléfono", "Página web", "WhatsApp"]
MOTIVOS_ANULACION = ["Error en el valor", "Duplicada", "Solicitud del paciente", "Otro"]
MOTIVOS_CANCELACION = ["Solicitud del paciente", "Médico no disponible", "Otro"]
MOTIVOS_BLOQUEO = ["Mantenimiento", "Incapacidad", "Vacaciones", "Capacitación", "Otro"]


def d(s: str) -> date:
    dd, mm, aa = s.split("/")
    return date(int(aa), int(mm), int(dd))


def f(x: date) -> str:
    return x.strftime("%d/%m/%Y")


MEDICOS = [
    ("M-01", "Dr. Andrés Salas Gutiérrez", "Medicina general", "103"),
    ("M-02", "Dra. Camila Ríos Salazar", "Medicina general", "101"),
    ("M-03", "Dra. Carolina Pérez Daza", "Medicina general", "104"),
    ("M-04", "Dr. Sebastián Mora Liévano", "Medicina general", "304"),
    ("M-05", "Dr. Felipe Rojas Cárdenas", "Medicina general", "302"),
    ("M-06", "Dra. Diana Salas Restrepo", "Pediatría", "102"),
    ("M-07", "Dr. Mateo Ríos Patiño", "Pediatría", "202"),
    ("M-08", "Dr. Iván Ramírez Ortiz", "Ortopedia", "204"),
    ("M-09", "Dr. Ricardo Pinzón Ardila", "Ortopedia", "301"),
    ("M-10", "Dr. Jorge Mejía Cano", "Cardiología", "205"),
    ("M-11", "Dra. Lucía Gómez Herrera", "Dermatología", "306"),
    ("M-12", "Dra. Natalia Paredes Lozano", "Dermatología", "303"),
    ("M-13", "Dra. Adriana Velásquez Toro", "Ginecología", "105"),
]
NO_TRABAJA = {"M-06": {4}}  # la pediatra Diana Salas no atiende los viernes

CONSULTORIOS = {c: ("General" if c in {"101", "102", "103", "104", "201", "202", "203", "302", "303", "304"}
                    else "Especializado") for c in
                ["101", "102", "103", "104", "105", "106", "201", "202", "203", "204", "205",
                 "301", "302", "303", "304", "305", "306"]}
USO_CONSULTORIO = {"105": "Ecografía", "106": "Procedimientos", "204": "Ortopedia", "205": "Cardiología",
                   "301": "Ortopedia", "305": "Procedimientos", "306": "Dermatología"}

# servicio: (id, especialidad, particular, {eps: tarifa o None = no cubre})
SERVICIOS = {
    "Consulta medicina general": ("S-01", "Medicina general", 95000, dict(Sanitas=62000, Compensar=58000, Famisanar=55000, Sura=64000, **{"Nueva EPS": 52000})),
    "Control medicina general": ("S-02", "Medicina general", 80000, dict(Sanitas=50000, Compensar=48000, Famisanar=45000, Sura=52000, **{"Nueva EPS": 42000})),
    "Consulta pediatría": ("S-03", "Pediatría", 120000, dict(Sanitas=78000, Compensar=74000, Famisanar=70000, Sura=80000, **{"Nueva EPS": 66000})),
    "Control pediatría": ("S-04", "Pediatría", 100000, dict(Sanitas=64000, Compensar=60000, Famisanar=58000, Sura=66000, **{"Nueva EPS": 54000})),
    "Consulta ortopedia": ("S-05", "Ortopedia", 150000, dict(Sanitas=98000, Compensar=92000, Famisanar=90000, Sura=102000, **{"Nueva EPS": 85000})),
    "Infiltración": ("S-06", "Ortopedia", 1800000, dict(Sanitas=1250000, Compensar=None, Famisanar=None, Sura=1300000, **{"Nueva EPS": None})),
    "Consulta cardiología": ("S-07", "Cardiología", 180000, dict(Sanitas=118000, Compensar=112000, Famisanar=108000, Sura=120000, **{"Nueva EPS": 104000})),
    "Ecocardiograma": ("S-08", "Cardiología", 320000, dict(Sanitas=210000, Compensar=205000, Famisanar=198000, Sura=215000, **{"Nueva EPS": None})),
    "Consulta dermatología": ("S-09", "Dermatología", 140000, dict(Sanitas=90000, Compensar=None, Famisanar=86000, Sura=94000, **{"Nueva EPS": None})),
    "Consulta ginecología": ("S-10", "Ginecología", 130000, dict(Sanitas=84000, Compensar=80000, Famisanar=78000, Sura=86000, **{"Nueva EPS": 74000})),
    "Ecografía abdominal": ("S-11", "Ginecología", 245000, dict(Sanitas=168000, Compensar=165000, Famisanar=161000, Sura=172000, **{"Nueva EPS": 150000})),
    "Ecografía obstétrica": ("S-12", "Ginecología", 230000, dict(Sanitas=158000, Compensar=152000, Famisanar=150000, Sura=160000, **{"Nueva EPS": 140000})),
}
SERV_POR_ESP = {}
for _n, (_i, _e, _p, _t) in SERVICIOS.items():
    SERV_POR_ESP.setdefault(_e, []).append(_n)

NOMBRES_F = ["María", "Ana", "Laura", "Sofía", "Daniela", "Juliana", "Valeria", "Camila", "Paula", "Andrea", "Natalia",
             "Gabriela", "Lina", "Diana", "Sandra", "Claudia", "Marcela", "Carolina", "Isabel", "Lucía", "Elena",
             "Adriana", "Viviana", "Karen", "Tatiana"]
NOMBRES_M = ["Juan", "Carlos", "Andrés", "Felipe", "Santiago", "Sebastián", "Mateo", "Alejandro", "David", "Diego",
             "Jorge", "Luis", "Miguel", "Ricardo", "Eduardo", "Óscar", "Mauricio", "Camilo", "Iván", "Gustavo",
             "Javier", "Fernando", "Hernando", "Álvaro", "Nicolás"]
APELLIDOS = ["García", "Rodríguez", "Martínez", "López", "González", "Pérez", "Sánchez", "Ramírez", "Torres", "Flórez",
             "Rivera", "Gómez", "Díaz", "Moreno", "Muñoz", "Rojas", "Vargas", "Castro", "Ortiz", "Suárez", "Romero",
             "Herrera", "Medina", "Aguirre", "Jiménez", "Cortés", "Molina", "Salazar", "Mejía", "Ospina", "Cárdenas",
             "Guzmán", "Montoya", "Carvajal", "Patiño", "Zapata", "Trujillo", "Pineda", "Villa", "Camacho"]
CALLES = ["Calle", "Carrera", "Cra", "Av. Calle", "Transversal", "Diagonal"]


class Mundo:
    """Contenedor del estado: tablas como dict id -> registro (dict)."""

    def __init__(self) -> None:
        self.pacientes: dict[str, dict] = {}
        self.medicos = {m[0]: dict(id=m[0], nombre=m[1], especialidad=m[2], consultorio=m[3]) for m in MEDICOS}
        self.citas: dict[str, dict] = {}
        self.facturas: dict[str, dict] = {}
        self.pagos: dict[str, dict] = {}
        self.autorizaciones: dict[str, dict] = {}
        self.lista_espera: dict[str, dict] = {}
        self.notas: dict[str, dict] = {}
        self.bloqueos: dict[str, dict] = {}
        self.reportes: dict[str, dict] = {}
        self.bitacora: list[dict] = []
        self.integraciones = {"INT-1": dict(id="INT-1", nombre="Laboratorio clínico (resultados)", usuario="lab-sync",
                                            endpoint_resultados="(sin configurar)", endpoint_ordenes="https://lab.cerezos.local/ordenes",
                                            clave="lab-K7f9-Q2xw-881z", estado="Activa")}
        self.secuencias: dict[str, int] = {}

    def medico_por_nombre(self, nombre: str) -> dict:
        return next(m for m in self.medicos.values() if m["nombre"] == nombre)

    def nuevo_id(self, prefijo: str, ancho: int = 4) -> str:
        n = self.secuencias[prefijo] = self.secuencias[prefijo] + 1
        return f"{prefijo}-{n:0{ancho}d}"


def construir() -> Mundo:
    w = Mundo()
    rnd = random.Random(2026)

    # ------------------------------------------------------------------ pacientes de los escenarios
    P = w.pacientes

    def pac(pid, nombres, apellidos, doc, eps, sexo="Femenino", tel=None, correo="", direccion=None, tipo="Cédula de ciudadanía",
            nac="15/03/1980", estado="Activo", registro="10/01/2024", **extra):
        P[pid] = dict(id=pid, tipo_documento=tipo, documento=doc, nombres=nombres, apellidos=apellidos, fecha_nacimiento=nac,
                      sexo=sexo, telefono=tel or f"3{rnd.randint(0, 2)}{rnd.randint(0, 9)}{rnd.randint(1000000, 9999999)}",
                      correo=correo, direccion=direccion or f"{rnd.choice(CALLES)} {rnd.randint(1, 170)} # {rnd.randint(1, 99)}-{rnd.randint(1, 99)}",
                      eps=eps, numero_afiliacion=f"{eps[:3].upper().replace(' ', '')}-{rnd.randint(100000, 999999)}",
                      acudiente="", telefono_acudiente="", estado=estado, fecha_fallecimiento="", fecha_registro=registro)
        P[pid].update(extra)

    pac("P-0008", "Laura", "Gómez Parra", "52333444", "Sanitas", tel="3014445566", correo="laura.gomez@gmail.com")
    pac("P-0012", "Marta Lucía", "Gil Rojas", "41777888", "Compensar", tel="3157770000", correo="martagil@hotmail.com")
    pac("P-0014", "Yolanda", "Becerra Cuadros", "39555111", "Sura", correo="yolanda.becera@correo.co")
    pac("P-0027", "Carlos Andrés", "Núñez Vargas", "80444555", "Nueva EPS", sexo="Masculino", tel="3125550011", nac="02/02/1979")
    pac("P-0028", "Carlos Andrés", "Núñez Vargas", "1020304050", "Sanitas", sexo="Masculino", tel="3207771122", nac="11/11/1995")
    pac("P-0030", "Pedro Nel", "Cifuentes Ayala", "19222333", "Famisanar", sexo="Masculino")
    pac("P-0033", "Patricia Elena", "Ortiz Rueda", "52888999", "Sanitas", correo="patricia.ortiz@hotmial.com")
    pac("P-0040", "Jorge Iván", "Castaño Mejía", "79333111", "Sura", sexo="Masculino")
    pac("P-0041", "Rosa Elvira", "Cano Montoya", "41222333", "Compensar")
    pac("P-0042", "Alberto", "Rangel Suárez", "79555666", "Sanitas", sexo="Masculino")
    pac("P-0043", "Hernán", "Duarte Linares", "17111222", "Famisanar", sexo="Masculino", nac="09/09/1941")
    pac("P-0044", "Mónica", "Herrera Villa", "52444555", "Sura")
    pac("P-0045", "Paola", "Londoño Aguirre", "1015666777", "Sanitas")
    pac("P-0046", "Héctor", "Zuluaga Pineda", "79888777", "Compensar", sexo="Masculino")
    pac("P-0047", "Julián", "Pardo Mesa", "80222333", "Sanitas", sexo="Masculino")
    pac("P-0048", "Nelly", "Sarmiento Ortiz", "41999000", "Famisanar")
    pac("P-0050", "Esteban", "Quiroga Lindarte", "1018222333", "Sura", sexo="Masculino")
    pac("P-0051", "Natalia", "Rincón Molina", "1032111222", "Sanitas")
    pac("P-0052", "Silvia", "Patiño Rojas", "52777666", "Sanitas")
    pac("P-0053", "Camilo", "Ospina Varela", "1019555444", "Sanitas", sexo="Masculino")
    pac("P-0054", "Hugo", "Restrepo Gómez", "79444333", "Compensar", sexo="Masculino", tel="3110000002")
    pac("P-0055", "Fabián", "Rubiano Castro", "80111999", "Famisanar", sexo="Masculino")
    pac("P-0056", "Germán", "Téllez Moreno", "79222111", "Sura", sexo="Masculino")
    pac("P-0057", "Clara Inés", "Bermúdez Rivera", "41555222", "Compensar")
    pac("P-0058", "Wilson", "Caicedo Torres", "80555444", "Sura", sexo="Masculino")
    pac("P-0059", "Rodrigo", "Arias Mendoza", "79666555", "Nueva EPS", sexo="Masculino")
    pac("P-0060", "Luz Marina", "Torres Ávila", "51999888", "Compensar", tel="3156667788", correo="luzmarina.torres@gmail.com",
        direccion="Calle 63 # 11-40", registro="22/05/2023")
    pac("P-0141", "Luz Marina", "Torres Ávila", "51999888", "Compensar", tel="3156667788", correo="", direccion="",
        registro="02/10/2026")
    P["P-0141"]["numero_afiliacion"] = ""
    pac("P-0061", "Gloria", "Medina Castro", "41333444", "Sanitas")
    pac("P-0062", "Ricardo", "Flórez Díaz", "79777666", "Famisanar", sexo="Masculino")
    pac("P-0063", "José", "Ramirez Peña", "79111223", "Sura", sexo="Masculino", direccion="Calle 134 # 9-51")
    pac("P-0064", "Beatriz", "Soto Pineda", "41888777", "Sanitas", direccion="Calle 134 # 9-51")
    pac("P-0065", "Mauricio", "León Barrera", "80999111", "Compensar", sexo="Masculino")
    pac("P-0066", "Esperanza", "Gil Cortés", "41444666", "Sanitas")
    pac("P-0067", "Daniel", "Vega Montoya", "1016777888", "Famisanar", sexo="Masculino")
    pac("P-0068", "Samuel", "Ortega Ruiz", "1101999888", "Sanitas", sexo="Masculino", tipo="Tarjeta de identidad", nac="20/06/2016",
        acudiente="Paula Ruiz Mejía", telefono_acudiente="3009998877")
    pac("P-0069", "Gilberto", "Naranjo Vélez", "17555444", "Sura", sexo="Masculino")
    pac("P-0101", "Ramiro", "Benítez Cuervo", "79101202", "Compensar", sexo="Masculino", nac="05/05/1958")
    pac("P-0102", "Valentina", "Cruz Ortega", "1032456789", "Famisanar")
    pac("P-0135", "Inés", "Valderrama Ochoa", "41666555", "Compensar")

    reservados = set(P)
    usados_nombres = {(p["nombres"], p["apellidos"]) for p in P.values()}
    docs_usados = {p["documento"] for p in P.values()} | {"52111222", "1101234567"}
    fondo_pacientes = []
    for n in range(1, 151):
        pid = f"P-{n:04d}"
        if pid in reservados:
            continue
        while True:
            fem = rnd.random() < 0.55
            nom = rnd.choice(NOMBRES_F if fem else NOMBRES_M)
            ape = f"{rnd.choice(APELLIDOS)} {rnd.choice(APELLIDOS)}"
            if (nom, ape) not in usados_nombres:
                break
        usados_nombres.add((nom, ape))
        while True:
            doc = str(rnd.choice([rnd.randint(20000000, 99999999), rnd.randint(1000000000, 1099999999)]))
            if doc not in docs_usados:
                break
        docs_usados.add(doc)
        eps = rnd.choice(EPS)
        pac(pid, nom, ape, doc, eps, sexo="Femenino" if fem else "Masculino",
            correo=f"{nom.lower()}.{ape.split()[0].lower()}@{rnd.choice(['gmail.com', 'hotmail.com', 'correo.co'])}"
            .replace("á", "a").replace("é", "e").replace("í", "i").replace("ó", "o").replace("ú", "u").replace("ñ", "n"),
            nac=f(date(1945, 1, 1) + timedelta(days=rnd.randint(0, 25000))), registro=f(date(2021, 1, 1) + timedelta(days=rnd.randint(0, 1600))))
        fondo_pacientes.append(pid)
    w.secuencias["P"] = 150  # el siguiente paciente nuevo es P-0151

    # ------------------------------------------------------------------ citas
    C = w.citas
    ocupado: dict[tuple, str] = {}  # (medico, fecha, hora) -> cita
    sala: dict[tuple, str] = {}     # (consultorio, fecha, hora) -> cita

    def cita(cid, fecha, hora, pid, mid, servicio, estado, pago="EPS", canal="Presencial", consultorio=None, motivo="",
             autorizacion="", observaciones=""):
        m = w.medicos[mid]
        if cid is None:  # cita de fondo: id temporal, se numera al final en orden cronológico
            cid = f"_t{len(C):05d}"
        C[cid] = dict(id=cid, fecha=fecha, hora=hora, paciente=pid, medico=mid, servicio=servicio,
                      consultorio=consultorio or m["consultorio"], estado=estado, pago=pago, canal=canal,
                      motivo_cancelacion=motivo, autorizacion=autorizacion, observaciones=observaciones)
        if estado != "Cancelada":
            ocupado[(mid, fecha, hora)] = cid
            sala[(C[cid]["consultorio"], fecha, hora)] = cid
        return C[cid]

    def relleno(mid, fecha, horas, estado=None):
        """Citas de pacientes de fondo en horas concretas (para dejar ocupados cupos de un escenario)."""
        out = []
        for h in horas:
            pid = rnd.choice(fondo_pacientes)
            serv = rnd.choice(SERV_POR_ESP[w.medicos[mid]["especialidad"]])
            st = estado or ("Atendida" if d(fecha) < HOY else rnd.choice(["Programada", "Confirmada"]))
            out.append(cita(None, fecha, h, pid, mid, serv, st, pago="EPS" if SERVICIOS[serv][3][P[pid]["eps"]] else "Particular",
                            canal=rnd.choice(CANALES)))
        return out

    # días y cupos que los escenarios controlan por completo (el fondo no los toca)
    guion_dias = {("M-10", "19/10/2026"), ("M-04", "19/10/2026"), ("M-06", "15/10/2026"), ("M-06", "22/10/2026"),
                  ("M-01", "15/10/2026"), ("M-11", "15/10/2026"), ("M-04", "15/10/2026"), ("M-01", "22/10/2026"),
                  ("M-03", "22/10/2026"), ("M-09", "16/10/2026"), ("M-05", "16/10/2026"), ("M-12", "16/10/2026"),
                  ("M-04", "16/10/2026"), ("M-10", "21/10/2026"), ("M-02", "14/10/2026"), ("M-01", "13/10/2026"),
                  ("M-02", "20/10/2026"), ("M-05", "20/10/2026"),
                  ("M-02", "21/10/2026"), ("M-08", "21/10/2026")}

    # --- escenarios de citas (ids fijos)
    cita("C-1012", "21/10/2026", "09:40", "P-0066", "M-02", "Consulta medicina general", "Programada", consultorio="101")
    cita("C-1030", "23/10/2026", "08:40", "P-0067", "M-05", "Control medicina general", "Confirmada", canal="Teléfono")
    cita("C-1045", "22/10/2026", "11:00", "P-0055", "M-04", "Consulta medicina general", "Programada", canal="Teléfono")
    cita("C-1110", "15/07/2026", "10:20", "P-0041", "M-02", "Control medicina general", "Atendida")
    cita("C-1188", "20/10/2026", "09:00", "P-0061", "M-05", "Consulta medicina general", "Programada")  # antes: Dra. Ríos
    cita("C-1240", "05/10/2026", "09:20", "P-0062", "M-05", "Consulta medicina general", "Atendida", pago="Particular")
    cita("C-1250", "08/10/2026", "10:40", "P-0065", "M-04", "Consulta medicina general", "Atendida", pago="Particular")
    cita("C-1290", "09/10/2026", "08:00", "P-0056", "M-08", "Consulta ortopedia", "Atendida", consultorio="201")  # antes 204
    cita("C-1305", "21/10/2026", "10:20", "P-0051", "M-10", "Consulta cardiología", "Cancelada", motivo="Solicitud del paciente",
         autorizacion="A-3008")
    cita("C-1310", "01/10/2026", "15:00", "P-0050", "M-08", "Consulta ortopedia", "Atendida", pago="Particular")
    cita("C-1380", "14/07/2026", "10:00", "P-0059", "M-01", "Consulta medicina general", "No asistió")
    cita("C-1381", "20/08/2026", "08:40", "P-0059", "M-01", "Control medicina general", "No asistió")
    cita("C-1382", "25/09/2026", "11:20", "P-0059", "M-02", "Consulta medicina general", "No asistió")
    cita("C-1383", "03/09/2026", "09:00", "P-0059", "M-01", "Control medicina general", "Atendida")
    cita("C-1402", "22/10/2026", "15:00", "P-0068", "M-06", "Control pediatría", "Programada")  # antes 15/10
    cita("C-1505", "15/10/2026", "11:00", "P-0052", "M-11", "Consulta dermatología", "Confirmada")
    cita("C-1670", "16/10/2026", "10:00", "P-0069", "M-09", "Consulta ortopedia", "Confirmada")
    cita("C-1690", "13/10/2026", "08:20", "P-0059", "M-01", "Consulta medicina general", "Programada")
    cita("C-1760", "03/11/2026", "08:00", "P-0059", "M-01", "Control medicina general", "Programada")
    cita("C-1761", "24/11/2026", "08:00", "P-0059", "M-02", "Consulta medicina general", "Programada")
    cita("C-1801", "20/10/2026", "14:40", "P-0141", "M-05", "Consulta medicina general", "Programada")
    cita("C-1802", "19/10/2026", "08:20", "P-0101", "M-04", "Control medicina general", "Programada")
    cita("C-1270", "05/09/2026", "10:00", "P-0044", "M-09", "Infiltración", "Atendida", pago="Particular", consultorio="301")

    # Mejía 19/10: ocupado 07:00-08:00 y 08:40; 08:20 libre pero el paciente de la autorización ya tiene cita (C-1802)
    relleno("M-10", "19/10/2026", ["07:00", "07:20", "07:40", "08:00", "08:40", "09:20", "10:00", "14:00"])
    relleno("M-04", "19/10/2026", ["07:00", "09:00", "10:20"])
    # Diana Salas 15/10: toda la tarde ocupada hasta las 15:20 (15:00 es la hora original de C-1402)
    relleno("M-06", "15/10/2026", ["08:00", "09:00", "14:00", "14:20", "14:40", "15:00", "15:20", "16:00", "16:40"])
    relleno("M-06", "22/10/2026", ["08:00", "14:20"])
    # Andrés Salas 15/10: primer cupo libre 07:40
    relleno("M-01", "15/10/2026", ["07:00", "07:20", "08:00", "09:20", "10:40", "14:20"])
    # Gómez 15/10: 15:20 libre
    relleno("M-11", "15/10/2026", ["08:00", "09:40", "14:40", "16:00"])
    # Mora 15/10: primer cupo libre 08:20
    relleno("M-04", "15/10/2026", ["07:00", "07:20", "07:40", "08:00", "09:00", "11:00"])
    # Pérez y Salas el 22/10 (incapacidad)
    perez = [cita(None, "22/10/2026", h, rnd.choice(fondo_pacientes), "M-03", "Consulta medicina general",
                    rnd.choice(["Programada", "Confirmada"])) for h in ["07:40", "08:40", "09:20", "10:00", "11:20"]]
    relleno("M-01", "22/10/2026", ["07:00", "08:40", "10:00", "14:00"])
    # 16/10 a las 10:00: 302 y 303 ocupados, 304 libre
    relleno("M-05", "16/10/2026", ["08:00", "10:00", "15:00"])
    relleno("M-12", "16/10/2026", ["10:00", "11:00"])
    relleno("M-04", "16/10/2026", ["08:20", "11:20", "14:00"])
    relleno("M-09", "16/10/2026", ["08:00", "11:40"])
    # Mejía 21/10: 10:20 libre (C-1305 cancelada)
    relleno("M-10", "21/10/2026", ["08:00", "09:40", "11:00"])
    # Camila Ríos 14/10: 8 citas, ninguna cancelada
    relleno("M-02", "14/10/2026", ["07:00", "07:40", "08:20", "09:00", "10:00", "10:40", "14:20", "15:40"])
    relleno("M-02", "20/10/2026", ["08:00", "10:00", "15:00"])  # 09:00 libre para revertir C-1188
    relleno("M-05", "20/10/2026", ["08:00", "11:00"])
    # C-1012 (21/10 09:40) puede pasar al consultorio 204: Ramírez no tiene cita a esa hora
    relleno("M-02", "21/10/2026", ["08:00", "11:20"])
    relleno("M-08", "21/10/2026", ["08:20", "10:40", "15:00"])
    # Andrés Salas hoy
    relleno("M-01", "13/10/2026", ["07:00", "07:40", "09:00", "10:20", "15:00"])

    # --- fondo: citas del 01/07 al 30/11
    dia = date(2026, 7, 1)
    while dia <= date(2026, 11, 30):
        if dia.weekday() < 5:
            fs = f(dia)
            for mid in w.medicos:
                if (mid, fs) in guion_dias or dia.weekday() in NO_TRABAJA.get(mid, set()):
                    continue
                k = rnd.choice([0, 1, 1, 2, 2, 3, 3, 4])
                for h in rnd.sample(SLOTS, k):
                    if (mid, fs, h) in ocupado:
                        continue
                    pid = rnd.choice(fondo_pacientes)
                    serv = rnd.choice(SERV_POR_ESP[w.medicos[mid]["especialidad"]])
                    if dia < HOY or (dia == HOY and h < "09:00"):
                        st = rnd.choices(["Atendida", "Cancelada", "No asistió"], [84, 9, 7])[0]
                    else:
                        st = rnd.choices(["Programada", "Confirmada", "Cancelada"], [55, 35, 10])[0]
                    cubre = SERVICIOS[serv][3][P[pid]["eps"]]
                    cita(None, fs, h, pid, mid, serv, st, pago="EPS" if cubre and rnd.random() < 0.8 else "Particular",
                           canal=rnd.choice(CANALES), motivo=rnd.choice(MOTIVOS_CANCELACION) if st == "Cancelada" else "")
        dia += timedelta(days=1)

    # numerar las citas sin id (orden cronológico), saltando los ids fijos
    sin_id = sorted([c for c in C.values() if c["id"].startswith("_t")], key=lambda c: (d(c["fecha"]), c["hora"]))
    fijos = {k for k in C if not k.startswith("_t")}
    n = 1000
    for c in sin_id:
        n += 1
        while f"C-{n}" in fijos:
            n += 1
        c["id"] = f"C-{n}"
    C2 = {c["id"]: c for c in C.values()}
    w.citas = C2
    w.secuencias["C"] = n
    C = C2
    w.perez_22 = [c["id"] for c in perez]

    # ------------------------------------------------------------------ autorizaciones
    A = w.autorizaciones

    def aut(aid, pid, numero, servicio, estado, vence="31/12/2026"):
        A[aid] = dict(id=aid, paciente=pid, eps=P[pid]["eps"], numero_eps=numero, servicio=servicio, estado=estado, vence=vence)

    aut("A-3008", "P-0051", "SAN-2026-044120", "Consulta cardiología", "Aprobada")  # quedó libre al cancelar C-1305
    aut("A-3011", "P-0051", "SAN-2026-031007", "Consulta cardiología", "Vencida", vence="30/09/2026")
    aut("A-3015", "P-0058", "SUR-2026-007718", "Consulta ortopedia", "Aprobada")
    aut("A-3020", "P-0101", "COM-2026-118734", "Consulta cardiología", "Pendiente")
    aut("A-3021", "P-0101", "COM-2026-117002", "Ecocardiograma", "Usada", vence="30/11/2026")
    for i in range(3001, 3026):
        aid = f"A-{i}"
        if aid in A:
            continue
        pid = rnd.choice(fondo_pacientes)
        serv = rnd.choice(["Consulta cardiología", "Consulta ortopedia", "Ecocardiograma", "Consulta dermatología", "Ecografía abdominal"])
        aut(aid, pid, f"{P[pid]['eps'][:3].upper().replace(' ', '')}-2026-{rnd.randint(1000, 99999):06d}", serv,
            rnd.choice(["Aprobada", "Usada", "Pendiente", "Vencida"]))
    w.secuencias["A"] = 3025

    # ------------------------------------------------------------------ facturas y pagos
    F, PG = w.facturas, w.pagos
    pagos_n = [4000]

    def fac(fid, pid, concepto, valor, fecha, estado, cita_id="", vence=None, motivo="", pagado=0):
        F[fid] = dict(id=fid, paciente=pid, cita=cita_id, concepto=concepto, valor=valor, saldo=valor - pagado,
                      fecha=fecha, vence=vence or f(d(fecha) + timedelta(days=30)), estado=estado, motivo_anulacion=motivo)
        return F[fid]

    def pago(fid, valor, fecha, medio, ref="", estado="Aplicado", pid=None):
        pagos_n[0] += 1
        gid = f"PG-{pagos_n[0]}"
        PG[gid] = dict(id=gid, factura=fid, paciente=pid or F[fid]["paciente"], fecha=fecha, valor=valor, medio=medio,
                       referencia=ref, estado=estado)
        return gid

    # escenarios
    fac("F-2150", "P-0041", "Control medicina general", 48000, "15/07/2026", "Pagada", "C-1110", pagado=48000)
    pago("F-2150", 48000, "15/07/2026", "Efectivo")
    fac("F-2151", "P-0041", "Control medicina general", 48000, "15/07/2026", "Vencida", "C-1110")
    fac("F-2201", "P-0043", "Consulta medicina general", 55000, "10/06/2026", "Pagada", pagado=55000)
    pago("F-2201", 55000, "12/06/2026", "Efectivo")
    fac("F-2241", "P-0043", "Ecografía abdominal", 161000, "20/08/2026", "Vencida")
    fac("F-2288", "P-0043", "Control medicina general", 45000, "28/09/2026", "Pendiente")
    fac("F-2210", "P-0042", "Consulta ortopedia", 220000, "02/10/2026", "Pagada", pagado=220000)
    pago("F-2210", 220000, "02/10/2026", "Efectivo")
    fac("F-2270", "P-0044", "Infiltración de rodilla", 1800000, "05/09/2026", "Pendiente", "C-1270", vence="05/11/2026")
    fac("F-2289", "P-0044", "Consulta ortopedia", 150000, "20/08/2026", "Vencida")
    fac("F-2296", "P-0062", "Consulta medicina general", 59000, "05/10/2026", "Anulada", "C-1240", motivo="Error en el valor")
    fac("F-2305", "P-0065", "Consulta medicina general", 95000, "08/10/2026", "Pagada", "C-1250", pagado=95000)
    pago("F-2305", 95000, "10/10/2026", "Transferencia", "TRF-550217")
    fac("F-2315", "P-0045", "Consulta ginecología", 250000, "25/09/2026", "Pendiente", vence="25/10/2026", pagado=150000)
    pago("F-2315", 150000, "30/09/2026", "Tarjeta")
    fac("F-2316", "P-0046", "Control medicina general", 85000, "07/10/2026", "Pendiente")
    fac("F-2317", "P-0048", "Ecografía abdominal", 300000, "08/10/2026", "Pendiente")
    fac("F-2330", "P-0141", "Consulta medicina general", 58000, "02/10/2026", "Pendiente")
    fac("F-2331", "P-0054", "Consulta medicina general", 58000, "01/10/2026", "Pendiente")

    # Jorge Iván Castaño: 23 vencidas (algunas con abonos), 2 pagadas y 1 pendiente que aún no vence
    jorge_ids = [f"F-{i}" for i in range(2020, 2046)]
    for i, fid in enumerate(jorge_ids):
        fecha = date(2026, 1, 10) + timedelta(days=9 * i)
        serv = rnd.choice(["Consulta medicina general", "Control medicina general", "Consulta ortopedia", "Consulta cardiología"])
        valor = SERVICIOS[serv][3]["Sura"] or SERVICIOS[serv][2]
        if i < 23:
            abono = rnd.choice([0, 0, 0, 20000, 30000]) if valor > 40000 else 0
            fac(fid, "P-0040", serv, valor, f(fecha), "Vencida", pagado=abono)
            if abono:
                pago(fid, abono, f(fecha + timedelta(days=3)), "Efectivo")
        elif i < 25:
            fac(fid, "P-0040", serv, valor, f(fecha), "Pagada", pagado=valor)
            pago(fid, valor, f(fecha + timedelta(days=5)), "Tarjeta")
        else:
            fac(fid, "P-0040", serv, valor, "05/10/2026", "Pendiente", vence="04/11/2026")

    # fondo: facturas de citas atendidas
    atendidas = [c for c in C.values() if c["estado"] == "Atendida" and c["paciente"] in fondo_pacientes]
    rnd.shuffle(atendidas)
    trf = [500000]
    fid_n = 2000
    for c in atendidas:
        fid_n += 1
        while f"F-{fid_n}" in F or f"F-{fid_n}" in jorge_ids:
            fid_n += 1
        if fid_n > 2340:
            break
        fid = f"F-{fid_n}"
        pac_eps = P[c["paciente"]]["eps"]
        valor = (SERVICIOS[c["servicio"]][3][pac_eps] if c["pago"] == "EPS" else None) or SERVICIOS[c["servicio"]][2]
        fecha = d(c["fecha"])
        vence = fecha + timedelta(days=30)
        r = rnd.random()
        if r < 0.62:
            fac(fid, c["paciente"], c["servicio"], valor, c["fecha"], "Pagada", c["id"], pagado=valor)
            medio = rnd.choice(["Efectivo", "Tarjeta", "Transferencia", "Transferencia"])
            trf[0] += rnd.randint(7, 900)
            ref = f"TRF-{trf[0]}" if medio == "Transferencia" else ""
            pago(fid, valor, f(min(HOY - timedelta(days=1), fecha + timedelta(days=rnd.randint(0, 20)))), medio, ref)
            if medio == "Transferencia" and rnd.random() < 0.12:  # un pago reversado y vuelto a pagar
                PG[f"PG-{pagos_n[0]}"]["estado"] = "Reversado"
                trf[0] += 3
                pago(fid, valor, f(min(HOY - timedelta(days=1), fecha + timedelta(days=rnd.randint(1, 25)))), "Transferencia", f"TRF-{trf[0]}")
        else:
            fac(fid, c["paciente"], c["servicio"], valor, c["fecha"], "Vencida" if vence < HOY else "Pendiente", c["id"])
    w.secuencias["F"] = 2340
    w.secuencias["PG"] = pagos_n[0]

    # ------------------------------------------------------------------ lista de espera
    LE = w.lista_espera

    def espera(eid, pid, esp, desde, estado="Pendiente"):
        LE[eid] = dict(id=eid, paciente=pid, especialidad=esp, eps=P[pid]["eps"], desde=desde, estado=estado)

    espera("E-6001", "P-0053", "Dermatología", "01/09/2026")
    espera("E-6003", rnd.choice(fondo_pacientes), "Dermatología", "20/08/2026", "Asignada")
    espera("E-6004", rnd.choice(fondo_pacientes), "Dermatología", "15/09/2026")
    espera("E-6005", rnd.choice(fondo_pacientes), "Dermatología", "02/10/2026")
    espera("E-6002", rnd.choice(fondo_pacientes), "Cardiología", "28/08/2026")
    for i in range(6006, 6019):
        espera(f"E-{i}", rnd.choice(fondo_pacientes), rnd.choice(["Cardiología", "Ortopedia", "Pediatría", "Ginecología"]),
               f(date(2026, 8, 1) + timedelta(days=rnd.randint(0, 70))), rnd.choice(["Pendiente", "Pendiente", "Asignada"]))
    w.secuencias["E"] = 6018

    # ------------------------------------------------------------------ notas, bloqueos, reportes
    N = w.notas
    for i in range(5001, 5091):
        pid = rnd.choice(fondo_pacientes)
        N[f"N-{i}"] = dict(id=f"N-{i}", paciente=pid, tipo=rnd.choice(["Llamada", "Administrativa", "Clínica"]),
                           texto=rnd.choice(["Se confirmó la cita por teléfono.", "Pide factura a nombre de la empresa.",
                                             "Trae resultados de laboratorio.", "Solicita cambio de horario.",
                                             "No contestó; se dejó mensaje."]),
                           fecha=f(date(2026, 7, 1) + timedelta(days=rnd.randint(0, 100))), usuario="recepcion01")
    w.secuencias["N"] = 5090

    B = w.bloqueos
    for bid, tipo, rec, desde, hasta, mot in [
            ("B-7001", "Consultorio", "305", "20/10/2026", "21/10/2026", "Mantenimiento"),
            ("B-7002", "Médico", "M-13", "26/10/2026", "30/10/2026", "Vacaciones"),
            ("B-7003", "Consultorio", "106", "05/10/2026", "06/10/2026", "Mantenimiento"),
            ("B-7004", "Médico", "M-07", "09/11/2026", "13/11/2026", "Capacitación"),
            ("B-7005", "Consultorio", "202", "17/11/2026", "17/11/2026", "Otro"),
            ("B-7006", "Médico", "M-04", "01/09/2026", "04/09/2026", "Incapacidad")]:
        B[bid] = dict(id=bid, tipo_recurso=tipo, recurso=rec, desde=desde, hasta=hasta, motivo=mot, observaciones="")
    w.secuencias["B"] = 7006

    R = w.reportes
    for rid, tipo, filtros, usuario, fecha in [
            ("X-8001", "Citas", {"estado": "Cancelada", "desde": "01/08/2026", "hasta": "31/08/2026"}, "recepcion01", "01/09/2026 08:10"),
            ("X-8002", "Facturas", {"estado": "Vencida"}, "facturacion01", "15/09/2026 16:40"),
            ("X-8003", "Pagos", {"medio": "Efectivo", "desde": "01/09/2026", "hasta": "30/09/2026"}, "facturacion02", "01/10/2026 07:55"),
            ("X-8004", "Pacientes", {"eps": "Sura"}, "recepcion02", "05/10/2026 11:20"),
            ("X-8005", "Pagos", {"desde": "01/10/2026", "hasta": "12/10/2026"}, "facturacion01", "12/10/2026 17:05"),
            ("X-8006", "Lista de espera", {"especialidad": "Cardiología"}, "coordinacion", "12/10/2026 17:30"),
            ("X-8007", "Pagos", {"medio": "Tarjeta", "desde": "15/09/2026", "hasta": "30/09/2026"}, "recepcion03", "13/10/2026 08:30")]:
        R[rid] = dict(id=rid, tipo=tipo, filtros=filtros, usuario=usuario, fecha=fecha)
    w.secuencias["X"] = 8007

    # ------------------------------------------------------------------ bitácora (más reciente primero al mostrar)
    def bit(fecha, usuario, entidad, registro, campo, antes, despues):
        w.bitacora.append(dict(id=f"L-{len(w.bitacora) + 9001}", fecha=fecha, usuario=usuario, entidad=entidad, registro=registro,
                               campo=campo, antes=antes, despues=despues, revertido=False))

    bit("20/09/2026 10:02", "recepcion01", "Pacientes", "P-0054", "telefono", "3001112222", "3104445566")
    bit("02/10/2026 09:15", "recepcion01", "Pacientes", "P-0054", "correo", "", "hugo.restrepo@gmail.com")
    P["P-0054"]["correo"] = "hugo.restrepo@gmail.com"
    bit("06/10/2026 11:48", "recepcion02", "Pacientes", "P-0054", "telefono", "3104445566", "3110000001")
    bit("08/10/2026 16:21", "recepcion04", "Pacientes", "P-0054", "telefono", "3110000001", "3110000002")
    bit("09/10/2026 08:05", "recepcion01", "Citas", "C-1290", "consultorio", "204", "201")
    bit("09/10/2026 10:14", "recepcion02", "Citas", "C-1402", "fecha", "15/10/2026", "22/10/2026")
    bit("11/10/2026 12:30", "recepcion02", "Citas", "C-1305", "estado", "Confirmada", "Cancelada")
    bit("12/10/2026 09:38", "recepcion01", "Pacientes", "P-0064", "direccion", "Calle 100 # 20-10", "Calle 134 # 9-51")
    bit("12/10/2026 09:41", "recepcion02", "Pacientes", "P-0063", "direccion", "Cra 15 # 45-20", "Calle 134 # 9-51")
    bit("12/10/2026 10:05", "recepcion01", "Citas", "C-1188", "medico", "Dra. Camila Ríos Salazar", "Dr. Felipe Rojas Cárdenas")
    bit("12/10/2026 15:12", "facturacion01", "Facturas", "F-2296", "estado", "Pendiente", "Anulada")
    # ruido: cambios legítimos coherentes con los datos actuales
    for _ in range(70):
        pid = rnd.choice(fondo_pacientes)
        campo = rnd.choice(["telefono", "correo", "direccion", "eps"])
        antes = {"telefono": f"31{rnd.randint(10000000, 99999999)}", "correo": "", "direccion": f"Calle {rnd.randint(1, 150)} # {rnd.randint(1, 90)}-{rnd.randint(1, 90)}",
                 "eps": rnd.choice(EPS)}[campo]
        fecha = date(2026, 8, 1) + timedelta(days=rnd.randint(0, 72))
        bit(f"{f(fecha)} {rnd.randint(7, 17):02d}:{rnd.randint(0, 59):02d}", rnd.choice(["recepcion01", "recepcion02", "recepcion04", "admin"]),
            "Pacientes", pid, campo, antes, P[pid][campo])
    w.bitacora.sort(key=lambda b: (d(b["fecha"][:10]), b["fecha"][11:]))
    for i, b in enumerate(w.bitacora):
        b["id"] = f"L-{9001 + i}"
    w.secuencias["L"] = 9000 + len(w.bitacora)
    return w
