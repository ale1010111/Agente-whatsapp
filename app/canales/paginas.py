"""
Páginas informativas. Por ahora: la política de privacidad (/privacidad).

Meta pide una URL de política de privacidad para publicar la app de WhatsApp.
El texto se arma con los datos de la clínica por defecto.
"""

from html import escape
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.config import cargar_clinica, obtener_config

router = APIRouter(tags=["paginas"])

PLANTILLA = Path(__file__).parent / "plantillas" / "privacidad.html"
ACTUALIZADA = "30 de noviembre de 2026"


@router.get("/privacidad", response_class=HTMLResponse)
def privacidad():
    clinica = cargar_clinica(obtener_config().clinica_por_defecto)
    reemplazos = {
        "{{NOMBRE_CLINICA}}": clinica["nombre"],
        "{{CIUDAD}}": clinica.get("ciudad", ""),
        "{{DIRECCION}}": clinica.get("direccion", ""),
        "{{TELEFONO}}": clinica.get("telefono_recepcion", ""),
        "{{ACTUALIZADA}}": ACTUALIZADA,
    }
    html = PLANTILLA.read_text(encoding="utf-8")
    for clave, valor in reemplazos.items():
        html = html.replace(clave, escape(str(valor)))
    return HTMLResponse(html)
