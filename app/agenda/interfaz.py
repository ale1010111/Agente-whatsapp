"""
Interfaz del "adaptador de agenda".

Igual que con la IA, el agente no sabe dónde se guardan las citas. Solo conoce
esta clase base. Hoy hay dos implementaciones:
- AgendaEnMemoria (app/agenda/memoria.py): para pruebas y para usar el simulador sin Google.
- AgendaGoogleCalendar (app/agenda/google_calendar.py): la agenda real.

Mañana podríamos sumar otra (por ejemplo, el sistema propio de una clínica) sin tocar el agente.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass
class Evento:
    """Un bloque ocupado del calendario (una cita u otro evento cualquiera)."""

    inicio: datetime
    fin: datetime
    id: str = ""
    titulo: str = ""


@dataclass
class Cita:
    """Una cita agendada por el agente, con los datos del paciente."""

    id: str
    inicio: datetime
    fin: datetime
    servicio: str
    paciente_nombre: str
    paciente_contacto: str  # teléfono de WhatsApp o id del usuario del simulador


class ErrorAgenda(Exception):
    """Error al leer o escribir en la agenda (sin permisos, sin red, cita inexistente...)."""


class AdaptadorAgenda(ABC):
    """Contrato que debe cumplir cualquier agenda."""

    @abstractmethod
    def listar_eventos(self, desde: datetime, hasta: datetime) -> list[Evento]:
        """Todos los bloques ocupados entre dos momentos (citas y otros eventos)."""

    @abstractmethod
    def crear_cita(
        self, inicio: datetime, fin: datetime, servicio: str, paciente_nombre: str, paciente_contacto: str
    ) -> Cita:
        """Guarda una cita nueva y la devuelve con su id."""

    @abstractmethod
    def buscar_citas(self, paciente_contacto: str, desde: datetime) -> list[Cita]:
        """Citas futuras de un paciente, ordenadas por fecha."""

    @abstractmethod
    def obtener_cita(self, cita_id: str) -> Cita | None:
        """Una cita por su id (o None si no existe)."""

    @abstractmethod
    def mover_cita(self, cita_id: str, nuevo_inicio: datetime, nuevo_fin: datetime) -> Cita:
        """Cambia la fecha y hora de una cita."""

    @abstractmethod
    def cancelar_cita(self, cita_id: str) -> None:
        """Elimina una cita de la agenda."""
