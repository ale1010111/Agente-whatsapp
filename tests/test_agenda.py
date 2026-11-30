"""Pruebas del paso 3: horarios libres, herramientas y ciclo modelo -> herramienta -> modelo."""

from datetime import date, datetime, timedelta

from app.agenda.disponibilidad import horarios_libres, tramos_del_dia
from app.agente.ciclo import MAX_VUELTAS, MENSAJE_LIMITE_VUELTAS
from app.agente.herramientas import ContextoHerramientas, ejecutar_herramienta
from app.agente.historial import HistorialEnMemoria
from app.ia.proveedor import RespuestaIA

from conftest import AHORA, ZONA, ProveedorFalso, pedir

MARTES = date(2026, 12, 1)
SABADO = date(2026, 12, 5)
DOMINGO = date(2026, 12, 6)


def hora(dia: date, hh_mm: str) -> datetime:
    h, m = map(int, hh_mm.split(":"))
    return datetime(dia.year, dia.month, dia.day, h, m, tzinfo=ZONA)


def contexto(clinica, agenda, usuario="paciente-1", confirmo=True):
    """Contexto de prueba. Por defecto, el asistente pidió confirmación y el paciente dijo que sí."""
    return ContextoHerramientas(
        clinica, agenda, HistorialEnMemoria(), usuario, reloj=lambda: AHORA,
        ultimo_mensaje_asistente="¿Confirma la cita?" if confirmo else "¿Qué día prefiere?",
        mensaje_paciente="Sí, confirmo" if confirmo else "El martes",
    )


# ---------- Horarios de atención ----------

def test_lee_los_tramos_de_atencion(clinica):
    assert [(a.isoformat(), b.isoformat()) for a, b in tramos_del_dia(clinica, MARTES)] == [
        ("08:00:00", "12:00:00"),
        ("14:30:00", "19:00:00"),
    ]
    assert tramos_del_dia(clinica, DOMINGO) == []


def test_los_turnos_caben_completos_en_el_horario(clinica):
    # Limpieza: 45 minutos. El último turno de la mañana es 11:00 (11:30 + 45 min pasaría de 12:00).
    libres = [h.strftime("%H:%M") for h in horarios_libres(clinica, MARTES, 45, [], AHORA)]
    assert libres[0] == "08:00"
    assert "11:00" in libres and "11:30" not in libres
    assert "12:00" not in libres and "14:00" not in libres
    assert "14:30" in libres and libres[-1] == "18:00"


def test_sabado_medio_dia_y_domingo_cerrado(clinica):
    libres_sabado = [h.strftime("%H:%M") for h in horarios_libres(clinica, SABADO, 30, [], AHORA)]
    assert libres_sabado[-1] == "12:00"
    assert horarios_libres(clinica, DOMINGO, 30, [], AHORA) == []


def test_respeta_la_anticipacion_minima(clinica):
    # Son las 07:00 del lunes y se pide 1 hora de anticipación: el primer turno es 08:00.
    lunes = AHORA.date()
    ahora = AHORA.replace(hour=9, minute=10)
    libres = [h.strftime("%H:%M") for h in horarios_libres(clinica, lunes, 30, [], ahora)]
    assert libres[0] == "10:30"


def test_no_ofrece_horarios_ocupados(clinica, agenda):
    agenda.bloquear(hora(MARTES, "09:00"), hora(MARTES, "10:00"), "Reunión")
    eventos = agenda.listar_eventos(hora(MARTES, "00:00"), hora(MARTES, "23:59"))
    libres = [h.strftime("%H:%M") for h in horarios_libres(clinica, MARTES, 45, eventos, AHORA)]
    # 08:30 + 45 min = 09:15, se cruza con la reunión. 09:00 y 09:30 también.
    assert "08:00" in libres
    assert "08:30" not in libres and "09:00" not in libres and "09:30" not in libres
    assert "10:00" in libres


# ---------- Herramientas ----------

def test_ver_disponibilidad(clinica, agenda):
    r = ejecutar_herramienta("ver_disponibilidad", {"servicio": "limpieza", "fecha": "2026-12-01"}, contexto(clinica, agenda))
    assert r["servicio"] == "Limpieza dental (profilaxis)"
    assert r["fecha_texto"] == "mañana, martes 1 de diciembre"
    assert {"hora": "08:00", "decir": "8:00 de la mañana"} in r["horarios_libres"]


def test_ver_disponibilidad_en_dia_cerrado_sugiere_otro_dia(clinica, agenda):
    r = ejecutar_herramienta("ver_disponibilidad", {"servicio": "limpieza", "fecha": "2026-12-06"}, contexto(clinica, agenda))
    assert r["horarios_libres"] == []
    assert r["proximo_dia_con_turnos"]["fecha"] == "2026-12-07"


def test_agendar_exige_confirmacion_del_paciente(clinica, agenda):
    args = {"servicio": "limpieza", "fecha": "2026-12-01", "hora": "09:00", "nombre_paciente": "Ana Rojas"}
    r = ejecutar_herramienta("agendar_cita", {**args, "confirmado_por_paciente": False}, contexto(clinica, agenda))
    assert "error" in r
    # Regla en código: aunque el modelo diga "confirmado", si el paciente no dijo que sí, no se agenda.
    r = ejecutar_herramienta("agendar_cita", {**args, "confirmado_por_paciente": True}, contexto(clinica, agenda, confirmo=False))
    assert "error" in r
    assert agenda.citas == {}


def test_agendar_guarda_los_datos_y_no_permite_superponer(clinica, agenda):
    args = {
        "servicio": "limpieza",
        "fecha": "2026-12-01",
        "hora": "09:00",
        "nombre_paciente": "Ana Rojas",
        "confirmado_por_paciente": True,
    }
    r = ejecutar_herramienta("agendar_cita", args, contexto(clinica, agenda, "web-ana"))
    assert r["agendada"] is True and r["hora_fin_texto"] == "9:45 de la mañana"

    cita = agenda.obtener_cita(r["cita_id"])
    assert cita.paciente_nombre == "Ana Rojas"
    assert cita.paciente_contacto == "web-ana"
    assert cita.servicio == "Limpieza dental (profilaxis)"

    # Otro paciente intenta las 09:30 (se cruza con 09:00-09:45).
    otro = ejecutar_herramienta("agendar_cita", {**args, "hora": "09:30", "nombre_paciente": "Luis"}, contexto(clinica, agenda, "web-luis"))
    assert "ocupado" in otro["error"]


def test_no_agenda_fuera_de_horario_ni_en_el_pasado(clinica, agenda):
    base = {"servicio": "consulta", "nombre_paciente": "Ana Rojas", "confirmado_por_paciente": True}
    fuera = ejecutar_herramienta("agendar_cita", {**base, "fecha": "2026-12-01", "hora": "12:30"}, contexto(clinica, agenda))
    assert "fuera del horario" in fuera["error"]
    domingo = ejecutar_herramienta("agendar_cita", {**base, "fecha": "2026-12-06", "hora": "09:00"}, contexto(clinica, agenda))
    assert "no atiende" in domingo["error"]
    pasado = ejecutar_herramienta("agendar_cita", {**base, "fecha": "2026-11-27", "hora": "09:00"}, contexto(clinica, agenda))
    assert "pasó" in pasado["error"]
    assert agenda.citas == {}


def test_buscar_reprogramar_y_cancelar(clinica, agenda):
    ctx = contexto(clinica, agenda, "web-ana")
    ejecutar_herramienta(
        "agendar_cita",
        {"servicio": "limpieza", "fecha": "2026-12-01", "hora": "09:00", "nombre_paciente": "Ana Rojas", "confirmado_por_paciente": True},
        ctx,
    )
    citas = ejecutar_herramienta("buscar_citas_del_paciente", {}, ctx)["citas"]
    assert len(citas) == 1
    cita_id = citas[0]["cita_id"]

    # Moverla 30 minutos (se superpone con su propio horario anterior, y eso está permitido).
    r = ejecutar_herramienta(
        "reprogramar_o_cancelar",
        {"cita_id": cita_id, "accion": "reprogramar", "nueva_fecha": "2026-12-01", "nueva_hora": "09:30", "confirmado_por_paciente": True},
        ctx,
    )
    assert r["reprogramada"] is True and r["ahora"]["hora"] == "09:30"

    # Otro paciente no puede tocar la cita de Ana.
    ajeno = ejecutar_herramienta(
        "reprogramar_o_cancelar",
        {"cita_id": cita_id, "accion": "cancelar", "confirmado_por_paciente": True},
        contexto(clinica, agenda, "web-luis"),
    )
    assert "error" in ajeno

    r = ejecutar_herramienta("reprogramar_o_cancelar", {"cita_id": cita_id, "accion": "cancelar", "confirmado_por_paciente": True}, ctx)
    assert r["cancelada"] is True
    assert ejecutar_herramienta("buscar_citas_del_paciente", {}, ctx)["citas"] == []


def test_derivar_a_recepcion_marca_la_conversacion(clinica, agenda):
    ctx = contexto(clinica, agenda, "web-ana")
    r = ejecutar_herramienta("derivar_a_recepcion", {"motivo": "Quiere hablar con una persona"}, ctx)
    assert r["derivada"] is True
    assert ctx.historial.esta_derivada("web-ana")


def test_herramienta_inexistente_o_parametros_malos(clinica, agenda):
    ctx = contexto(clinica, agenda)
    assert "no existe" in ejecutar_herramienta("borrar_todo", {}, ctx)["error"]
    assert "Parámetros incorrectos" in ejecutar_herramienta("ver_disponibilidad", {"dia": "x"}, ctx)["error"]


# ---------- Ciclo modelo -> herramienta -> modelo ----------

def test_el_ciclo_ejecuta_herramientas_y_devuelve_el_resultado_al_modelo(crear_agente, agenda):
    proveedor = ProveedorFalso(
        guion=[
            pedir(
                "agendar_cita",
                servicio="Limpieza dental (profilaxis)",
                fecha="2026-12-01",
                hora="10:00",
                nombre_paciente="Ana Rojas",
                confirmado_por_paciente=True,
            ),
            RespuestaIA(texto="Listo, su cita quedó agendada para el martes 1 de diciembre a las 10:00."),
        ]
    )
    agente = crear_agente(proveedor)
    # Turno anterior: el asistente mostró el resumen y pidió confirmación.
    agente.historial.agregar("web-ana", "usuario", "Una limpieza el martes a las 10, soy Ana Rojas")
    agente.historial.agregar("web-ana", "asistente", "Limpieza, martes 1 de diciembre, 10:00, Ana Rojas. ¿Confirma?")
    respuesta = agente.responder("web-ana", "Sí, confirmo")

    assert "agendada" in respuesta
    assert len(agenda.citas) == 1
    # En la segunda vuelta el modelo recibió el resultado de la herramienta.
    ultimo = proveedor.llamadas[1]["mensajes"][-1]
    assert ultimo["rol"] == "herramienta" and ultimo["resultado"]["agendada"] is True
    # Y siempre recibe la lista de las 5 herramientas.
    assert {h.nombre for h in proveedor.llamadas[0]["herramientas"]} == {
        "ver_disponibilidad",
        "agendar_cita",
        "buscar_citas_del_paciente",
        "reprogramar_o_cancelar",
        "derivar_a_recepcion",
    }
    # El historial guarda solo lo que vio el paciente.
    assert [m["texto"] for m in agente.historial.obtener("web-ana")][-2:] == ["Sí, confirmo", respuesta]


def test_el_ciclo_se_detiene_a_las_5_vueltas_y_deriva(crear_agente):
    # Un modelo "confundido" que pide herramientas sin parar.
    proveedor = ProveedorFalso(guion=[pedir("buscar_citas_del_paciente") for _ in range(10)])
    agente = crear_agente(proveedor)

    assert agente.responder("web-ana", "hola") == MENSAJE_LIMITE_VUELTAS
    assert len(proveedor.llamadas) == MAX_VUELTAS == 5
    assert agente.historial.esta_derivada("web-ana")
