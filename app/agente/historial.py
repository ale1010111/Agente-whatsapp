"""
Historial de conversación en memoria.

Guardamos los últimos mensajes de cada usuario para que el agente recuerde el contexto
("¿y cuánto cuesta?" solo tiene sentido si recuerda de qué servicio hablábamos).

También guardamos si una conversación está "derivada" a recepción: en ese caso el
agente deja de responder hasta que recepción la devuelva.

Por ahora vive en la memoria del programa: si reinicias el servidor, se borra.
Más adelante lo pasaremos a la base de datos con SQLAlchemy.
"""

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class Derivacion:
    """Una conversación que pasó a manos de recepción."""

    usuario_id: str
    motivo: str
    tipo: str  # "urgencia", "humano" u "otro" (para el color en el panel)
    hora: datetime
    aviso_enviado: bool = False  # ¿ya le dijimos al paciente que recepción lo atenderá?


class HistorialEnMemoria:
    def __init__(self, max_mensajes: int = 20) -> None:
        self.max_mensajes = max_mensajes
        # deque con maxlen descarta solo los mensajes más viejos cuando se llena.
        self._conversaciones: dict[str, deque] = defaultdict(lambda: deque(maxlen=self.max_mensajes))
        self._derivadas: dict[str, Derivacion] = {}

    # ----- Mensajes -----

    def obtener(self, usuario_id: str) -> list[dict]:
        """Devuelve una copia de los mensajes guardados de un usuario."""
        mensajes = [dict(m) for m in self._conversaciones.get(usuario_id, [])]
        # Los modelos esperan que la conversación empiece con un mensaje del usuario.
        while mensajes and mensajes[0]["rol"] != "usuario":
            mensajes.pop(0)
        return mensajes

    def agregar(self, usuario_id: str, rol: str, texto: str, hora: datetime | None = None) -> None:
        """Agrega un mensaje ("usuario" o "asistente") al historial, con su hora."""
        hora = hora or datetime.now(timezone.utc)
        self._conversaciones[usuario_id].append({"rol": rol, "texto": texto, "hora": hora})

    def reiniciar(self, usuario_id: str) -> None:
        """Borra toda la conversación de un usuario (y su derivación)."""
        self._conversaciones.pop(usuario_id, None)
        self._derivadas.pop(usuario_id, None)

    # ----- Derivaciones a recepción -----

    def marcar_derivada(self, usuario_id: str, motivo: str, tipo: str = "otro", hora: datetime | None = None) -> None:
        """Marca que la conversación pasó a manos de recepción (si ya lo estaba, no cambia nada)."""
        if usuario_id not in self._derivadas:
            self._derivadas[usuario_id] = Derivacion(usuario_id, motivo, tipo, hora or datetime.now(timezone.utc))

    def esta_derivada(self, usuario_id: str) -> bool:
        return usuario_id in self._derivadas

    def obtener_derivacion(self, usuario_id: str) -> Derivacion | None:
        return self._derivadas.get(usuario_id)

    def listar_derivadas(self) -> list[Derivacion]:
        """Todas las conversaciones derivadas, de la más reciente a la más antigua."""
        return sorted(self._derivadas.values(), key=lambda d: d.hora, reverse=True)

    def devolver_al_agente(self, usuario_id: str) -> bool:
        """Recepción devuelve la conversación: el agente vuelve a responder. True si estaba derivada."""
        return self._derivadas.pop(usuario_id, None) is not None
