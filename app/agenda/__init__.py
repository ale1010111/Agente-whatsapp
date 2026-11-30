"""
Fábrica de agendas: elige la implementación según AGENDA_TIPO en el .env.

    AGENDA_TIPO=memoria  -> AgendaEnMemoria (sin Google, las citas se borran al reiniciar)
    AGENDA_TIPO=google   -> AgendaGoogleCalendar
"""

from app.agenda.interfaz import AdaptadorAgenda, Cita, ErrorAgenda, Evento
from app.config import RAIZ, Config


def crear_agenda(
    config: Config, zona_horaria: str = "America/La_Paz", calendario_id: str | None = None
) -> AdaptadorAgenda:
    if config.agenda_tipo == "memoria":
        from app.agenda.memoria import AgendaEnMemoria

        return AgendaEnMemoria()
    if config.agenda_tipo == "google":
        from app.agenda.google_calendar import AgendaGoogleCalendar

        return AgendaGoogleCalendar(
            ruta_credenciales=str(RAIZ / config.google_credenciales),
            calendario_id=calendario_id or config.google_calendar_id,
            zona_horaria=zona_horaria,
        )
    raise ErrorAgenda(f"AGENDA_TIPO='{config.agenda_tipo}' no es válido. Usa 'memoria' o 'google'.")


__all__ = ["AdaptadorAgenda", "Cita", "ErrorAgenda", "Evento", "crear_agenda"]
