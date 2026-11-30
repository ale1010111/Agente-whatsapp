"""Pruebas del paso 4: urgencias, pedidos de persona, conversaciones derivadas y panel de recepción."""

import pytest

from app.agente import reglas

from conftest import ProveedorFalso


# ---------- Detección (sin IA) ----------

@pytest.mark.parametrize(
    "texto",
    [
        "Me sacaron una muela y NO PARA DE SANGRAR",
        "tengo un dolor muy fuerte en la muela",
        "se me hinchó la cara desde ayer",
        "Tengo fiebre y me duele el diente",
        "Mi hijo se cayó y se golpeó la boca, me caí también",
        "tuve un accidente en moto",
        "se me rompió un diente comiendo",
        "Se me cayó el diente de adelante!!",
    ],
)
def test_detecta_urgencias(texto, clinica):
    assert reglas.detectar_urgencia(texto, clinica) is not None


@pytest.mark.parametrize(
    "texto",
    ["¿Cuánto cuesta una limpieza?", "Quiero una cita el martes", "¿Atienden a niños?", "Hola, buenas tardes"],
)
def test_no_confunde_mensajes_normales_con_urgencias(texto, clinica):
    assert reglas.detectar_urgencia(texto, clinica) is None
    assert reglas.detectar_pedido_humano(texto, clinica) is None


@pytest.mark.parametrize(
    "texto",
    ["Quiero hablar con alguien", "humano por favor", "¿Me pasa con la recepcionista?", "necesito hablar con una persona"],
)
def test_detecta_pedido_de_persona(texto, clinica):
    assert reglas.detectar_pedido_humano(texto, clinica) is not None


def test_recepcion_sola_no_es_pedido_de_persona(clinica):
    assert reglas.detectar_pedido_humano("¿A qué hora abre recepción?", clinica) is None


def test_una_persona_sola_no_deriva(clinica):
    assert reglas.detectar_pedido_humano("¿Cuánto cuesta la limpieza para una persona?", clinica) is None


def test_sangrado_de_encias_no_es_urgencia(clinica):
    texto = "Tengo sangrado de encías al cepillarme"
    assert reglas.detectar_urgencia(texto, clinica) is None  # con la lista del YAML
    assert reglas.detectar_urgencia(texto, {}) is None  # con la lista base


def test_la_lista_de_urgencias_sale_del_yaml_si_existe(clinica):
    propia = {**clinica, "palabras_urgencia": ["muela del juicio"]}
    assert reglas.detectar_urgencia("me duele la muela del juicio", propia) == "muela del juicio"
    assert reglas.detectar_urgencia("no para de sangrar", propia) is None  # ya no usa la lista base


def test_confirmaciones():
    assert reglas.es_confirmacion("Sí, confirmo")
    assert reglas.es_confirmacion("dale")
    assert reglas.es_confirmacion("ok perfecto")
    assert not reglas.es_confirmacion("no, mejor otro día")
    assert not reglas.es_confirmacion("el martes a las 9")


# ---------- Agente: urgencias y pedidos de persona ----------

def test_urgencia_responde_fijo_deriva_y_no_llama_a_la_ia(agente, proveedor_falso, clinica):
    respuesta = agente.responder("web-ana", "Me duele, no para de sangrar")

    assert respuesta == reglas.mensaje_urgencia(clinica)
    assert clinica["telefono_recepcion"] in respuesta
    assert proveedor_falso.llamadas == []  # la IA no se usó
    derivacion = agente.historial.obtener_derivacion("web-ana")
    assert derivacion.tipo == "urgencia"
    assert "no para de sangrar" in derivacion.motivo


def test_pedido_de_persona_deriva_sin_ia(agente, proveedor_falso, clinica):
    respuesta = agente.responder("web-ana", "Quiero hablar con una persona")
    assert respuesta == reglas.mensaje_pedido_humano(clinica)
    assert proveedor_falso.llamadas == []
    assert agente.historial.obtener_derivacion("web-ana").tipo == "humano"


def test_el_mensaje_respeta_el_trato(clinica):
    assert "usted" in reglas.mensaje_urgencia(clinica)
    assert "contigo" in reglas.mensaje_urgencia({**clinica, "trato": "tu"})


# ---------- Conversación derivada ----------

def test_derivada_el_agente_avisa_una_vez_y_luego_calla(agente, proveedor_falso, clinica):
    agente.responder("web-ana", "humano")

    primero = agente.responder("web-ana", "¿Hola? ¿Hay alguien?")
    segundo = agente.responder("web-ana", "Sigo esperando")

    assert primero == reglas.mensaje_conversacion_derivada(clinica)
    assert segundo is None
    assert proveedor_falso.llamadas == []
    # Los mensajes del paciente se guardan igual, para que recepción los lea.
    textos = [m["texto"] for m in agente.historial.obtener("web-ana")]
    assert "Sigo esperando" in textos


def test_si_la_ia_deriva_con_la_herramienta_el_agente_tambien_calla(crear_agente):
    from conftest import pedir
    from app.ia.proveedor import RespuestaIA

    proveedor = ProveedorFalso(
        guion=[pedir("derivar_a_recepcion", motivo="Pregunta por implantes"), RespuestaIA(texto="Le paso con recepción.")]
    )
    agente = crear_agente(proveedor)
    assert agente.responder("web-ana", "¿Hacen implantes?") == "Le paso con recepción."
    assert agente.historial.esta_derivada("web-ana")

    agente.responder("web-ana", "ok")  # aviso único
    assert agente.responder("web-ana", "gracias") is None
    assert len(proveedor.llamadas) == 2  # solo las dos vueltas del primer mensaje


def test_devolver_al_agente_vuelve_a_responder(agente, proveedor_falso):
    agente.responder("web-ana", "humano")
    assert agente.historial.devolver_al_agente("web-ana") is True
    assert agente.responder("web-ana", "¿Cuánto cuesta una limpieza?") == "Respuesta de prueba"
    assert len(proveedor_falso.llamadas) == 1


# ---------- Panel de recepción ----------

def test_panel_de_recepcion_carga(cliente):
    r = cliente.get("/recepcion")
    assert r.status_code == 200
    assert "Panel de recepción" in r.text
    assert "Clínica Dental Sonrisa Demo" in r.text


def test_panel_lista_derivadas_y_boton_devolver(cliente, agente):
    cliente.post("/simulador/api/mensaje", json={"usuario_id": "web-ana", "texto": "Se me cayó un diente"})
    cliente.post("/simulador/api/mensaje", json={"usuario_id": "web-luis", "texto": "¿Cuánto cuesta una limpieza?"})

    datos = cliente.get("/recepcion/api/conversaciones").json()["conversaciones"]
    assert [c["usuario_id"] for c in datos] == ["web-ana"]  # solo las derivadas
    assert datos[0]["tipo"] == "urgencia"
    assert datos[0]["hora"]
    assert datos[0]["mensajes"][0]["texto"] == "Se me cayó un diente"

    r = cliente.post("/recepcion/api/devolver", json={"usuario_id": "web-ana"})
    assert r.json() == {"ok": True}
    assert cliente.get("/recepcion/api/conversaciones").json()["conversaciones"] == []

    # Devolver una conversación que no está derivada da 404.
    assert cliente.post("/recepcion/api/devolver", json={"usuario_id": "web-ana"}).status_code == 404


def test_el_simulador_informa_si_la_conversacion_esta_derivada(cliente):
    r = cliente.post("/simulador/api/mensaje", json={"usuario_id": "web-ana", "texto": "quiero hablar con alguien"})
    assert r.json()["derivada"] is True
    cliente.post("/simulador/api/mensaje", json={"usuario_id": "web-ana", "texto": "hola"})  # aviso único
    r = cliente.post("/simulador/api/mensaje", json={"usuario_id": "web-ana", "texto": "hola?"})
    assert r.json() == {"respuesta": None, "derivada": True}
