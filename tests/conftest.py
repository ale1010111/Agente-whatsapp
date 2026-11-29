"""
Piezas compartidas por las pruebas.

- `ProveedorFalso`: una IA de mentira. Responde lo que le digamos (texto o pedidos de
  herramientas), así las pruebas no llaman a Gemini, no gastan cuota y funcionan sin internet.
- La agenda en memoria y un reloj fijo, para que los resultados no dependan del día de hoy.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.agenda.memoria import AgendaEnMemoria
from app.agente.ciclo import Agente
from app.agente.historial import HistorialEnMemoria
from app.canales.simulador import obtener_agente
from app.config import cargar_clinica
from app.ia.proveedor import ErrorProveedorIA, LlamadaHerramienta, ProveedorIA, RespuestaIA
from app.main import app

ZONA = ZoneInfo("America/La_Paz")
# "Hoy" en las pruebas: lunes 30 de noviembre de 2026, 07:00 en Bolivia.
AHORA = datetime(2026, 11, 30, 7, 0, tzinfo=ZONA)


def pedir(nombre: str, **argumentos) -> RespuestaIA:
    """Atajo: una respuesta del modelo que pide usar una herramienta."""
    return RespuestaIA(texto="", llamadas=[LlamadaHerramienta(id=f"id-{nombre}", nombre=nombre, argumentos=argumentos)])


class ProveedorFalso(ProveedorIA):
    """
    Proveedor de IA de prueba.

    - Devuelve, en orden, las respuestas de `guion` (texto o pedidos de herramientas).
    - Cuando el guion se acaba, responde siempre `respuesta`.
    - Guarda cada llamada que recibe para revisarla en las pruebas.
    """

    nombre = "falso"

    def __init__(self, respuesta: str = "Respuesta de prueba", guion=None, fallar: bool = False) -> None:
        self.respuesta = respuesta
        self.guion = list(guion or [])
        self.fallar = fallar
        self.llamadas: list[dict] = []

    def generar(self, sistema, mensajes, herramientas=None) -> RespuestaIA:
        self.llamadas.append({"sistema": sistema, "mensajes": list(mensajes), "herramientas": herramientas})
        if self.fallar:
            raise ErrorProveedorIA("Fallo simulado")
        if self.guion:
            return self.guion.pop(0)
        return RespuestaIA(texto=self.respuesta)


@pytest.fixture
def clinica():
    return cargar_clinica("sonrisa-demo")


@pytest.fixture
def agenda():
    return AgendaEnMemoria()


@pytest.fixture
def proveedor_falso():
    return ProveedorFalso()


@pytest.fixture
def crear_agente(clinica, agenda):
    """Fábrica: crea un agente con la IA falsa que le pasemos, agenda en memoria y reloj fijo."""

    def _crear(proveedor: ProveedorIA) -> Agente:
        return Agente(proveedor, clinica, HistorialEnMemoria(max_mensajes=20), agenda, reloj=lambda: AHORA)

    return _crear


@pytest.fixture
def agente(crear_agente, proveedor_falso):
    return crear_agente(proveedor_falso)


@pytest.fixture
def cliente(agente):
    """Cliente web de prueba cuyo simulador usa el agente con la IA falsa."""
    app.dependency_overrides[obtener_agente] = lambda: agente
    yield TestClient(app)
    app.dependency_overrides.clear()
