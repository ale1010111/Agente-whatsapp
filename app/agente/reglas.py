"""
Reglas fijas del agente: se revisan en el CÓDIGO, antes (o en lugar) de llamar al modelo.

¿Por qué no dejarlo solo en el prompt? Porque un modelo de IA puede equivocarse o
"olvidar" una instrucción. Una urgencia dental o un paciente que pide una persona no
pueden depender de eso: aquí la detección es simple, predecible y comprobable con pruebas.

Las listas de palabras se pueden definir en el YAML de cada clínica:
    palabras_urgencia: [...]
    frases_pedido_humano: [...]
Si el YAML no las trae, se usan las listas base de este archivo.
"""

import re
import unicodedata

# ---------------------------------------------------------------------------
# Listas base (se escriben sin tildes ni mayúsculas: el texto se normaliza antes de comparar)
# ---------------------------------------------------------------------------

URGENCIAS_BASE = [
    # Sangrado que no para
    "no para de sangrar", "no deja de sangrar", "sangra mucho", "sangrado abundante",
    "sangrando mucho", "mucha sangre",
    # Nota: "sangrado" sola NO está: "sangrado de encías al cepillarme" no es una urgencia.
    # Dolor muy fuerte
    "dolor muy fuerte", "dolor fuerte", "dolor insoportable", "dolor terrible",
    "me duele muchisimo", "me muero de dolor", "no aguanto el dolor", "no soporto el dolor",
    # Hinchazón de cara
    "cara hinchada", "se me hincho la cara", "hinchazon", "inflamacion de la cara",
    "cachete hinchado", "mejilla hinchada",
    # Fiebre con dolor dental
    "fiebre",
    # Golpe o accidente
    "golpe", "me golpee", "se golpeo", "me pegue", "accidente", "me cai", "se cayo", "choque",
    # Diente roto o caído
    "diente roto", "se me rompio un diente", "se me rompio el diente", "se me quebro",
    "diente quebrado", "diente caido", "se me cayo un diente", "se me cayo el diente",
    "se me salio un diente", "se me salio el diente",
]

PEDIDO_HUMANO_BASE = [
    "hablar con alguien", "hablar con una persona", "hablar con un humano",
    "con una persona", "persona real", "humano", "recepcionista", "hablar con recepcion",
    "operador", "operadora", "asesor", "atencion humana", "alguien real",
    "quiero hablar con", "comunicarme con", "pasame con", "paseme con",
    # Nota: "recepcion" sola y "una persona" sola NO están, para no derivar preguntas como
    # "¿a qué hora abre recepción?" o "¿cuánto cuesta la limpieza para una persona?".
]

# Respuestas que cuentan como "sí, confirmo".
AFIRMACIONES = [
    "si", "sip", "confirmo", "confirmado", "dale", "ok", "okay", "correcto", "de acuerdo",
    "perfecto", "claro", "asi es", "esta bien", "va", "listo", "exacto", "adelante",
    "por supuesto", "bueno", "excelente", "genial", "agendalo", "agendala", "hagalo", "hazlo",
    "cancelala", "cancelalo", "si por favor",
]


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def normalizar(texto: str) -> str:
    """'¡Me SANGRA   mucho!' -> 'me sangra mucho' (minúsculas, sin tildes ni signos)."""
    sin_tildes = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode()
    solo_letras = re.sub(r"[^a-z0-9 ]+", " ", sin_tildes.lower())
    return re.sub(r"\s+", " ", solo_letras).strip()


def _buscar_frase(texto: str, frases: list[str]) -> str | None:
    """Devuelve la primera frase que aparece COMPLETA en el texto (no dentro de otra palabra)."""
    limpio = f" {normalizar(texto)} "
    for frase in frases:
        if f" {normalizar(frase)} " in limpio:
            return frase
    return None


# ---------------------------------------------------------------------------
# Detección
# ---------------------------------------------------------------------------

def detectar_urgencia(texto: str, clinica: dict) -> str | None:
    """Si el mensaje describe una urgencia, devuelve la palabra detectada. Si no, None."""
    return _buscar_frase(texto, clinica.get("palabras_urgencia") or URGENCIAS_BASE)


def detectar_pedido_humano(texto: str, clinica: dict) -> str | None:
    """Si el paciente pide hablar con una persona, devuelve la frase detectada. Si no, None."""
    return _buscar_frase(texto, clinica.get("frases_pedido_humano") or PEDIDO_HUMANO_BASE)


def detectar_pedido_eliminacion(texto: str) -> bool:
    """¿El paciente pide eliminar sus datos? (lo que indica la página /eliminacion-datos)."""
    limpio = f" {normalizar(texto)} "
    return any(f" {f} " in limpio for f in ("eliminar mis datos", "borrar mis datos", "eliminen mis datos", "borren mis datos"))


def es_confirmacion(texto: str) -> bool:
    """¿El mensaje del paciente es un "sí"? ("Sí, confirmo", "dale", "ok, perfecto"...)."""
    limpio = normalizar(texto)
    if not limpio or limpio.startswith("no "):
        return False
    return any(limpio == a or limpio.startswith(a + " ") for a in AFIRMACIONES) or "confirmo" in limpio


def pidio_confirmacion(texto_asistente: str) -> bool:
    """¿El último mensaje del asistente le pidió al paciente que confirme?"""
    return "confirm" in normalizar(texto_asistente)


# ---------------------------------------------------------------------------
# Mensajes fijos (no pasan por la IA)
# ---------------------------------------------------------------------------

def _usted(clinica: dict) -> bool:
    return str(clinica.get("trato", "usted")).strip().lower().replace("ú", "u") != "tu"


def mensaje_urgencia(clinica: dict) -> str:
    telefono = clinica.get("telefono_recepcion", "")
    if _usted(clinica):
        return (
            "Lamento mucho lo que está pasando 🙏. Por lo que me cuenta, es importante que lo atienda "
            f"una persona cuanto antes. Por favor llame ahora a recepción al {telefono}. "
            "También avisé a recepción para que se comunique con usted lo antes posible. "
            "Si el sangrado no para o la hinchazón aumenta, acuda a un servicio de emergencias."
        )
    return (
        "Lamento mucho lo que estás pasando 🙏. Por lo que me cuentas, es importante que te atienda "
        f"una persona cuanto antes. Por favor llama ahora a recepción al {telefono}. "
        "También avisé a recepción para que se comunique contigo lo antes posible. "
        "Si el sangrado no para o la hinchazón aumenta, acude a un servicio de emergencias."
    )


def mensaje_pedido_humano(clinica: dict) -> str:
    telefono = clinica.get("telefono_recepcion", "")
    if _usted(clinica):
        return (
            "¡Claro! 🙂 Ya avisé a recepción y una persona le atenderá por este chat en breve. "
            f"Si lo prefiere, también puede llamar al {telefono}."
        )
    return (
        "¡Claro! 🙂 Ya avisé a recepción y una persona te atenderá por este chat en breve. "
        f"Si prefieres, también puedes llamar al {telefono}."
    )


def mensaje_eliminacion_datos(clinica: dict) -> str:
    if _usted(clinica):
        return (
            "Recibimos su pedido para eliminar sus datos 🙏. Una persona de recepción lo confirmará "
            "en un máximo de 5 días hábiles, y sus datos se eliminarán en un máximo de 30 días."
        )
    return (
        "Recibimos tu pedido para eliminar tus datos 🙏. Una persona de recepción lo confirmará "
        "en un máximo de 5 días hábiles, y tus datos se eliminarán en un máximo de 30 días."
    )


def mensaje_conversacion_derivada(clinica: dict) -> str:
    """Aviso que se envía UNA sola vez cuando el paciente escribe en una conversación derivada."""
    if _usted(clinica):
        return "Recibimos su mensaje 🙏. Una persona de recepción le atenderá en breve por este chat."
    return "Recibimos tu mensaje 🙏. Una persona de recepción te atenderá en breve por este chat."
