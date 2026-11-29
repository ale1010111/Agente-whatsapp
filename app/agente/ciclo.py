"""
El "cerebro" del agente: recibe un mensaje y devuelve la respuesta.

En este paso 2 es simple: historial + mensaje nuevo -> modelo -> respuesta.
En los pasos 3 y 4 aquí irá el ciclo modelo -> herramienta -> modelo (máximo 5 vueltas)
y las reglas fijas (urgencias, derivación a recepción).
"""

import logging

from app.agente.historial import HistorialEnMemoria
from app.agente.prompts import construir_prompt_sistema
from app.ia.proveedor import ErrorProveedorIA, ProveedorIA

log = logging.getLogger(__name__)

MENSAJE_ERROR = (
    "Disculpa, tuve un problema técnico y no pude responder 🙏. "
    "Intenta de nuevo en un momento o llama a recepción."
)


class Agente:
    def __init__(self, proveedor: ProveedorIA, clinica: dict, historial: HistorialEnMemoria) -> None:
        self.proveedor = proveedor
        self.clinica = clinica
        self.historial = historial
        self.prompt_sistema = construir_prompt_sistema(clinica)

    def responder(self, usuario_id: str, texto: str) -> str:
        """Procesa el mensaje de un usuario y devuelve la respuesta del agente."""
        mensajes = self.historial.obtener(usuario_id)
        mensajes.append({"rol": "usuario", "texto": texto})

        try:
            respuesta = self.proveedor.generar(self.prompt_sistema, mensajes)
            texto_respuesta = respuesta.texto or MENSAJE_ERROR
        except ErrorProveedorIA:
            log.exception("No se pudo obtener respuesta de la IA")
            # No guardamos este intercambio, así el usuario puede reintentar limpio.
            return MENSAJE_ERROR

        # Guardamos ambos mensajes solo si todo salió bien.
        self.historial.agregar(usuario_id, "usuario", texto)
        self.historial.agregar(usuario_id, "asistente", texto_respuesta)
        return texto_respuesta
