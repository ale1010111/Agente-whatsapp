"""
Simulador web: un chat estilo WhatsApp en el navegador.

Sirve para probar y mostrar el agente sin tener todavía WhatsApp conectado.
Rutas:
    GET  /simulador                 -> la página del chat
    POST /simulador/api/mensaje     -> recibe un mensaje y devuelve la respuesta del agente
    POST /simulador/api/reiniciar   -> borra la conversación
"""

import json
from functools import lru_cache
from html import escape
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.agenda import crear_agenda
from app.agente.ciclo import Agente
from app.agente.historial import HistorialEnMemoria
from app.agente.prompts import saludo_inicial
from app.config import cargar_clinica, obtener_config
from app.ia.proveedor import crear_proveedor

router = APIRouter(prefix="/simulador", tags=["simulador"])

PLANTILLA = Path(__file__).parent / "plantillas" / "simulador.html"


@lru_cache
def obtener_agente() -> Agente:
    """
    Crea el agente una sola vez (lru_cache) y lo reutiliza en cada mensaje.

    Las pruebas reemplazan esta función por un agente con un proveedor de IA falso.
    """
    config = obtener_config()
    clinica = cargar_clinica(config.clinica_por_defecto)
    historial = HistorialEnMemoria(max_mensajes=config.max_mensajes_historial)
    agenda = crear_agenda(config, clinica.get("zona_horaria", "America/La_Paz"))
    return Agente(crear_proveedor(config), clinica, historial, agenda)


# Modelos de datos: FastAPI valida automáticamente lo que llega del navegador.
class MensajeEntrada(BaseModel):
    usuario_id: str = Field(min_length=1, max_length=100)
    texto: str = Field(min_length=1, max_length=2000)


class Reinicio(BaseModel):
    usuario_id: str = Field(min_length=1, max_length=100)


@router.get("", response_class=HTMLResponse)
def pagina_simulador():
    """Devuelve la página del chat con el nombre de la clínica ya puesto."""
    config = obtener_config()
    clinica = cargar_clinica(config.clinica_por_defecto)
    html = PLANTILLA.read_text(encoding="utf-8")
    html = html.replace("{{NOMBRE_CLINICA}}", escape(clinica["nombre"]))
    html = html.replace("{{CIUDAD_CLINICA}}", escape(clinica.get("ciudad", "")))
    # El saludo va dentro de JavaScript: json.dumps lo deja como texto JS seguro.
    html = html.replace('"{{SALUDO_INICIAL}}"', json.dumps(saludo_inicial(clinica)))
    return HTMLResponse(html)


# Usamos "def" (no "async def"): así FastAPI ejecuta la llamada a la IA en un hilo
# aparte y el servidor puede seguir atendiendo a otros mientras espera.
@router.post("/api/mensaje")
def recibir_mensaje(entrada: MensajeEntrada, agente: Agente = Depends(obtener_agente)):
    respuesta = agente.responder(entrada.usuario_id, entrada.texto.strip())
    # respuesta = None cuando la conversación está en manos de recepción (el agente calla).
    return {"respuesta": respuesta, "derivada": agente.historial.esta_derivada(entrada.usuario_id)}


@router.post("/api/reiniciar")
def reiniciar(entrada: Reinicio, agente: Agente = Depends(obtener_agente)):
    agente.historial.reiniciar(entrada.usuario_id)
    return {"ok": True}
