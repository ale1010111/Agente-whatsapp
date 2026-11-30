"""
Herramientas del agente (function calling).

Cada herramienta tiene dos partes:
1. Una DESCRIPCIÓN para el modelo (nombre, para qué sirve y qué parámetros recibe).
   El modelo la lee y decide cuándo pedir usarla.
2. Una FUNCIÓN de Python que hace el trabajo real (consultar o escribir en la agenda).

El modelo nunca toca la agenda directamente: solo pide "ejecuta agendar_cita con estos datos",
y nuestro código valida todo antes de hacerlo.
"""

import logging
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Callable

from app.agenda.formato import fecha_para_paciente, formato_hora_de, hora_para_paciente
from app.agenda.disponibilidad import (
    eventos_del_dia,
    horarios_libres,
    motivo_no_disponible,
    reglas_agenda,
    zona_de,
)
from app.agenda.interfaz import AdaptadorAgenda, Cita, ErrorAgenda
from app.agente.historial import HistorialEnMemoria
from app.agente.reglas import es_confirmacion, pidio_confirmacion
from app.ia.proveedor import Herramienta

log = logging.getLogger(__name__)


@dataclass
class ContextoHerramientas:
    """Todo lo que las herramientas necesitan para trabajar con UN paciente concreto."""

    clinica: dict
    agenda: AdaptadorAgenda
    historial: HistorialEnMemoria
    usuario_id: str  # identifica al paciente (su número de WhatsApp o el id del simulador)
    reloj: Callable[[], datetime] = field(default=None)  # devuelve "ahora" (las pruebas lo fijan)
    # Para la regla "confirmar antes de agendar": el último mensaje del asistente (que debió
    # pedir confirmación) y el mensaje actual del paciente (que debe ser un "sí").
    ultimo_mensaje_asistente: str = ""
    mensaje_paciente: str = ""

    def ahora(self) -> datetime:
        if self.reloj:
            return self.reloj()
        return datetime.now(zona_de(self.clinica))

    def paciente_confirmo(self) -> bool:
        """Regla fija: el asistente pidió confirmación y el paciente respondió que sí."""
        return pidio_confirmacion(self.ultimo_mensaje_asistente) and es_confirmacion(self.mensaje_paciente)


class ErrorHerramienta(Exception):
    """Un problema que hay que explicarle al modelo (fecha inválida, servicio inexistente...)."""


# ---------------------------------------------------------------------------
# Descripciones para el modelo
# ---------------------------------------------------------------------------

def definir_herramientas(clinica: dict) -> list[Herramienta]:
    """Arma la lista de herramientas. Los servicios salen del YAML de la clínica."""
    servicios = [s["nombre"] for s in clinica.get("servicios", [])]
    servicio = {"type": "string", "enum": servicios, "description": "Nombre exacto del servicio."}
    fecha = {"type": "string", "description": "Fecha en formato AAAA-MM-DD."}
    hora = {"type": "string", "description": "Hora de inicio en formato HH:MM (24 horas)."}
    confirmado = {
        "type": "boolean",
        "description": "true solo si el paciente ya respondió que SÍ al resumen de la cita.",
    }

    return [
        Herramienta(
            nombre="ver_disponibilidad",
            descripcion=(
                "Consulta los horarios libres de un día para un servicio. Úsala siempre antes de "
                "ofrecer horarios; nunca inventes horarios."
            ),
            parametros={
                "type": "object",
                "properties": {"servicio": servicio, "fecha": fecha},
                "required": ["servicio", "fecha"],
            },
        ),
        Herramienta(
            nombre="agendar_cita",
            descripcion=(
                "Agenda una cita. Úsala SOLO después de que el paciente confirmó el servicio, "
                "el día, la hora y su nombre."
            ),
            parametros={
                "type": "object",
                "properties": {
                    "servicio": servicio,
                    "fecha": fecha,
                    "hora": hora,
                    "nombre_paciente": {"type": "string", "description": "Nombre y apellido del paciente."},
                    "confirmado_por_paciente": confirmado,
                },
                "required": ["servicio", "fecha", "hora", "nombre_paciente", "confirmado_por_paciente"],
            },
        ),
        Herramienta(
            nombre="buscar_citas_del_paciente",
            descripcion="Busca las próximas citas del paciente con el que estás hablando.",
            parametros={"type": "object", "properties": {}},
        ),
        Herramienta(
            nombre="reprogramar_o_cancelar",
            descripcion=(
                "Reprograma o cancela una cita del paciente. Primero usa buscar_citas_del_paciente "
                "para obtener el id. Para reprogramar, consulta antes ver_disponibilidad. "
                "Úsala solo cuando el paciente confirmó el cambio."
            ),
            parametros={
                "type": "object",
                "properties": {
                    "cita_id": {"type": "string", "description": "Id de la cita (de buscar_citas_del_paciente)."},
                    "accion": {"type": "string", "enum": ["reprogramar", "cancelar"]},
                    "nueva_fecha": {**fecha, "description": "Solo para reprogramar. Formato AAAA-MM-DD."},
                    "nueva_hora": {**hora, "description": "Solo para reprogramar. Formato HH:MM."},
                    "confirmado_por_paciente": confirmado,
                },
                "required": ["cita_id", "accion", "confirmado_por_paciente"],
            },
        ),
        Herramienta(
            nombre="derivar_a_recepcion",
            descripcion=(
                "Pasa la conversación a una persona de recepción. Úsala si el paciente lo pide, "
                "si hay una urgencia, o si no puedes resolver lo que necesita."
            ),
            parametros={
                "type": "object",
                "properties": {"motivo": {"type": "string", "description": "Motivo breve de la derivación."}},
                "required": ["motivo"],
            },
        ),
    ]


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def _normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar nombres de servicios con tolerancia."""
    sin_tildes = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode()
    return sin_tildes.lower().strip()


def _buscar_servicio(clinica: dict, nombre: str) -> dict:
    servicios = clinica.get("servicios", [])
    buscado = _normalizar(nombre or "")
    for s in servicios:
        if _normalizar(s["nombre"]) == buscado:
            return s
    for s in servicios:  # coincidencia parcial ("limpieza" -> "Limpieza dental (profilaxis)")
        if buscado and buscado in _normalizar(s["nombre"]):
            return s
    nombres = ", ".join(s["nombre"] for s in servicios)
    raise ErrorHerramienta(f"No existe el servicio '{nombre}'. Servicios disponibles: {nombres}.")


def _leer_fecha(texto: str) -> date:
    try:
        return date.fromisoformat(str(texto).strip())
    except ValueError:
        raise ErrorHerramienta(f"Fecha inválida '{texto}'. Usa el formato AAAA-MM-DD.") from None


def _leer_inicio(ctx: ContextoHerramientas, fecha_texto: str, hora_texto: str) -> datetime:
    dia = _leer_fecha(fecha_texto)
    try:
        hora = time.fromisoformat(str(hora_texto).strip().zfill(5))
    except ValueError:
        raise ErrorHerramienta(f"Hora inválida '{hora_texto}'. Usa el formato HH:MM.") from None
    return datetime.combine(dia, hora, zona_de(ctx.clinica))


def _fecha_paciente(ctx: ContextoHerramientas, dia: date) -> str:
    """Fecha como se la decimos al paciente: "mañana, martes 1 de diciembre"."""
    return fecha_para_paciente(dia, ctx.ahora().date())


def _horarios(ctx: ContextoHerramientas, horas: list[datetime]) -> list[dict]:
    """
    Cada horario en dos formatos:
    - "hora": técnico (14:30), para volver a llamar a una herramienta.
    - "decir": para el paciente ("2:30 de la tarde"), según formato_hora del YAML.
    """
    formato = formato_hora_de(ctx.clinica)
    return [{"hora": h.strftime("%H:%M"), "decir": hora_para_paciente(h, formato)} for h in horas]


def _describir_cita(ctx: ContextoHerramientas, cita: Cita) -> dict:
    formato = formato_hora_de(ctx.clinica)
    return {
        "cita_id": cita.id,
        "servicio": cita.servicio,
        "paciente": cita.paciente_nombre,
        "fecha": cita.inicio.date().isoformat(),
        "fecha_texto": _fecha_paciente(ctx, cita.inicio.date()),
        "hora": cita.inicio.strftime("%H:%M"),
        "hora_texto": hora_para_paciente(cita.inicio, formato),
        "hora_fin_texto": hora_para_paciente(cita.fin, formato),
    }


def _cita_del_paciente(ctx: ContextoHerramientas, cita_id: str) -> Cita:
    """Obtiene una cita y verifica que sea del paciente que está escribiendo."""
    cita = ctx.agenda.obtener_cita(str(cita_id))
    if not cita or cita.paciente_contacto != ctx.usuario_id:
        raise ErrorHerramienta("No encontré esa cita entre las citas de este paciente.")
    return cita


# ---------------------------------------------------------------------------
# Las 5 herramientas
# ---------------------------------------------------------------------------

def ver_disponibilidad(ctx: ContextoHerramientas, servicio: str, fecha: str) -> dict:
    s = _buscar_servicio(ctx.clinica, servicio)
    dia = _leer_fecha(fecha)
    ahora = ctx.ahora()
    if dia < ahora.date():
        raise ErrorHerramienta("Esa fecha ya pasó.")

    libres = horarios_libres(ctx.clinica, dia, s["duracion_min"], eventos_del_dia(ctx.agenda, ctx.clinica, dia), ahora)
    resultado = {
        "servicio": s["nombre"],
        "duracion_min": s["duracion_min"],
        "fecha": dia.isoformat(),
        "fecha_texto": _fecha_paciente(ctx, dia),
        "horarios_libres": _horarios(ctx, libres),
    }

    # Si ese día no hay lugar, buscamos el próximo día con turnos (hasta 14 días después).
    if not libres:
        limite = min(14, reglas_agenda(ctx.clinica)["dias_maximos"])
        for i in range(1, limite + 1):
            otro = dia + timedelta(days=i)
            libres_otro = horarios_libres(
                ctx.clinica, otro, s["duracion_min"], eventos_del_dia(ctx.agenda, ctx.clinica, otro), ahora
            )
            if libres_otro:
                resultado["proximo_dia_con_turnos"] = {
                    "fecha": otro.isoformat(),
                    "fecha_texto": _fecha_paciente(ctx, otro),
                    "horarios_libres": _horarios(ctx, libres_otro),
                }
                break
    return resultado


def agendar_cita(
    ctx: ContextoHerramientas,
    servicio: str,
    fecha: str,
    hora: str,
    nombre_paciente: str,
    confirmado_por_paciente: bool = False,
) -> dict:
    # Regla fija en código: no basta con que el modelo diga "confirmado"; el último mensaje del
    # asistente debe haber pedido confirmación y el paciente debe haber respondido que sí.
    if not confirmado_por_paciente or not ctx.paciente_confirmo():
        raise ErrorHerramienta(
            "Todavía no se puede agendar: muestra al paciente el resumen (servicio, día, hora y nombre), "
            "pregunta '¿Confirma la cita?' y espera su respuesta."
        )
    nombre = (nombre_paciente or "").strip()
    if len(nombre) < 2:
        raise ErrorHerramienta("Falta el nombre del paciente.")

    s = _buscar_servicio(ctx.clinica, servicio)
    inicio = _leer_inicio(ctx, fecha, hora)
    # Volvemos a comprobar el horario justo antes de agendar (alguien pudo ocuparlo).
    eventos = eventos_del_dia(ctx.agenda, ctx.clinica, inicio.date())
    motivo = motivo_no_disponible(ctx.clinica, inicio, s["duracion_min"], eventos, ctx.ahora())
    if motivo:
        raise ErrorHerramienta(f"No se pudo agendar: {motivo} Consulta ver_disponibilidad y ofrece otro horario.")

    cita = ctx.agenda.crear_cita(
        inicio=inicio,
        fin=inicio + timedelta(minutes=s["duracion_min"]),
        servicio=s["nombre"],
        paciente_nombre=nombre,
        paciente_contacto=ctx.usuario_id,
    )
    log.info("Cita agendada %s para %s", cita.id, ctx.usuario_id)
    return {"agendada": True, **_describir_cita(ctx, cita)}


def buscar_citas_del_paciente(ctx: ContextoHerramientas) -> dict:
    citas = ctx.agenda.buscar_citas(ctx.usuario_id, ctx.ahora())
    return {"citas": [_describir_cita(ctx, c) for c in citas]}


def reprogramar_o_cancelar(
    ctx: ContextoHerramientas,
    cita_id: str,
    accion: str,
    nueva_fecha: str | None = None,
    nueva_hora: str | None = None,
    confirmado_por_paciente: bool = False,
) -> dict:
    if not confirmado_por_paciente or not ctx.paciente_confirmo():
        raise ErrorHerramienta(
            "Todavía no se puede cambiar la cita: pregunta '¿Confirma que desea ...?' y espera su respuesta."
        )
    cita = _cita_del_paciente(ctx, cita_id)

    if accion == "cancelar":
        ctx.agenda.cancelar_cita(cita.id)
        log.info("Cita cancelada %s por %s", cita.id, ctx.usuario_id)
        return {"cancelada": True, **_describir_cita(ctx, cita)}

    if accion != "reprogramar":
        raise ErrorHerramienta("La acción debe ser 'reprogramar' o 'cancelar'.")
    if not nueva_fecha or not nueva_hora:
        raise ErrorHerramienta("Para reprogramar necesito la nueva fecha y la nueva hora.")

    duracion = int((cita.fin - cita.inicio).total_seconds() // 60)
    inicio = _leer_inicio(ctx, nueva_fecha, nueva_hora)
    # La propia cita no cuenta como "ocupado" (puede moverse 30 min dentro de su mismo horario).
    eventos = [e for e in eventos_del_dia(ctx.agenda, ctx.clinica, inicio.date()) if e.id != cita.id]
    motivo = motivo_no_disponible(ctx.clinica, inicio, duracion, eventos, ctx.ahora())
    if motivo:
        raise ErrorHerramienta(f"No se pudo reprogramar: {motivo}")

    anterior = _describir_cita(ctx, cita)
    nueva = ctx.agenda.mover_cita(cita.id, inicio, inicio + timedelta(minutes=duracion))
    log.info("Cita reprogramada %s por %s", cita.id, ctx.usuario_id)
    return {"reprogramada": True, "antes": anterior, "ahora": _describir_cita(ctx, nueva)}


def derivar_a_recepcion(ctx: ContextoHerramientas, motivo: str) -> dict:
    ctx.historial.marcar_derivada(ctx.usuario_id, motivo, tipo="otro", hora=ctx.ahora())
    # La conversación aparece en el panel /recepcion y queda en el registro.
    log.warning("DERIVACIÓN A RECEPCIÓN | usuario=%s | motivo=%s", ctx.usuario_id, motivo)
    return {"derivada": True, "mensaje": "Recepción fue avisada y continuará la conversación."}


# Relación nombre -> función, para que el ciclo pueda ejecutar lo que pide el modelo.
FUNCIONES = {
    "ver_disponibilidad": ver_disponibilidad,
    "agendar_cita": agendar_cita,
    "buscar_citas_del_paciente": buscar_citas_del_paciente,
    "reprogramar_o_cancelar": reprogramar_o_cancelar,
    "derivar_a_recepcion": derivar_a_recepcion,
}


def ejecutar_herramienta(nombre: str, argumentos: dict, ctx: ContextoHerramientas) -> dict:
    """
    Ejecuta la herramienta que pidió el modelo y devuelve el resultado como diccionario.

    Los errores no rompen la conversación: se devuelven al modelo como {"error": ...}
    para que le explique al paciente o intente otra cosa.
    """
    funcion = FUNCIONES.get(nombre)
    if not funcion:
        return {"error": f"La herramienta '{nombre}' no existe."}
    try:
        return funcion(ctx, **(argumentos or {}))
    except ErrorHerramienta as error:
        return {"error": str(error)}
    except ErrorAgenda as error:
        log.exception("Error de agenda en %s", nombre)
        return {"error": f"Problema con la agenda: {error}. Ofrece pasar con recepción."}
    except TypeError as error:  # el modelo mandó parámetros que no existen o faltan
        return {"error": f"Parámetros incorrectos para {nombre}: {error}"}
