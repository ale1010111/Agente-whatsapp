"""
Formato de horas y fechas "para pacientes".

Las herramientas trabajan con formatos técnicos ("2026-12-01", "14:30") porque son exactos.
Pero al paciente le hablamos como una persona: "mañana, martes 1 de diciembre",
"2:30 de la tarde". Este archivo hace esa traducción, en el código y no en el prompt,
para que siempre salga igual.

Opción del YAML de la clínica:
    formato_hora: 12h   -> "8:00 de la mañana", "2:30 de la tarde"  (por defecto)
    formato_hora: 24h   -> "08:00", "14:30"
"""

from datetime import date, datetime, time

DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
            "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def formato_hora_de(clinica: dict) -> str:
    return "24h" if str(clinica.get("formato_hora", "12h")).strip().lower() == "24h" else "12h"


def hora_para_paciente(hora: time | datetime, formato: str = "12h") -> str:
    """
    14:30 -> "2:30 de la tarde" (12h)  o  "14:30" (24h).

    Franjas: hasta las 11:59 "de la mañana", 12:00-12:59 "del mediodía",
    13:00-18:59 "de la tarde", desde las 19:00 "de la noche".
    """
    if isinstance(hora, datetime):
        hora = hora.time()
    if formato == "24h":
        return hora.strftime("%H:%M")

    h, m = hora.hour, hora.minute
    if h < 12:
        franja = "de la mañana"
    elif h == 12:
        franja = "del mediodía"
    elif h < 19:
        franja = "de la tarde"
    else:
        franja = "de la noche"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {franja}"


def fecha_larga(dia: date, con_anio: bool = False) -> str:
    """date(2026, 12, 1) -> "martes 1 de diciembre" (o "... de 2026")."""
    texto = f"{DIAS_ES[dia.weekday()]} {dia.day} de {MESES_ES[dia.month - 1]}"
    return f"{texto} de {dia.year}" if con_anio else texto


def fecha_para_paciente(dia: date, hoy: date) -> str:
    """
    Fecha relativa a hoy, como la diría una persona:
        hoy         -> "hoy, lunes 30 de noviembre"
        mañana      -> "mañana, martes 1 de diciembre"
        otro día    -> "miércoles 2 de diciembre"
        otro año    -> "lunes 4 de enero de 2027"
    """
    diferencia = (dia - hoy).days
    larga = fecha_larga(dia, con_anio=dia.year != hoy.year)
    if diferencia == 0:
        return f"hoy, {larga}"
    if diferencia == 1:
        return f"mañana, {larga}"
    if diferencia == 2:
        return f"pasado mañana, {larga}"
    return larga
