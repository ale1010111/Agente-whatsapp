"""
Páginas informativas que Meta pide para publicar la app de WhatsApp:
    GET /privacidad          -> política de privacidad
    GET /eliminacion-datos   -> cómo pedir que se eliminen los datos

Los textos se arman con los datos de la clínica por defecto.
"""

from html import escape
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.config import cargar_clinica, obtener_config

router = APIRouter(tags=["paginas"])

PLANTILLAS = Path(__file__).parent / "plantillas"
ACTUALIZADA = "30 de noviembre de 2026"
# Correo para pedidos de eliminación de datos (aparece en la página pública).
CORREO_DATOS = "alexsalinas.200q@gmail.com"


def _pagina(nombre_plantilla: str) -> HTMLResponse:
    clinica = cargar_clinica(obtener_config().clinica_por_defecto)
    reemplazos = {
        "{{NOMBRE_CLINICA}}": clinica["nombre"],
        "{{CIUDAD}}": clinica.get("ciudad", ""),
        "{{DIRECCION}}": clinica.get("direccion", ""),
        "{{TELEFONO}}": clinica.get("telefono_recepcion", ""),
        "{{CORREO}}": clinica.get("correo_datos", CORREO_DATOS),
        "{{ACTUALIZADA}}": ACTUALIZADA,
    }
    html = (PLANTILLAS / nombre_plantilla).read_text(encoding="utf-8")
    for clave, valor in reemplazos.items():
        html = html.replace(clave, escape(str(valor)))
    return HTMLResponse(html)


@router.get("/privacidad", response_class=HTMLResponse)
def privacidad():
    return _pagina("privacidad.html")


@router.get("/eliminacion-datos", response_class=HTMLResponse)
def eliminacion_datos():
    return _pagina("eliminacion-datos.html")
