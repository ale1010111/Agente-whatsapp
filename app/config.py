"""
Configuración de la aplicación.

Aquí leemos dos tipos de configuración:
1. El archivo .env: claves secretas y opciones (proveedor de IA, modelo, etc.).
2. Los archivos YAML de la carpeta clinicas/: los datos de cada clínica.
"""

import os
import re
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

# Carpeta raíz del proyecto (la que contiene app/, clinicas/, .env ...).
RAIZ = Path(__file__).resolve().parent.parent
CARPETA_CLINICAS = RAIZ / "clinicas"

# Cargamos el .env en las variables de entorno. Si una variable ya existe
# en el sistema, no la pisamos (override=False).
load_dotenv(RAIZ / ".env", override=False)


class Config:
    """Agrupa las opciones leídas del .env, con valores por defecto razonables."""

    def __init__(self) -> None:
        self.entorno = os.getenv("ENTORNO", "desarrollo")
        self.nombre_app = os.getenv("NOMBRE_APP", "Agente WhatsApp Clínicas")

        # Proveedor de IA: "gemini" o "claude".
        self.proveedor_ia = os.getenv("PROVEEDOR_IA", "gemini").strip().lower()
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        self.gemini_modelo = os.getenv("GEMINI_MODELO", "gemini-3.5-flash-lite")
        self.anthropic_api_key = os.getenv("ANTHROPIC_API_KEY", "")
        self.claude_modelo = os.getenv("CLAUDE_MODELO", "claude-haiku-5-5")

        # Clínica que atiende el simulador (nombre del archivo YAML sin extensión).
        self.clinica_por_defecto = os.getenv("CLINICA_POR_DEFECTO", "sonrisa-demo")

        # Agenda: "memoria" (sin Google) o "google" (Google Calendar).
        self.agenda_tipo = os.getenv("AGENDA_TIPO", "memoria").strip().lower()
        self.google_calendar_id = os.getenv("GOOGLE_CALENDAR_ID", "")
        self.google_credenciales = os.getenv("GOOGLE_CREDENCIALES", "credenciales-google.json")

        # Cuántos mensajes recordamos por usuario (usuario + asistente).
        self.max_mensajes_historial = int(os.getenv("MAX_MENSAJES_HISTORIAL", "20"))

        # WhatsApp Cloud API (Meta).
        self.whatsapp_token = os.getenv("WHATSAPP_TOKEN", "")
        self.whatsapp_phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
        self.whatsapp_verify_token = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
        self.whatsapp_app_secret = os.getenv("WHATSAPP_APP_SECRET", "")
        self.whatsapp_api_version = os.getenv("WHATSAPP_API_VERSION", "v27.0")


@lru_cache
def obtener_config() -> Config:
    """Devuelve la configuración. lru_cache hace que se lea una sola vez."""
    return Config()


@lru_cache
def cargar_clinica(id_clinica: str) -> dict:
    """
    Lee clinicas/<id_clinica>.yaml y devuelve sus datos como diccionario.

    Sumar una clínica nueva = agregar otro archivo YAML; no hay que tocar código.
    """
    ruta = CARPETA_CLINICAS / f"{id_clinica}.yaml"
    if not ruta.exists():
        raise FileNotFoundError(f"No existe la configuración de la clínica: {ruta}")
    texto = ruta.read_text(encoding="utf-8")
    # Permite escribir ${VARIABLE} en el YAML para tomar el valor del .env
    # (por ejemplo, el phone_number_id de WhatsApp, que no conviene dejar fijo en el código).
    texto = re.sub(r"\$\{(\w+)\}", lambda m: os.getenv(m.group(1), ""), texto)
    return yaml.safe_load(texto)


def listar_clinicas() -> list[str]:
    """Devuelve los ids de todas las clínicas configuradas."""
    return sorted(ruta.stem for ruta in CARPETA_CLINICAS.glob("*.yaml"))


def buscar_clinica_por_numero(phone_number_id: str) -> str | None:
    """
    Multiclínica: cada número de WhatsApp de Meta tiene un "phone_number_id".
    Buscamos qué clínica lo tiene configurado en su YAML (whatsapp_phone_number_id).
    """
    if not phone_number_id:
        return None
    for id_clinica in listar_clinicas():
        if str(cargar_clinica(id_clinica).get("whatsapp_phone_number_id", "")) == str(phone_number_id):
            return id_clinica
    return None
