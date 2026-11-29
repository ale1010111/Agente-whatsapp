"""
Historial de conversación en memoria.

Guardamos los últimos mensajes de cada usuario para que el agente recuerde el contexto
("¿y cuánto cuesta?" solo tiene sentido si recuerda de qué servicio hablábamos).

Por ahora vive en la memoria del programa: si reinicias el servidor, se borra.
Más adelante lo pasaremos a la base de datos con SQLAlchemy.
"""

from collections import defaultdict, deque


class HistorialEnMemoria:
    def __init__(self, max_mensajes: int = 20) -> None:
        self.max_mensajes = max_mensajes
        # deque con maxlen descarta solo los mensajes más viejos cuando se llena.
        self._conversaciones: dict[str, deque] = defaultdict(lambda: deque(maxlen=self.max_mensajes))
        # Conversaciones derivadas a recepción: usuario_id -> motivo.
        self._derivadas: dict[str, str] = {}

    def obtener(self, usuario_id: str) -> list[dict]:
        """Devuelve una copia de los mensajes guardados de un usuario."""
        mensajes = list(self._conversaciones[usuario_id])
        # Los modelos esperan que la conversación empiece con un mensaje del usuario.
        while mensajes and mensajes[0]["rol"] != "usuario":
            mensajes.pop(0)
        return mensajes

    def agregar(self, usuario_id: str, rol: str, texto: str) -> None:
        """Agrega un mensaje ("usuario" o "asistente") al historial."""
        self._conversaciones[usuario_id].append({"rol": rol, "texto": texto})

    def reiniciar(self, usuario_id: str) -> None:
        """Borra toda la conversación de un usuario (y su marca de derivación)."""
        self._conversaciones.pop(usuario_id, None)
        self._derivadas.pop(usuario_id, None)

    def marcar_derivada(self, usuario_id: str, motivo: str) -> None:
        """Marca que la conversación pasó a manos de recepción."""
        self._derivadas[usuario_id] = motivo

    def esta_derivada(self, usuario_id: str) -> bool:
        return usuario_id in self._derivadas
