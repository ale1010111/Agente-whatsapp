"""
Agenda en Google Calendar, usando una "cuenta de servicio".

¿Qué es una cuenta de servicio? Es un usuario "robot" de Google Cloud. Tiene su propio
correo (algo@proyecto.iam.gserviceaccount.com) y una llave privada en un archivo JSON
(credenciales-google.json, que NUNCA se sube a git). Para que el robot pueda escribir en tu
calendario, compartes el calendario con ese correo, como si fuera una persona más.

Cada cita se guarda como un evento. Los datos del paciente van en el título y la
descripción (para que recepción los lea) y también en "propiedades privadas" del evento,
que nos permiten buscar las citas de un paciente sin depender del texto.
"""

import logging
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from app.agenda.interfaz import AdaptadorAgenda, Cita, ErrorAgenda, Evento

log = logging.getLogger(__name__)

# Permiso mínimo necesario: leer y escribir eventos.
PERMISOS = ["https://www.googleapis.com/auth/calendar.events"]


class AgendaGoogleCalendar(AdaptadorAgenda):
    def __init__(self, ruta_credenciales: str, calendario_id: str, zona_horaria: str = "America/La_Paz") -> None:
        if not calendario_id:
            raise ErrorAgenda("Falta GOOGLE_CALENDAR_ID en el archivo .env")
        # Importamos aquí para no exigir las librerías de Google si se usa la agenda en memoria.
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        try:
            credenciales = service_account.Credentials.from_service_account_file(ruta_credenciales, scopes=PERMISOS)
        except FileNotFoundError as error:
            raise ErrorAgenda(f"No encuentro el archivo de credenciales: {ruta_credenciales}") from error

        self._servicio = build("calendar", "v3", credentials=credenciales, cache_discovery=False)
        self.calendario_id = calendario_id
        self.zona = ZoneInfo(zona_horaria)
        self.zona_nombre = zona_horaria

    # ----- Utilidades internas -----

    def _leer_fecha(self, dato: dict) -> datetime:
        """Google entrega {"dateTime": "..."} o, en eventos de todo el día, {"date": "AAAA-MM-DD"}."""
        if "dateTime" in dato:
            return datetime.fromisoformat(dato["dateTime"]).astimezone(self.zona)
        return datetime.combine(date.fromisoformat(dato["date"]), time(0, 0), tzinfo=self.zona)

    def _a_cita(self, evento: dict) -> Cita:
        privados = evento.get("extendedProperties", {}).get("private", {})
        return Cita(
            id=evento["id"],
            inicio=self._leer_fecha(evento["start"]),
            fin=self._leer_fecha(evento["end"]),
            servicio=privados.get("servicio", evento.get("summary", "")),
            paciente_nombre=privados.get("paciente_nombre", ""),
            paciente_contacto=privados.get("paciente_contacto", ""),
        )

    def _ejecutar(self, peticion):
        """Ejecuta una petición a Google y traduce sus errores a ErrorAgenda."""
        from googleapiclient.errors import HttpError

        try:
            return peticion.execute()
        except HttpError as error:
            log.exception("Error de Google Calendar")
            if error.resp.status in (403, 404):
                raise ErrorAgenda(
                    "Google Calendar rechazó el acceso. ¿Compartiste el calendario con el correo "
                    "de la cuenta de servicio, con permiso para hacer cambios en eventos?"
                ) from error
            raise ErrorAgenda(f"Error de Google Calendar: {error}") from error

    def _listar(self, desde: datetime, hasta: datetime | None = None, **filtros) -> list[dict]:
        """Lista eventos (expandiendo los repetitivos), recorriendo todas las páginas."""
        eventos, pagina = [], None
        while True:
            parametros = dict(
                calendarId=self.calendario_id,
                timeMin=desde.isoformat(),
                singleEvents=True,
                orderBy="startTime",
                maxResults=250,
                pageToken=pagina,
                **filtros,
            )
            if hasta:
                parametros["timeMax"] = hasta.isoformat()
            respuesta = self._ejecutar(self._servicio.events().list(**parametros))
            eventos += respuesta.get("items", [])
            pagina = respuesta.get("nextPageToken")
            if not pagina:
                return eventos

    # ----- Métodos de la interfaz -----

    def listar_eventos(self, desde, hasta):
        ocupados = []
        for e in self._listar(desde, hasta):
            # Eventos marcados como "disponible" (transparent) o cancelados no ocupan horario.
            if e.get("transparency") == "transparent" or e.get("status") == "cancelled":
                continue
            ocupados.append(Evento(self._leer_fecha(e["start"]), self._leer_fecha(e["end"]), e["id"], e.get("summary", "")))
        return ocupados

    def crear_cita(self, inicio, fin, servicio, paciente_nombre, paciente_contacto):
        cuerpo = {
            "summary": f"{servicio} — {paciente_nombre}",
            "description": (
                f"Paciente: {paciente_nombre}\n"
                f"Contacto: {paciente_contacto}\n"
                f"Servicio: {servicio}\n\n"
                "Agendado por el asistente virtual."
            ),
            "start": {"dateTime": inicio.isoformat(), "timeZone": self.zona_nombre},
            "end": {"dateTime": fin.isoformat(), "timeZone": self.zona_nombre},
            "extendedProperties": {
                "private": {
                    "origen": "asistente",
                    "servicio": servicio,
                    "paciente_nombre": paciente_nombre,
                    "paciente_contacto": paciente_contacto,
                }
            },
        }
        evento = self._ejecutar(self._servicio.events().insert(calendarId=self.calendario_id, body=cuerpo))
        return self._a_cita(evento)

    def buscar_citas(self, paciente_contacto, desde):
        eventos = self._listar(desde, privateExtendedProperty=f"paciente_contacto={paciente_contacto}")
        return [self._a_cita(e) for e in eventos if e.get("status") != "cancelled"]

    def obtener_cita(self, cita_id):
        from googleapiclient.errors import HttpError

        try:
            evento = self._servicio.events().get(calendarId=self.calendario_id, eventId=cita_id).execute()
        except HttpError as error:
            if error.resp.status in (404, 410):
                return None
            raise ErrorAgenda(f"Error de Google Calendar: {error}") from error
        if evento.get("status") == "cancelled":
            return None
        return self._a_cita(evento)

    def mover_cita(self, cita_id, nuevo_inicio, nuevo_fin):
        cambios = {
            "start": {"dateTime": nuevo_inicio.isoformat(), "timeZone": self.zona_nombre},
            "end": {"dateTime": nuevo_fin.isoformat(), "timeZone": self.zona_nombre},
        }
        evento = self._ejecutar(
            self._servicio.events().patch(calendarId=self.calendario_id, eventId=cita_id, body=cambios)
        )
        return self._a_cita(evento)

    def cancelar_cita(self, cita_id):
        self._ejecutar(self._servicio.events().delete(calendarId=self.calendario_id, eventId=cita_id))
