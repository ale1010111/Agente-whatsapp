"""
Canal de WhatsApp: conecta el agente con la WhatsApp Cloud API oficial de Meta.

Cómo funciona un "webhook":
    Meta no nos pregunta nada: cuando un paciente escribe al número de la clínica,
    Meta hace un POST a nuestra URL (/webhook/whatsapp) con el mensaje en formato JSON.
    Nosotros respondemos 200 enseguida ("recibido") y procesamos el mensaje después,
    en segundo plano. La respuesta al paciente la enviamos con OTRA llamada, a la Graph API.

Rutas:
    GET  /webhook/whatsapp  -> verificación que hace Meta una sola vez al configurar el webhook
    POST /webhook/whatsapp  -> mensajes nuevos y notificaciones de estado (enviado, entregado, leído)
"""

import hashlib
import hmac
import json
import logging
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from app.agente.ciclo import Agente
from app.agente.fabrica import obtener_agente_de
from app.config import Config, buscar_clinica_por_numero, obtener_config

log = logging.getLogger(__name__)

router = APIRouter(prefix="/webhook/whatsapp", tags=["whatsapp"])

# Tipos de mensaje con archivo (audio, foto...). Por ahora no los entendemos.
TIPOS_MULTIMEDIA = {"audio", "voice", "image", "video", "document", "sticker", "location", "contacts"}
DESCRIPCION_TIPO = {
    "audio": "un audio", "voice": "un audio", "image": "una imagen", "video": "un video",
    "document": "un documento", "sticker": "un sticker", "location": "una ubicación",
    "contacts": "un contacto",
}


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def verificar_firma(cuerpo: bytes, firma: str | None, secreto: str) -> bool:
    """
    Comprueba que el mensaje viene de verdad de Meta.

    Meta firma cada POST con el "App Secret" de la app: calcula un HMAC-SHA256 del cuerpo y
    lo manda en la cabecera X-Hub-Signature-256 como "sha256=<código>". Nosotros calculamos
    lo mismo y comparamos. Si alguien que no conoce el secreto intenta enviarnos mensajes
    falsos, la firma no coincide.
    """
    if not secreto or not firma or not firma.startswith("sha256="):
        return False
    esperado = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    # compare_digest compara en tiempo constante (evita ataques que miden el tiempo).
    return hmac.compare_digest(esperado, firma.removeprefix("sha256="))


def formatear_para_whatsapp(texto: str) -> str:
    """
    Adapta el texto del modelo al formato de WhatsApp.

    Los modelos escriben **negrita** (Markdown), pero WhatsApp usa *negrita*.
    También quitamos títulos de Markdown ("## Título"), que en WhatsApp se ven raros.
    """
    texto = re.sub(r"\*\*(.+?)\*\*", r"*\1*", texto)
    texto = re.sub(r"^#{1,6}\s*", "", texto, flags=re.MULTILINE)
    return texto.strip()


def mensaje_solo_texto(clinica: dict, tipo: str) -> str:
    """Respuesta amable cuando llega un audio, una foto u otro archivo."""
    que = DESCRIPCION_TIPO.get(tipo, "un archivo")
    if str(clinica.get("trato", "usted")).strip().lower().replace("ú", "u") == "tu":
        return f"Gracias por enviarme {que} 🙏. Por ahora solo puedo leer mensajes de texto. ¿Me lo escribes, por favor?"
    return f"Gracias por enviarme {que} 🙏. Por ahora solo puedo leer mensajes de texto. ¿Me lo podría escribir, por favor?"


@dataclass
class MensajeEntrante:
    """Un mensaje de un paciente, ya extraído del JSON de Meta."""

    id: str               # id único del mensaje (wamid...), sirve para detectar repetidos
    de: str               # número de teléfono del paciente (ej. 59171234567)
    phone_number_id: str  # número de la clínica que lo recibió (multiclínica)
    tipo: str             # "text", "audio", "image", ...
    texto: str = ""       # contenido si es texto
    nombre: str = ""      # nombre del perfil de WhatsApp del paciente


def extraer_mensajes(datos: dict) -> list[MensajeEntrante]:
    """
    Recorre el JSON de Meta y devuelve solo los mensajes de pacientes.

    Las notificaciones de estado ("statuses": enviado, entregado, leído) se ignoran.
    """
    mensajes = []
    for entrada in datos.get("entry", []):
        for cambio in entrada.get("changes", []):
            if cambio.get("field") != "messages":
                continue
            valor = cambio.get("value", {})
            phone_number_id = valor.get("metadata", {}).get("phone_number_id", "")
            nombres = {c.get("wa_id"): c.get("profile", {}).get("name", "") for c in valor.get("contacts", [])}
            for m in valor.get("messages", []):  # si solo vienen "statuses", esta lista está vacía
                tipo = m.get("type", "")
                texto = ""
                if tipo == "text":
                    texto = m.get("text", {}).get("body", "")
                elif tipo == "button":  # respuesta a un botón de plantilla
                    texto, tipo = m.get("button", {}).get("text", ""), "text"
                elif tipo == "interactive":  # respuesta a botones o listas
                    i = m.get("interactive", {})
                    texto = (i.get("button_reply") or i.get("list_reply") or {}).get("title", "")
                    tipo = "text" if texto else tipo
                mensajes.append(
                    MensajeEntrante(
                        id=m.get("id", ""),
                        de=m.get("from", ""),
                        phone_number_id=phone_number_id,
                        tipo=tipo,
                        texto=texto,
                        nombre=nombres.get(m.get("from"), ""),
                    )
                )
    return mensajes


# ---------------------------------------------------------------------------
# Envío de mensajes (Graph API)
# ---------------------------------------------------------------------------

class ClienteWhatsApp:
    """Envía mensajes con la Graph API de Meta."""

    def __init__(self, token: str, version: str) -> None:
        self.token = token
        self.version = version

    def _post(self, phone_number_id: str, cuerpo: dict) -> None:
        url = f"https://graph.facebook.com/{self.version}/{phone_number_id}/messages"
        try:
            r = httpx.post(url, json=cuerpo, headers={"Authorization": f"Bearer {self.token}"}, timeout=15)
            r.raise_for_status()
        except httpx.HTTPStatusError as error:
            # El texto de error de Meta explica el problema (token vencido, número no permitido...).
            log.error("Graph API respondió %s: %s", error.response.status_code, error.response.text)
            raise
        except httpx.HTTPError:
            log.exception("No se pudo conectar con la Graph API")
            raise

    def enviar_texto(self, phone_number_id: str, para: str, texto: str) -> None:
        self._post(
            phone_number_id,
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": para,
                "type": "text",
                "text": {"preview_url": False, "body": texto},
            },
        )

    def marcar_leido(self, phone_number_id: str, message_id: str) -> None:
        """Pone los dos tildes azules y muestra "escribiendo..." mientras el agente piensa."""
        self._post(
            phone_number_id,
            {
                "messaging_product": "whatsapp",
                "status": "read",
                "message_id": message_id,
                "typing_indicator": {"type": "text"},
            },
        )


# ---------------------------------------------------------------------------
# El canal: junta todo
# ---------------------------------------------------------------------------

def _agente_por_numero(phone_number_id: str) -> Agente | None:
    """Multiclínica: phone_number_id -> clínica (según los YAML) -> su agente."""
    id_clinica = buscar_clinica_por_numero(phone_number_id)
    return obtener_agente_de(id_clinica) if id_clinica else None


class CanalWhatsApp:
    def __init__(
        self,
        config: Config,
        cliente: ClienteWhatsApp,
        agente_por_numero: Callable[[str], Agente | None] = _agente_por_numero,
        max_recordados: int = 2000,
    ) -> None:
        self.config = config
        self.cliente = cliente
        self.agente_por_numero = agente_por_numero
        # Ids de mensajes ya recibidos. Meta reintenta si tardamos o fallamos: así no
        # respondemos dos veces. OrderedDict + límite = recordamos solo los más recientes.
        self._vistos: OrderedDict[str, None] = OrderedDict()
        self._max_recordados = max_recordados
        self._candado = threading.Lock()

    def es_repetido(self, mensaje_id: str) -> bool:
        """True si ya vimos este id. Si es nuevo, lo recuerda."""
        with self._candado:
            if mensaje_id in self._vistos:
                return True
            self._vistos[mensaje_id] = None
            if len(self._vistos) > self._max_recordados:
                self._vistos.popitem(last=False)  # olvida el más viejo
            return False

    def procesar(self, mensaje: MensajeEntrante) -> None:
        """Procesa un mensaje en segundo plano: agente -> respuesta -> envío por WhatsApp."""
        try:
            agente = self.agente_por_numero(mensaje.phone_number_id)
            if agente is None:
                log.warning("Ninguna clínica tiene el phone_number_id %s. Mensaje ignorado.", mensaje.phone_number_id)
                return

            try:
                self.cliente.marcar_leido(mensaje.phone_number_id, mensaje.id)
            except Exception:  # no es grave si falla: seguimos
                log.warning("No se pudo marcar como leído el mensaje %s", mensaje.id)

            if mensaje.tipo == "text" and mensaje.texto.strip():
                respuesta = agente.responder(mensaje.de, mensaje.texto.strip())
            elif agente.historial.esta_derivada(mensaje.de):
                # Conversación con recepción: guardamos el aviso de que mandó un archivo,
                # y el agente aplica su regla (un solo aviso, luego silencio).
                respuesta = agente.responder(mensaje.de, f"[Envió {DESCRIPCION_TIPO.get(mensaje.tipo, 'un archivo')}]")
            elif mensaje.tipo in TIPOS_MULTIMEDIA:
                respuesta = mensaje_solo_texto(agente.clinica, mensaje.tipo)
                agente.historial.agregar(mensaje.de, "usuario", f"[Envió {DESCRIPCION_TIPO[mensaje.tipo]}]")
                agente.historial.agregar(mensaje.de, "asistente", respuesta)
            else:
                # Reacciones, mensajes del sistema, etc.: no hace falta responder.
                log.info("Mensaje de tipo '%s' ignorado", mensaje.tipo)
                return

            if respuesta:  # None = conversación en manos de recepción, el agente calla
                self.cliente.enviar_texto(mensaje.phone_number_id, mensaje.de, formatear_para_whatsapp(respuesta))
        except Exception:
            # Estamos en segundo plano: si algo falla, lo dejamos en el registro.
            log.exception("Error procesando el mensaje de WhatsApp %s", mensaje.id)


@lru_cache
def obtener_canal() -> CanalWhatsApp:
    """El canal se crea una sola vez. Las pruebas lo reemplazan por uno con envío falso."""
    config = obtener_config()
    return CanalWhatsApp(config, ClienteWhatsApp(config.whatsapp_token, config.whatsapp_api_version))


# ---------------------------------------------------------------------------
# Rutas
# ---------------------------------------------------------------------------

@router.get("", response_class=PlainTextResponse)
def verificar_webhook(
    modo: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    desafio: str = Query("", alias="hub.challenge"),
    canal: CanalWhatsApp = Depends(obtener_canal),
):
    """
    Verificación de Meta: al guardar la URL del webhook, Meta llama a esta ruta con un
    token que nosotros elegimos (WHATSAPP_VERIFY_TOKEN). Si coincide, devolvemos el
    "challenge" que mandó, y así Meta sabe que la URL es nuestra.
    """
    esperado = canal.config.whatsapp_verify_token
    if modo == "subscribe" and esperado and hmac.compare_digest(token, esperado):
        log.info("Webhook de WhatsApp verificado por Meta")
        return desafio
    raise HTTPException(status_code=403, detail="Token de verificación incorrecto")


@router.post("")
async def recibir_webhook(
    request: Request,
    tareas: BackgroundTasks,
    canal: CanalWhatsApp = Depends(obtener_canal),
):
    cuerpo = await request.body()

    # 1. Seguridad: la firma debe ser válida.
    if not verificar_firma(cuerpo, request.headers.get("X-Hub-Signature-256"), canal.config.whatsapp_app_secret):
        log.warning("Webhook con firma inválida rechazado")
        raise HTTPException(status_code=403, detail="Firma inválida")

    try:
        datos = json.loads(cuerpo)
    except ValueError:
        raise HTTPException(status_code=400, detail="JSON inválido") from None

    # 2. Extraemos los mensajes (los estados se ignoran) y descartamos los repetidos.
    for mensaje in extraer_mensajes(datos):
        if not mensaje.id or canal.es_repetido(mensaje.id):
            log.info("Mensaje repetido ignorado: %s", mensaje.id)
            continue
        # 3. Se procesa DESPUÉS de responder 200 a Meta (la IA puede tardar varios segundos).
        tareas.add_task(canal.procesar, mensaje)

    return {"ok": True}
