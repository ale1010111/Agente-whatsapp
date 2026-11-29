"""
Interfaz de IA intercambiable.

La idea: el resto del programa (el agente) NO sabe si habla con Gemini o con Claude.
Solo conoce la clase base `ProveedorIA` y su método `generar()`. Cada proveedor
traduce nuestro formato "neutro" al formato de su SDK oficial y de vuelta.

Formato neutro de los mensajes (una lista de diccionarios):
    {"rol": "usuario",     "texto": "Hola"}
    {"rol": "asistente",   "texto": "¡Hola! ...", "llamadas": [...], "crudo": ...}
    {"rol": "herramienta", "id": "...", "nombre": "ver_disponibilidad", "resultado": {...}}

- "llamadas" y "crudo" solo aparecen cuando el modelo pidió usar herramientas.
  "crudo" guarda la respuesta original del proveedor: Gemini y Claude piden que se la
  devolvamos tal cual en la siguiente vuelta (firmas de razonamiento).
- El rol "herramienta" lo usaremos en el paso 3, cuando conectemos la agenda.
"""

from __future__ import annotations

import json
import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.config import Config, obtener_config

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Tipos comunes
# ---------------------------------------------------------------------------

@dataclass
class Herramienta:
    """Una función que el modelo puede pedir que ejecutemos (function calling)."""

    nombre: str
    descripcion: str
    # Esquema JSON de los parámetros, por ejemplo:
    # {"type": "object", "properties": {"fecha": {"type": "string"}}, "required": ["fecha"]}
    parametros: dict[str, Any]


@dataclass
class LlamadaHerramienta:
    """El modelo pide ejecutar una herramienta con ciertos argumentos."""

    id: str
    nombre: str
    argumentos: dict[str, Any]


@dataclass
class RespuestaIA:
    """Lo que devuelve cualquier proveedor, siempre con la misma forma."""

    texto: str
    llamadas: list[LlamadaHerramienta] = field(default_factory=list)
    crudo: Any = None  # respuesta original del SDK (para devolverla en la siguiente vuelta)

    def como_mensaje(self) -> dict:
        """Convierte la respuesta en un mensaje del historial con rol "asistente"."""
        mensaje: dict[str, Any] = {"rol": "asistente", "texto": self.texto}
        if self.llamadas:
            mensaje["llamadas"] = self.llamadas
            mensaje["crudo"] = self.crudo
        return mensaje


class ErrorProveedorIA(Exception):
    """Error al hablar con el proveedor de IA (clave inválida, sin cuota, sin red...)."""


# ---------------------------------------------------------------------------
# Clase base
# ---------------------------------------------------------------------------

class ProveedorIA(ABC):
    """Contrato que debe cumplir cualquier proveedor de IA."""

    nombre: str = "base"

    @abstractmethod
    def generar(
        self,
        sistema: str,
        mensajes: list[dict],
        herramientas: list[Herramienta] | None = None,
    ) -> RespuestaIA:
        """
        Envía el prompt de sistema y la conversación al modelo.

        Devuelve texto y, si el modelo lo pidió, las herramientas que quiere usar.
        """


# ---------------------------------------------------------------------------
# Gemini (SDK oficial google-genai)
# ---------------------------------------------------------------------------

class ProveedorGemini(ProveedorIA):
    nombre = "gemini"

    def __init__(self, api_key: str, modelo: str) -> None:
        if not api_key:
            raise ErrorProveedorIA(
                "Falta GEMINI_API_KEY en el archivo .env "
                "(consíguela gratis en https://aistudio.google.com/apikey)."
            )
        # Importamos aquí para que el SDK solo se cargue si se usa este proveedor.
        from google import genai
        from google.genai import types

        self._types = types
        self._cliente = genai.Client(api_key=api_key)
        self.modelo = modelo

    def _convertir_mensajes(self, mensajes: list[dict]) -> list:
        """Traduce nuestro formato neutro a la lista de `Content` que espera Gemini."""
        types = self._types
        contenidos = []
        for m in mensajes:
            if m["rol"] == "usuario":
                contenidos.append(types.Content(role="user", parts=[types.Part(text=m["texto"])]))
            elif m["rol"] == "asistente":
                if m.get("crudo") is not None:
                    # Devolvemos la respuesta original tal cual (incluye las firmas).
                    contenidos.append(m["crudo"])
                else:
                    contenidos.append(types.Content(role="model", parts=[types.Part(text=m["texto"])]))
            elif m["rol"] == "herramienta":
                parte = types.Part.from_function_response(
                    name=m["nombre"], response={"resultado": m["resultado"]}
                )
                contenidos.append(types.Content(role="user", parts=[parte]))
        return contenidos

    def generar(self, sistema, mensajes, herramientas=None) -> RespuestaIA:
        types = self._types
        config = types.GenerateContentConfig(system_instruction=sistema)
        if herramientas:
            config.tools = [
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=h.nombre,
                            description=h.descripcion,
                            parameters_json_schema=h.parametros,
                        )
                        for h in herramientas
                    ]
                )
            ]
            # Nosotros controlamos el ciclo modelo -> herramienta -> modelo,
            # así que desactivamos la ejecución automática del SDK.
            config.automatic_function_calling = types.AutomaticFunctionCallingConfig(disable=True)

        try:
            respuesta = self._cliente.models.generate_content(
                model=self.modelo,
                contents=self._convertir_mensajes(mensajes),
                config=config,
            )
        except Exception as error:  # el SDK lanza varios tipos de error
            log.exception("Error llamando a Gemini")
            raise ErrorProveedorIA(f"Gemini falló: {error}") from error

        # Recorremos las partes de la respuesta: pueden ser texto o llamadas a funciones.
        textos: list[str] = []
        llamadas: list[LlamadaHerramienta] = []
        candidato = respuesta.candidates[0] if respuesta.candidates else None
        contenido = candidato.content if candidato else None
        for parte in (contenido.parts or []) if contenido else []:
            if parte.function_call:
                llamadas.append(
                    LlamadaHerramienta(
                        id=parte.function_call.id or uuid.uuid4().hex,
                        nombre=parte.function_call.name,
                        argumentos=dict(parte.function_call.args or {}),
                    )
                )
            elif parte.text and not parte.thought:
                textos.append(parte.text)

        return RespuestaIA(texto="".join(textos).strip(), llamadas=llamadas, crudo=contenido)


# ---------------------------------------------------------------------------
# Claude (SDK oficial anthropic)
# ---------------------------------------------------------------------------

class ProveedorClaude(ProveedorIA):
    nombre = "claude"

    def __init__(self, api_key: str, modelo: str) -> None:
        if not api_key:
            raise ErrorProveedorIA(
                "Falta ANTHROPIC_API_KEY en el archivo .env "
                "(consíguela en https://console.anthropic.com/settings/keys)."
            )
        import anthropic

        self._anthropic = anthropic
        self._cliente = anthropic.Anthropic(api_key=api_key)
        self.modelo = modelo

    def _convertir_mensajes(self, mensajes: list[dict]) -> list[dict]:
        """Traduce nuestro formato neutro al formato de mensajes de Claude."""
        salida: list[dict] = []
        for m in mensajes:
            if m["rol"] == "usuario":
                salida.append({"role": "user", "content": m["texto"]})
            elif m["rol"] == "asistente":
                if m.get("crudo") is not None:
                    # Bloques originales (texto, razonamiento y tool_use) sin modificar.
                    salida.append({"role": "assistant", "content": m["crudo"]})
                else:
                    salida.append({"role": "assistant", "content": m["texto"]})
            elif m["rol"] == "herramienta":
                bloque = {
                    "type": "tool_result",
                    "tool_use_id": m["id"],
                    "content": json.dumps(m["resultado"], ensure_ascii=False, default=str),
                }
                # Claude pide todos los resultados de una misma vuelta en UN mensaje.
                if salida and salida[-1]["role"] == "user" and isinstance(salida[-1]["content"], list):
                    salida[-1]["content"].append(bloque)
                else:
                    salida.append({"role": "user", "content": [bloque]})
        return salida

    def generar(self, sistema, mensajes, herramientas=None) -> RespuestaIA:
        parametros: dict[str, Any] = {
            "model": self.modelo,
            "max_tokens": 4000,
            "system": sistema,
            "messages": self._convertir_mensajes(mensajes),
            # Esfuerzo bajo: respuestas rápidas y baratas, ideal para un chat.
            "output_config": {"effort": "low"},
        }
        if herramientas:
            parametros["tools"] = [
                {"name": h.nombre, "description": h.descripcion, "input_schema": h.parametros}
                for h in herramientas
            ]

        try:
            respuesta = self._cliente.messages.create(**parametros)
        except self._anthropic.APIError as error:
            log.exception("Error llamando a Claude")
            raise ErrorProveedorIA(f"Claude falló: {error}") from error

        textos = [b.text for b in respuesta.content if b.type == "text"]
        llamadas = [
            LlamadaHerramienta(id=b.id, nombre=b.name, argumentos=dict(b.input))
            for b in respuesta.content
            if b.type == "tool_use"
        ]
        return RespuestaIA(texto="".join(textos).strip(), llamadas=llamadas, crudo=respuesta.content)


# ---------------------------------------------------------------------------
# Fábrica: elige el proveedor según PROVEEDOR_IA
# ---------------------------------------------------------------------------

def crear_proveedor(config: Config | None = None) -> ProveedorIA:
    """Crea el proveedor indicado en la variable de entorno PROVEEDOR_IA."""
    config = config or obtener_config()
    if config.proveedor_ia == "gemini":
        return ProveedorGemini(config.gemini_api_key, config.gemini_modelo)
    if config.proveedor_ia == "claude":
        return ProveedorClaude(config.anthropic_api_key, config.claude_modelo)
    raise ErrorProveedorIA(
        f"PROVEEDOR_IA='{config.proveedor_ia}' no es válido. Usa 'gemini' o 'claude'."
    )
