"""
Piezas compartidas por las pruebas.

La más importante: `ProveedorFalso`, una IA de mentira que responde algo fijo.
Así las pruebas no llaman a Gemini, no gastan cuota y funcionan sin internet.
"""

import pytest
from fastapi.testclient import TestClient

from app.agente.ciclo import Agente
from app.agente.historial import HistorialEnMemoria
from app.canales.simulador import obtener_agente
from app.config import cargar_clinica
from app.ia.proveedor import ErrorProveedorIA, ProveedorIA, RespuestaIA
from app.main import app


class ProveedorFalso(ProveedorIA):
    """Proveedor de IA de prueba: guarda lo que recibe y responde un texto fijo."""

    nombre = "falso"

    def __init__(self, respuesta: str = "Respuesta de prueba", fallar: bool = False) -> None:
        self.respuesta = respuesta
        self.fallar = fallar
        self.llamadas: list[dict] = []  # cada llamada que recibió, para revisarla en las pruebas

    def generar(self, sistema, mensajes, herramientas=None) -> RespuestaIA:
        self.llamadas.append({"sistema": sistema, "mensajes": list(mensajes), "herramientas": herramientas})
        if self.fallar:
            raise ErrorProveedorIA("Fallo simulado")
        return RespuestaIA(texto=self.respuesta)


@pytest.fixture
def clinica():
    return cargar_clinica("sonrisa-demo")


@pytest.fixture
def proveedor_falso():
    return ProveedorFalso()


@pytest.fixture
def agente(proveedor_falso, clinica):
    return Agente(proveedor_falso, clinica, HistorialEnMemoria(max_mensajes=20))


@pytest.fixture
def cliente(agente):
    """Cliente web de prueba cuyo simulador usa el agente con la IA falsa."""
    app.dependency_overrides[obtener_agente] = lambda: agente
    yield TestClient(app)
    app.dependency_overrides.clear()
