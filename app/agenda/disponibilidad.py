"""
Cálculo de horarios libres.

Un turno está libre si cumple TODO esto:
1. Cabe completo dentro de un tramo de atención del día (según el YAML de la clínica).
2. No se superpone con ningún evento que ya exista en la agenda.
3. Empieza con la anticipación mínima respecto de "ahora" y no demasiado lejos en el futuro.

Estas reglas viven en el código (no en el prompt), así el modelo no puede saltárselas:
agendar_cita y reprogramar vuelven a comprobarlas antes de escribir en el calendario.
"""

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.agenda.interfaz import AdaptadorAgenda, Evento

# Claves de días en el YAML, en el orden de datetime.weekday() (lunes = 0).
DIAS_YAML = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
            "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def zona_de(clinica: dict) -> ZoneInfo:
    return ZoneInfo(clinica.get("zona_horaria", "America/La_Paz"))


def reglas_agenda(clinica: dict) -> dict:
    reglas = {"intervalo_min": 30, "anticipacion_min": 60, "dias_maximos": 60}
    reglas.update(clinica.get("agenda") or {})
    return reglas


def fecha_en_texto(dia: date) -> str:
    """date(2026, 12, 1) -> 'martes 1 de diciembre de 2026'."""
    return f"{DIAS_ES[dia.weekday()]} {dia.day} de {MESES_ES[dia.month - 1]} de {dia.year}"


def tramos_del_dia(clinica: dict, dia: date) -> list[tuple[time, time]]:
    """
    Lee el horario del día y lo convierte en tramos.

    "08:00 - 12:00 y 14:30 - 19:00" -> [(08:00, 12:00), (14:30, 19:00)]
    "Cerrado" -> []
    """
    texto = str(clinica.get("horarios", {}).get(DIAS_YAML[dia.weekday()], "Cerrado"))
    tramos = []
    for inicio, fin in re.findall(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})", texto):
        tramos.append((time.fromisoformat(inicio.zfill(5)), time.fromisoformat(fin.zfill(5))))
    return tramos


def _se_superpone(inicio: datetime, fin: datetime, eventos: list[Evento]) -> bool:
    # Dos bloques se superponen si uno empieza antes de que termine el otro (y viceversa).
    return any(inicio < e.fin and fin > e.inicio for e in eventos)


def motivo_no_disponible(
    clinica: dict,
    inicio: datetime,
    duracion_min: int,
    eventos: list[Evento],
    ahora: datetime,
) -> str | None:
    """
    Revisa un turno concreto. Devuelve None si está libre, o el motivo si no lo está.

    Es la misma regla que usa `horarios_libres`, pero para un solo horario.
    """
    reglas = reglas_agenda(clinica)
    fin = inicio + timedelta(minutes=duracion_min)

    if inicio < ahora + timedelta(minutes=reglas["anticipacion_min"]):
        return "Ese horario ya pasó o es demasiado pronto para agendar."
    if inicio.date() > (ahora + timedelta(days=reglas["dias_maximos"])).date():
        return f"Solo se agenda con hasta {reglas['dias_maximos']} días de anticipación."

    tramos = tramos_del_dia(clinica, inicio.date())
    if not tramos:
        return "La clínica no atiende ese día."
    dentro = any(
        inicio >= datetime.combine(inicio.date(), t_ini, inicio.tzinfo)
        and fin <= datetime.combine(inicio.date(), t_fin, inicio.tzinfo)
        for t_ini, t_fin in tramos
    )
    if not dentro:
        return "Ese horario está fuera del horario de atención (o la cita no alcanza a terminar a tiempo)."
    if _se_superpone(inicio, fin, eventos):
        return "Ese horario ya está ocupado."
    return None


def horarios_libres(
    clinica: dict,
    dia: date,
    duracion_min: int,
    eventos: list[Evento],
    ahora: datetime,
) -> list[datetime]:
    """Todos los turnos libres de un día para un servicio de cierta duración."""
    zona = zona_de(clinica)
    paso = timedelta(minutes=reglas_agenda(clinica)["intervalo_min"])
    libres = []
    for t_ini, t_fin in tramos_del_dia(clinica, dia):
        inicio = datetime.combine(dia, t_ini, zona)
        limite = datetime.combine(dia, t_fin, zona)
        while inicio + timedelta(minutes=duracion_min) <= limite:
            if motivo_no_disponible(clinica, inicio, duracion_min, eventos, ahora) is None:
                libres.append(inicio)
            inicio += paso
    return libres


def eventos_del_dia(agenda: AdaptadorAgenda, clinica: dict, dia: date) -> list[Evento]:
    """Pide a la agenda los eventos de un día completo (en la zona horaria de la clínica)."""
    zona = zona_de(clinica)
    desde = datetime.combine(dia, time(0, 0), zona)
    return agenda.listar_eventos(desde, desde + timedelta(days=1))
