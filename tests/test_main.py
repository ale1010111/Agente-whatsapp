"""Pruebas del paso 1: comprobamos que las rutas / y /salud responden bien."""

from fastapi.testclient import TestClient

from app.main import app

# TestClient simula un navegador sin necesidad de arrancar el servidor.
cliente = TestClient(app)


def test_inicio_responde():
    respuesta = cliente.get("/")
    assert respuesta.status_code == 200
    assert "mensaje" in respuesta.json()


def test_salud_responde_ok():
    respuesta = cliente.get("/salud")
    assert respuesta.status_code == 200
    assert respuesta.json()["estado"] == "ok"
