"""
Fábrica de agentes: un Agente por clínica.

Multiclínica: cada clínica tiene su propio agente (sus datos, su historial, su agenda).
El simulador, WhatsApp y el panel de recepción piden el agente aquí, así todos comparten
el MISMO agente de una clínica: una conversación de WhatsApp aparece en /recepcion igual
que una del simulador.
"""

from functools import lru_cache

from app.agenda import crear_agenda
from app.agente.ciclo import Agente
from app.agente.historial import HistorialEnMemoria
from app.config import cargar_clinica, obtener_config
from app.ia.proveedor import ProveedorIA, crear_proveedor


@lru_cache
def _proveedor() -> ProveedorIA:
    """El proveedor de IA es el mismo para todas las clínicas."""
    return crear_proveedor(obtener_config())


@lru_cache
def obtener_agente_de(id_clinica: str) -> Agente:
    """Crea (una sola vez) y devuelve el agente de una clínica."""
    config = obtener_config()
    clinica = cargar_clinica(id_clinica)
    agenda = crear_agenda(
        config,
        zona_horaria=clinica.get("zona_horaria", "America/La_Paz"),
        # Cada clínica puede tener su propio calendario en el YAML; si no, se usa el del .env.
        calendario_id=clinica.get("google_calendar_id") or None,
    )
    historial = HistorialEnMemoria(max_mensajes=config.max_mensajes_historial)
    return Agente(_proveedor(), clinica, historial, agenda)
