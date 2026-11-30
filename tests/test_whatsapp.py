"""
Pruebas del paso 5: webhook de WhatsApp.

Usamos mensajes con la misma forma que los ejemplos de la documentación de Meta,
y un cliente de envío FALSO: las pruebas nunca llaman a la Graph API real.
"""

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app.agente import reglas
from app.canales.simulador import obtener_agente
from app.canales.whatsapp import CanalWhatsApp, formatear_para_whatsapp, obtener_canal, verificar_firma
from app.config import Config
from app.main import app

SECRETO = "secreto-de-prueba"
VERIFY_TOKEN = "token-de-verificacion"
NUMERO_CLINICA = "111222333"  # phone_number_id de la clínica de prueba
PACIENTE = "59171234567"


class ClienteFalso:
    """Reemplaza a ClienteWhatsApp: guarda lo que "enviaría" en vez de llamar a Meta."""

    def __init__(self):
        self.enviados: list[dict] = []
        self.leidos: list[str] = []

    def enviar_texto(self, phone_number_id, para, texto):
        self.enviados.append({"phone_number_id": phone_number_id, "para": para, "texto": texto})

    def marcar_leido(self, phone_number_id, message_id):
        self.leidos.append(message_id)


# ---------- Mensajes de ejemplo (formato de Meta) ----------

def _envoltorio(valor: dict) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "WABA_ID", "changes": [{"field": "messages", "value": valor}]}],
    }


def mensaje_texto(texto: str, mensaje_id: str = "wamid.TEXTO1", numero: str = NUMERO_CLINICA) -> dict:
    return _envoltorio(
        {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "15550001111", "phone_number_id": numero},
            "contacts": [{"profile": {"name": "Ana Rojas"}, "wa_id": PACIENTE}],
            "messages": [
                {"from": PACIENTE, "id": mensaje_id, "timestamp": "1764470000", "type": "text", "text": {"body": texto}}
            ],
        }
    )


def mensaje_audio(mensaje_id: str = "wamid.AUDIO1") -> dict:
    return _envoltorio(
        {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "15550001111", "phone_number_id": NUMERO_CLINICA},
            "contacts": [{"profile": {"name": "Ana Rojas"}, "wa_id": PACIENTE}],
            "messages": [
                {
                    "from": PACIENTE,
                    "id": mensaje_id,
                    "timestamp": "1764470000",
                    "type": "audio",
                    "audio": {"mime_type": "audio/ogg; codecs=opus", "id": "MEDIA_ID", "voice": True},
                }
            ],
        }
    )


def notificacion_estado() -> dict:
    return _envoltorio(
        {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "15550001111", "phone_number_id": NUMERO_CLINICA},
            "statuses": [
                {"id": "wamid.ENVIADO", "status": "delivered", "timestamp": "1764470001", "recipient_id": PACIENTE}
            ],
        }
    )


def firmar(cuerpo: bytes, secreto: str = SECRETO) -> str:
    return "sha256=" + hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()


# ---------- Preparación ----------

@pytest.fixture
def cliente_falso():
    return ClienteFalso()


@pytest.fixture
def canal(agente, cliente_falso):
    config = Config()
    config.whatsapp_app_secret = SECRETO
    config.whatsapp_verify_token = VERIFY_TOKEN
    # El número de la clínica de prueba apunta al MISMO agente que usa el simulador.
    return CanalWhatsApp(config, cliente_falso, agente_por_numero=lambda n: agente if n == NUMERO_CLINICA else None)


@pytest.fixture
def web(canal, agente):
    app.dependency_overrides[obtener_canal] = lambda: canal
    app.dependency_overrides[obtener_agente] = lambda: agente
    yield TestClient(app)
    app.dependency_overrides.clear()


def publicar(web, datos: dict, firma: str | None = "auto"):
    cuerpo = json.dumps(datos).encode()
    cabeceras = {"Content-Type": "application/json"}
    if firma == "auto":
        cabeceras["X-Hub-Signature-256"] = firmar(cuerpo)
    elif firma:
        cabeceras["X-Hub-Signature-256"] = firma
    return web.post("/webhook/whatsapp", content=cuerpo, headers=cabeceras)


# ---------- Verificación del webhook (GET) ----------

def test_verificacion_de_meta_correcta(web):
    r = web.get("/webhook/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": VERIFY_TOKEN, "hub.challenge": "12345"})
    assert r.status_code == 200
    assert r.text == "12345"


def test_verificacion_con_token_incorrecto(web):
    r = web.get("/webhook/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "otro", "hub.challenge": "12345"})
    assert r.status_code == 403


# ---------- Mensajes (POST) ----------

def test_mensaje_de_texto_responde_por_whatsapp(web, cliente_falso, proveedor_falso):
    r = publicar(web, mensaje_texto("¿Cuánto cuesta una limpieza?"))
    assert r.status_code == 200
    # El agente recibió el texto y la respuesta se "envió" al número del paciente.
    assert proveedor_falso.llamadas[0]["mensajes"][-1]["texto"] == "¿Cuánto cuesta una limpieza?"
    assert cliente_falso.enviados == [{"phone_number_id": NUMERO_CLINICA, "para": PACIENTE, "texto": "Respuesta de prueba"}]
    assert cliente_falso.leidos == ["wamid.TEXTO1"]


def test_firma_invalida_se_rechaza(web, cliente_falso):
    assert publicar(web, mensaje_texto("hola"), firma="sha256=falsa").status_code == 403
    assert publicar(web, mensaje_texto("hola"), firma=None).status_code == 403
    otra_firma = firmar(json.dumps(mensaje_texto("hola")).encode(), secreto="otro-secreto")
    assert publicar(web, mensaje_texto("hola"), firma=otra_firma).status_code == 403
    assert cliente_falso.enviados == []


def test_mensaje_repetido_se_ignora(web, cliente_falso, proveedor_falso):
    publicar(web, mensaje_texto("hola", mensaje_id="wamid.MISMO"))
    publicar(web, mensaje_texto("hola", mensaje_id="wamid.MISMO"))  # Meta reintenta
    assert len(proveedor_falso.llamadas) == 1
    assert len(cliente_falso.enviados) == 1


def test_notificaciones_de_estado_se_ignoran_sin_error(web, cliente_falso, proveedor_falso):
    r = publicar(web, notificacion_estado())
    assert r.status_code == 200
    assert cliente_falso.enviados == []
    assert proveedor_falso.llamadas == []


def test_audio_recibe_aviso_de_solo_texto(web, cliente_falso, proveedor_falso):
    r = publicar(web, mensaje_audio())
    assert r.status_code == 200
    assert proveedor_falso.llamadas == []  # no se llama a la IA
    assert len(cliente_falso.enviados) == 1
    assert "solo puedo leer mensajes de texto" in cliente_falso.enviados[0]["texto"]
    assert "un audio" in cliente_falso.enviados[0]["texto"]


def test_numero_de_otra_clinica_se_ignora(web, cliente_falso, proveedor_falso):
    r = publicar(web, mensaje_texto("hola", numero="999999"))
    assert r.status_code == 200
    assert cliente_falso.enviados == []
    assert proveedor_falso.llamadas == []


# ---------- Mismas reglas que el simulador ----------

def test_urgencia_por_whatsapp_deriva_y_aparece_en_recepcion(web, cliente_falso, proveedor_falso, clinica):
    publicar(web, mensaje_texto("Se me cayó un diente", mensaje_id="wamid.U1"))
    assert cliente_falso.enviados[0]["texto"] == reglas.mensaje_urgencia(clinica)
    assert proveedor_falso.llamadas == []

    # Aparece en el panel de recepción, con el teléfono del paciente como usuario.
    conversaciones = web.get("/recepcion/api/conversaciones").json()["conversaciones"]
    assert conversaciones[0]["usuario_id"] == PACIENTE
    assert conversaciones[0]["tipo"] == "urgencia"

    # Derivada: un aviso y luego silencio.
    publicar(web, mensaje_texto("¿hola?", mensaje_id="wamid.U2"))
    publicar(web, mensaje_texto("sigo aquí", mensaje_id="wamid.U3"))
    assert len(cliente_falso.enviados) == 2
    assert cliente_falso.enviados[1]["texto"] == reglas.mensaje_conversacion_derivada(clinica)


# ---------- Utilidades ----------

def test_verificar_firma():
    cuerpo = b'{"hola": 1}'
    assert verificar_firma(cuerpo, firmar(cuerpo), SECRETO)
    assert not verificar_firma(cuerpo, firmar(cuerpo), "")  # sin secreto configurado, se rechaza
    assert not verificar_firma(cuerpo + b" ", firmar(cuerpo), SECRETO)  # cuerpo alterado


def test_formato_para_whatsapp():
    assert formatear_para_whatsapp("**Servicio:** Limpieza") == "*Servicio:* Limpieza"
    assert formatear_para_whatsapp("## Horarios\nLunes") == "Horarios\nLunes"


def test_la_clinica_se_elige_por_phone_number_id(monkeypatch):
    from app.config import buscar_clinica_por_numero, cargar_clinica

    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "555000111")
    cargar_clinica.cache_clear()
    try:
        assert buscar_clinica_por_numero("555000111") == "sonrisa-demo"
        assert buscar_clinica_por_numero("otro") is None
    finally:
        cargar_clinica.cache_clear()


def test_pagina_de_privacidad(web):
    r = web.get("/privacidad")
    assert r.status_code == 200
    assert "Política de privacidad" in r.text
    assert "Clínica Dental Sonrisa Demo" in r.text
    assert 'href="/eliminacion-datos"' in r.text


def test_pagina_de_eliminacion_de_datos(web):
    r = web.get("/eliminacion-datos")
    assert r.status_code == 200
    assert "ELIMINAR MIS DATOS" in r.text
    assert "alexsalinas.200q@gmail.com" in r.text
    assert "5 días hábiles" in r.text and "30 días" in r.text


def test_icono_de_la_app_se_sirve(web):
    r = web.get("/static/icono-app.png")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"


def test_eliminar_mis_datos_por_whatsapp_deriva_sin_ia(web, cliente_falso, proveedor_falso, agente):
    publicar(web, mensaje_texto("ELIMINAR MIS DATOS", mensaje_id="wamid.DEL1"))
    assert proveedor_falso.llamadas == []
    assert "eliminar sus datos" in cliente_falso.enviados[0]["texto"]
    assert agente.historial.obtener_derivacion(PACIENTE).motivo == "Pidió eliminar sus datos"
