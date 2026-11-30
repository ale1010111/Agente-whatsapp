"""
Panel de recepción (demo).

Muestra las conversaciones que el agente pasó a recepción: motivo, hora y últimos
mensajes. Con el botón "Devolver al agente", el asistente vuelve a responder.

Rutas:
    GET  /recepcion                      -> la página del panel
    GET  /recepcion/api/conversaciones   -> datos de las conversaciones derivadas (JSON)
    POST /recepcion/api/devolver         -> devuelve una conversación al agente
"""

from html import escape
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.agenda.disponibilidad import zona_de
from app.agente.ciclo import Agente
from app.canales.simulador import obtener_agente
from app.config import cargar_clinica, obtener_config

router = APIRouter(prefix="/recepcion", tags=["recepcion"])

PLANTILLA = Path(__file__).parent / "plantillas" / "recepcion.html"
MENSAJES_A_MOSTRAR = 6


class Devolucion(BaseModel):
    usuario_id: str = Field(min_length=1, max_length=100)


@router.get("", response_class=HTMLResponse)
def pagina_recepcion():
    clinica = cargar_clinica(obtener_config().clinica_por_defecto)
    html = PLANTILLA.read_text(encoding="utf-8")
    html = html.replace("{{NOMBRE_CLINICA}}", escape(clinica["nombre"]))
    html = html.replace("{{TELEFONO}}", escape(clinica.get("telefono_recepcion", "")))
    return HTMLResponse(html)


@router.get("/api/conversaciones")
def conversaciones(agente: Agente = Depends(obtener_agente)):
    """Conversaciones derivadas, de la más reciente a la más antigua, con sus últimos mensajes."""
    zona = zona_de(agente.clinica)
    resultado = []
    for d in agente.historial.listar_derivadas():
        mensajes = agente.historial.obtener(d.usuario_id)[-MENSAJES_A_MOSTRAR:]
        resultado.append(
            {
                "usuario_id": d.usuario_id,
                "motivo": d.motivo,
                "tipo": d.tipo,
                "hora": d.hora.astimezone(zona).strftime("%H:%M"),
                "hora_iso": d.hora.isoformat(),
                "mensajes": [
                    {
                        "rol": m["rol"],
                        "texto": m["texto"],
                        "hora": m["hora"].astimezone(zona).strftime("%H:%M") if m.get("hora") else "",
                    }
                    for m in mensajes
                ],
            }
        )
    return {"conversaciones": resultado}


@router.post("/api/devolver")
def devolver(entrada: Devolucion, agente: Agente = Depends(obtener_agente)):
    """Recepción devuelve la conversación: el agente vuelve a responder al paciente."""
    if not agente.historial.devolver_al_agente(entrada.usuario_id):
        raise HTTPException(status_code=404, detail="Esa conversación no está derivada.")
    return {"ok": True}
