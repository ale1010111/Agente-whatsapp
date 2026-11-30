"""
El "cerebro" del agente: recibe un mensaje y devuelve la respuesta.

Orden en que se procesa cada mensaje:

    0. ¿La conversación está en manos de recepción?  -> el agente NO responde
       (solo avisa una vez que recepción le atenderá).
    1. ¿Es una urgencia?                -> mensaje fijo + derivar. Sin IA.
    2. ¿Pide hablar con una persona?    -> mensaje fijo + derivar. Sin IA.
    3. Si no, el ciclo con la IA (máximo 5 vueltas):
         a. Enviamos al modelo: instrucciones + historial + mensaje + herramientas.
         b. Si responde con TEXTO -> esa es la respuesta. Fin.
         c. Si pide HERRAMIENTAS -> las ejecutamos, le damos los resultados y volvemos a (a).

Los pasos 0, 1 y 2 son "reglas fijas": viven en el código (app/agente/reglas.py),
así no dependen de que el modelo obedezca el prompt.
"""

import logging
from datetime import datetime
from typing import Callable

from app.agenda.disponibilidad import zona_de
from app.agenda.interfaz import AdaptadorAgenda
from app.agente import reglas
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

    def _guardar(self, usuario_id: str, texto_paciente: str, respuesta: str | None, ahora: datetime) -> None:
        self.historial.agregar(usuario_id, "usuario", texto_paciente, ahora)
        if respuesta:
            self.historial.agregar(usuario_id, "asistente", respuesta, ahora)

    def responder(self, usuario_id: str, texto: str) -> str | None:
        """
        Procesa el mensaje de un usuario y devuelve la respuesta del agente.

        Devuelve None cuando el agente no debe responder (conversación en manos de recepción).
        """
        ahora = self.reloj()

        # --- 0. Conversación derivada: el agente calla ---
        derivacion = self.historial.obtener_derivacion(usuario_id)
        if derivacion:
            respuesta = None
            if not derivacion.aviso_enviado:
                respuesta = reglas.mensaje_conversacion_derivada(self.clinica)
                derivacion.aviso_enviado = True
            # Guardamos el mensaje igual, para que recepción lo vea en el panel.
            self._guardar(usuario_id, texto, respuesta, ahora)
            return respuesta

        # --- 1. Urgencia: respuesta fija, sin IA ---
        urgencia = reglas.detectar_urgencia(texto, self.clinica)
        if urgencia:
            log.warning("URGENCIA detectada (%s) | usuario=%s", urgencia, usuario_id)
            self.historial.marcar_derivada(usuario_id, f"Urgencia: «{urgencia}»", tipo="urgencia", hora=ahora)
            respuesta = reglas.mensaje_urgencia(self.clinica)
            self._guardar(usuario_id, texto, respuesta, ahora)
            return respuesta

        # --- 2a. Pide eliminar sus datos ("ELIMINAR MIS DATOS"): lo atiende recepción ---
        if reglas.detectar_pedido_eliminacion(texto):
            log.warning("PEDIDO DE ELIMINACIÓN DE DATOS | usuario=%s", usuario_id)
            self.historial.marcar_derivada(usuario_id, "Pidió eliminar sus datos", tipo="otro", hora=ahora)
            respuesta = reglas.mensaje_eliminacion_datos(self.clinica)
            self._guardar(usuario_id, texto, respuesta, ahora)
            return respuesta

        # --- 2b. Pide una persona: respuesta fija, sin IA ---
        pedido = reglas.detectar_pedido_humano(texto, self.clinica)
        if pedido:
            log.warning("PEDIDO DE HUMANO (%s) | usuario=%s", pedido, usuario_id)
            self.historial.marcar_derivada(usuario_id, "Pidió hablar con una persona", tipo="humano", hora=ahora)
            respuesta = reglas.mensaje_pedido_humano(self.clinica)
            self._guardar(usuario_id, texto, respuesta, ahora)
            return respuesta

        # --- 3. Ciclo con la IA ---
        return self._responder_con_ia(usuario_id, texto, ahora)

    def _responder_con_ia(self, usuario_id: str, texto: str, ahora: datetime) -> str:
        # El prompt se arma en cada mensaje para incluir la fecha y hora actual.
        sistema = construir_prompt_sistema(self.clinica, ahora)
        mensajes = self.historial.obtener(usuario_id)
        ultimo_asistente = next((m["texto"] for m in reversed(mensajes) if m["rol"] == "asistente"), "")
        contexto = ContextoHerramientas(
            self.clinica, self.agenda, self.historial, usuario_id, self.reloj,
            ultimo_mensaje_asistente=ultimo_asistente, mensaje_paciente=texto,
        )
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
            self.historial.marcar_derivada(usuario_id, "El agente no logró resolver la consulta", tipo="otro", hora=ahora)
            texto_respuesta = MENSAJE_LIMITE_VUELTAS

        texto_respuesta = texto_respuesta or MENSAJE_ERROR

        # En el historial guardamos solo el texto (lo que vio el paciente).
        self._guardar(usuario_id, texto, texto_respuesta, ahora)
        return texto_respuesta
