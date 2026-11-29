"""
Agenda en memoria: guarda las citas en un diccionario de Python.

Sirve para las pruebas y para usar el simulador sin conectar Google.
Si reinicias el servidor, las citas se borran.
"""

import uuid
from datetime import datetime

from app.agenda.interfaz import AdaptadorAgenda, Cita, ErrorAgenda, Evento


class AgendaEnMemoria(AdaptadorAgenda):
    def __init__(self) -> None:
        self.citas: dict[str, Cita] = {}
        # Otros eventos que ocupan horario (reuniones, feriados...). Útil en pruebas.
        self.otros_eventos: list[Evento] = []

    def bloquear(self, inicio: datetime, fin: datetime, titulo: str = "Ocupado") -> None:
        """Agrega un evento que no es una cita (por ejemplo, una reunión del odontólogo)."""
        self.otros_eventos.append(Evento(inicio=inicio, fin=fin, id=uuid.uuid4().hex, titulo=titulo))

    def listar_eventos(self, desde, hasta):
        eventos = [Evento(c.inicio, c.fin, c.id, c.servicio) for c in self.citas.values()]
        eventos += self.otros_eventos
        # Nos quedamos con los que se cruzan con el rango pedido.
        return sorted((e for e in eventos if e.inicio < hasta and e.fin > desde), key=lambda e: e.inicio)

    def crear_cita(self, inicio, fin, servicio, paciente_nombre, paciente_contacto):
        cita = Cita(uuid.uuid4().hex[:10], inicio, fin, servicio, paciente_nombre, paciente_contacto)
        self.citas[cita.id] = cita
        return cita

    def buscar_citas(self, paciente_contacto, desde):
        return sorted(
            (c for c in self.citas.values() if c.paciente_contacto == paciente_contacto and c.fin > desde),
            key=lambda c: c.inicio,
        )

    def obtener_cita(self, cita_id):
        return self.citas.get(cita_id)

    def mover_cita(self, cita_id, nuevo_inicio, nuevo_fin):
        cita = self.citas.get(cita_id)
        if not cita:
            raise ErrorAgenda(f"No existe la cita {cita_id}")
        cita.inicio, cita.fin = nuevo_inicio, nuevo_fin
        return cita

    def cancelar_cita(self, cita_id):
        if self.citas.pop(cita_id, None) is None:
            raise ErrorAgenda(f"No existe la cita {cita_id}")
