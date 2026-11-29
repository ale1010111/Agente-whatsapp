"""
Punto de entrada del servidor.

FastAPI es el "framework" web: nos deja definir rutas (direcciones como / o /salud)
y qué responde el servidor en cada una. Uvicorn es el programa que lo ejecuta.

Para arrancarlo:
    uvicorn app.main:app --reload
"""

import logging
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.canales import simulador
from app.ia.proveedor import ErrorProveedorIA

# Mensajes de registro (logs) en la consola, útiles para ver errores.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Creamos la aplicación. El título y la versión aparecen en la documentación automática (/docs).
app = FastAPI(
    title="Agente WhatsApp para clínicas dentales",
    version="0.2.0",
)

# Conectamos las rutas del simulador web (/simulador ...).
app.include_router(simulador.router)


@app.exception_handler(ErrorProveedorIA)
def error_de_ia(request: Request, error: ErrorProveedorIA):
    """Si la IA no está bien configurada (por ejemplo, falta la clave), lo explicamos."""
    return JSONResponse(status_code=503, content={"error": str(error)})


@app.get("/")
def inicio():
    """Ruta principal: un saludo simple para saber que el servidor responde."""
    return {
        "mensaje": "Hola, soy el agente de WhatsApp de la clínica Sonrisa Demo.",
        "simulador": "/simulador",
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
