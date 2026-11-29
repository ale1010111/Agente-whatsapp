"""
Punto de entrada del servidor.

FastAPI es el "framework" web: nos deja definir rutas (direcciones como / o /salud)
y qué responde el servidor en cada una. Uvicorn es el programa que lo ejecuta.

Para arrancarlo:
    uvicorn app.main:app --reload
"""

from datetime import datetime, timezone

from fastapi import FastAPI

# Creamos la aplicación. El título y la versión aparecen en la documentación automática (/docs).
app = FastAPI(
    title="Agente WhatsApp para clínicas dentales",
    version="0.1.0",
)


@app.get("/")
def inicio():
    """Ruta principal: un saludo simple para saber que el servidor responde."""
    return {
        "mensaje": "Hola, soy el agente de WhatsApp de la clínica Sonrisa Demo.",
        "documentacion": "/docs",
    }


@app.get("/salud")
def salud():
    """
    Ruta de "salud" (health check).

    Sirve para que nosotros, o un servicio externo, comprobemos rápidamente
    que el servidor está vivo. Devuelve "ok" y la hora actual en UTC.
    """
    return {
        "estado": "ok",
        "hora_utc": datetime.now(timezone.utc).isoformat(),
    }
