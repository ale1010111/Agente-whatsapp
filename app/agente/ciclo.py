"""
El "cerebro" del agente: recibe un mensaje y devuelve la respuesta.

El ciclo funciona así (máximo 5 vueltas):

    1. Enviamos al modelo: instrucciones + historial + mensaje nuevo + lista de herramientas.
    2. Si el modelo responde con TEXTO -> esa es la respuesta para el paciente. Fin.
    3. Si el modelo pide HERRAMIENTAS -> las ejecutamos, le devolvemos los resultados
       y volvemos al paso 1 para que con esa información responda (o pida otra herramienta).

El límite de vueltas evita que un modelo confundido se quede pidiendo herramientas sin parar.
"""

import logging
from datetime import datetime
from typing import Callable

from app.agenda.disponibilidad import zona_de
from app.agenda.interfaz import AdaptadorAgenda
from app.agente.herramientas import ContextoHerramientas, definir_herramientas, ejecutar_herramienta
from app.agente.historial import HistorialEnMemoria
from app.agente.prompts import construir_prompt_sistema
from app.ia.proveedor import ErrorProveedorIA, ProveedorIA

log = logging.getLogger(__name__)

MAX_VUELTAS = 5

MENSAJE_ERROR = (
    "Disculpe, tuve un problema técnico y no pude responder 🙏. "
    "Intente de nuevo en un momento o comuníquese con recepción."
)
MENSAJE_LIMITE_VUELTAS = (
    "Disculpe, no logré resolver su consulta por este medio. "
    "Le paso con recepción para que le ayuden 🙏."
)


class Agente:
    def __init__(
        self,
        proveedor: ProveedorIA,
        clinica: dict,
        historial: HistorialEnMemoria,
        agenda: AdaptadorAgenda,
        reloj: Callable[[], datetime] | None = None,
    ) -> None:
        self.proveedor = proveedor
        self.clinica = clinica
        self.historial = historial
        self.agenda = agenda
        # "reloj" devuelve la fecha y hora actual. Las pruebas lo reemplazan por una fecha fija.
        self.reloj = reloj or (lambda: datetime.now(zona_de(clinica)))
        self.herramientas = definir_herramientas(clinica)

    def responder(self, usuario_id: str, texto: str) -> str:
        """Procesa el mensaje de un usuario y devuelve la respuesta del agente."""
        ahora = self.reloj()
        # El prompt se arma en cada mensaje para incluir la fecha y hora actual.
        sistema = construir_prompt_sistema(self.clinica, ahora)
        contexto = ContextoHerramientas(self.clinica, self.agenda, self.historial, usuario_id, self.reloj)

        mensajes = self.historial.obtener(usuario_id)
        mensajes.append({"rol": "usuario", "texto": texto})

        texto_respuesta = None
        try:
            for vuelta in range(1, MAX_VUELTAS + 1):
                respuesta = self.proveedor.generar(sistema, mensajes, self.herramientas)

                if not respuesta.llamadas:
                    texto_respuesta = respuesta.texto
                    break

                # El modelo pidió herramientas: guardamos su pedido y ejecutamos cada una.
                mensajes.append(respuesta.como_mensaje())
                for llamada in respuesta.llamadas:
                    resultado = ejecutar_herramienta(llamada.nombre, llamada.argumentos, contexto)
                    log.info("Vuelta %s | %s(%s) -> %s", vuelta, llamada.nombre, llamada.argumentos, resultado)
                    mensajes.append(
                        {"rol": "herramienta", "id": llamada.id, "nombre": llamada.nombre, "resultado": resultado}
                    )
        except ErrorProveedorIA:
            log.exception("No se pudo obtener respuesta de la IA")
            # No guardamos este intercambio, así el usuario puede reintentar limpio.
            return MENSAJE_ERROR

        if texto_respuesta is None:
            # Se acabaron las vueltas sin una respuesta final: derivamos a recepción.
            log.warning("Límite de %s vueltas alcanzado para %s", MAX_VUELTAS, usuario_id)
            self.historial.marcar_derivada(usuario_id, "Límite de vueltas del agente")
            texto_respuesta = MENSAJE_LIMITE_VUELTAS

        texto_respuesta = texto_respuesta or MENSAJE_ERROR

        # En el historial guardamos solo el texto (lo que vio el paciente).
        # Los pasos intermedios con herramientas se vuelven a consultar si hacen falta.
        self.historial.agregar(usuario_id, "usuario", texto)
        self.historial.agregar(usuario_id, "asistente", texto_respuesta)
        return texto_respuesta
