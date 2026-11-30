"""Pruebas del paso 2: configuración, prompt, historial, agente y simulador."""

from app.agente.historial import HistorialEnMemoria
from app.agente.prompts import construir_prompt_sistema
from app.config import Config, listar_clinicas
from app.ia.proveedor import ErrorProveedorIA, ProveedorClaude, ProveedorGemini, crear_proveedor

from conftest import ProveedorFalso


# ---------- Configuración de la clínica ----------

def test_la_clinica_demo_esta_configurada(clinica):
    assert "sonrisa-demo" in listar_clinicas()
    assert clinica["nombre"] == "Clínica Dental Sonrisa Demo"
    assert len(clinica["servicios"]) >= 8
    assert len(clinica["preguntas_frecuentes"]) >= 10
    for servicio in clinica["servicios"]:
        assert servicio["precio"] > 0
        assert servicio["duracion_min"] > 0


# ---------- Prompt ----------

def test_el_prompt_incluye_los_datos_de_la_clinica(clinica):
    from conftest import AHORA

    prompt = construir_prompt_sistema(clinica, AHORA)
    assert "lunes 30 de noviembre de 2026, 07:00" in prompt
    assert "martes 1 de diciembre de 2026 = 2026-12-01" in prompt
    assert clinica["nombre"] in prompt
    assert "Limpieza dental" in prompt
    assert "200 Bs" in prompt
    assert "Nunca inventes precios" in prompt
    assert "diagnósticos" in prompt


def test_el_prompt_respeta_el_trato_de_la_clinica(clinica):
    from app.agente.prompts import saludo_inicial

    assert clinica["trato"] == "usted"
    assert '"usted"' in construir_prompt_sistema(clinica)
    assert "le puedo ayudar" in saludo_inicial(clinica)

    clinica_tu = {**clinica, "trato": "tú"}
    assert '"tú"' in construir_prompt_sistema(clinica_tu)
    assert "te puedo ayudar" in saludo_inicial(clinica_tu)


def test_los_datos_de_contacto_de_la_demo_son_ficticios(clinica):
    assert clinica["telefono_recepcion"] == "+591 3 000 0000"
    assert clinica["whatsapp"] == "+591 70000000"
    assert "ejemplo" in clinica["direccion"].lower()


# ---------- Historial ----------

def test_el_historial_guarda_solo_los_ultimos_mensajes():
    historial = HistorialEnMemoria(max_mensajes=4)
    for i in range(6):
        historial.agregar("ana", "usuario" if i % 2 == 0 else "asistente", f"mensaje {i}")
    mensajes = historial.obtener("ana")
    assert [m["texto"] for m in mensajes] == ["mensaje 2", "mensaje 3", "mensaje 4", "mensaje 5"]


def test_el_historial_separa_usuarios_y_se_reinicia():
    historial = HistorialEnMemoria()
    historial.agregar("ana", "usuario", "hola")
    historial.agregar("luis", "usuario", "buenas")
    historial.reiniciar("ana")
    assert historial.obtener("ana") == []
    assert historial.obtener("luis")[0]["texto"] == "buenas"


# ---------- Agente ----------

def test_el_agente_recuerda_la_conversacion(agente, proveedor_falso):
    agente.responder("ana", "¿Cuánto cuesta una limpieza?")
    agente.responder("ana", "¿Y una curación?")

    ultima = proveedor_falso.llamadas[-1]["mensajes"]
    assert [m["texto"] for m in ultima] == [
        "¿Cuánto cuesta una limpieza?",
        "Respuesta de prueba",
        "¿Y una curación?",
    ]


def test_si_la_ia_falla_el_agente_responde_amablemente_y_no_guarda(crear_agente):
    from app.agente.ciclo import MENSAJE_ERROR

    agente = crear_agente(ProveedorFalso(fallar=True))
    assert agente.responder("ana", "hola") == MENSAJE_ERROR
    assert agente.historial.obtener("ana") == []


# ---------- Fábrica de proveedores ----------

def _config(**valores) -> Config:
    config = Config()
    for clave, valor in valores.items():
        setattr(config, clave, valor)
    return config


def test_la_fabrica_elige_el_proveedor_segun_la_configuracion():
    assert isinstance(crear_proveedor(_config(proveedor_ia="gemini", gemini_api_key="x")), ProveedorGemini)
    assert isinstance(crear_proveedor(_config(proveedor_ia="claude", anthropic_api_key="x")), ProveedorClaude)


def test_la_fabrica_avisa_si_falta_la_clave_o_el_proveedor_es_invalido():
    import pytest

    with pytest.raises(ErrorProveedorIA, match="GEMINI_API_KEY"):
        crear_proveedor(_config(proveedor_ia="gemini", gemini_api_key=""))
    with pytest.raises(ErrorProveedorIA, match="no es válido"):
        crear_proveedor(_config(proveedor_ia="otro"))


# ---------- Simulador web ----------

def test_la_pagina_del_simulador_carga(cliente):
    respuesta = cliente.get("/simulador")
    assert respuesta.status_code == 200
    assert "Clínica Dental Sonrisa Demo" in respuesta.text


def test_el_simulador_responde_y_se_reinicia(cliente, agente):
    r = cliente.post("/simulador/api/mensaje", json={"usuario_id": "web-1", "texto": "Hola"})
    assert r.status_code == 200
    assert r.json() == {"respuesta": "Respuesta de prueba", "derivada": False}
    assert len(agente.historial.obtener("web-1")) == 2

    r = cliente.post("/simulador/api/reiniciar", json={"usuario_id": "web-1"})
    assert r.json() == {"ok": True}
    assert agente.historial.obtener("web-1") == []


def test_el_simulador_rechaza_mensajes_vacios(cliente):
    r = cliente.post("/simulador/api/mensaje", json={"usuario_id": "web-1", "texto": ""})
    assert r.status_code == 422
