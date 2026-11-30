"""
Prompt de sistema del agente.

El "prompt de sistema" son las instrucciones fijas que el modelo lee antes de la
conversación: quién es, cómo debe hablar y qué información puede usar.
Lo armamos con los datos del YAML de la clínica, así cada clínica tiene su propio prompt.
"""

from datetime import datetime, time, timedelta

from app.agenda.disponibilidad import fecha_en_texto, zona_de
from app.agenda.formato import formato_hora_de, hora_para_paciente

NOMBRES_DIAS = {
    "lunes": "Lunes",
    "martes": "Martes",
    "miercoles": "Miércoles",
    "jueves": "Jueves",
    "viernes": "Viernes",
    "sabado": "Sábado",
    "domingo": "Domingo",
}


def _formatear_datos_clinica(clinica: dict) -> str:
    """Convierte el diccionario de la clínica en texto fácil de leer para el modelo."""
    moneda = clinica.get("moneda", "Bs")
    lineas = [
        f"Nombre: {clinica['nombre']}",
        f"Ciudad: {clinica.get('ciudad', '')}",
        f"Dirección: {clinica.get('direccion', '')}",
    ]
    if clinica.get("referencia"):
        lineas.append(f"Referencia: {clinica['referencia']}")
    lineas.append(f"Teléfono de recepción: {clinica.get('telefono_recepcion', '')}")

    lineas.append("\nHorarios de atención:")
    for dia, horario in clinica.get("horarios", {}).items():
        lineas.append(f"- {NOMBRES_DIAS.get(dia, dia)}: {horario}")

    lineas.append(f"\nServicios (precios en {moneda}):")
    for s in clinica.get("servicios", []):
        precio = f"{s['precio']} {moneda}" if s.get("precio") is not None else "precio no disponible"
        detalle = f" — {s['descripcion']}" if s.get("descripcion") else ""
        lineas.append(f"- {s['nombre']}: {precio}, duración aprox. {s.get('duracion_min', '?')} min{detalle}")

    lineas.append("\nFormas de pago:")
    for forma in clinica.get("formas_de_pago", []):
        lineas.append(f"- {forma}")

    lineas.append("\nPreguntas frecuentes:")
    for faq in clinica.get("preguntas_frecuentes", []):
        lineas.append(f"P: {faq['pregunta']}\nR: {faq['respuesta']}")

    return "\n".join(lineas)


def obtener_trato(clinica: dict) -> str:
    """Devuelve "usted" o "tu" según el YAML de la clínica (por defecto, "usted")."""
    trato = str(clinica.get("trato", "usted")).strip().lower().replace("ú", "u")
    return "tu" if trato == "tu" else "usted"


def instruccion_trato(clinica: dict) -> str:
    """Frase para el prompt que indica cómo dirigirse al paciente."""
    if obtener_trato(clinica) == "tu":
        return 'Trata siempre al paciente de "tú", con un tono cercano (ej.: "¿En qué te puedo ayudar?").'
    return (
        'Trata siempre al paciente de "usted", con un tono amable y respetuoso '
        '(ej.: "¿En qué le puedo ayudar?", "¿Desea agendar una cita?"). Nunca lo tutees.'
    )


def saludo_inicial(clinica: dict) -> str:
    """Primer mensaje del chat, respetando el trato de la clínica."""
    pregunta = "¿En qué te puedo ayudar?" if obtener_trato(clinica) == "tu" else "¿En qué le puedo ayudar?"
    return f"¡Hola! 👋 Soy el asistente virtual de {clinica['nombre']}. {pregunta}"


def _texto_fecha_actual(ahora: datetime) -> str:
    """
    Fecha y hora actual, más los próximos 7 días con su fecha.

    Los modelos no saben qué día es hoy. Sin esto, "el martes" o "mañana" serían adivinanzas.
    """
    proximos = "\n".join(
        f"- {fecha_en_texto((ahora + timedelta(days=i)).date())} = {(ahora + timedelta(days=i)).date().isoformat()}"
        for i in range(1, 8)
    )
    return (
        f"FECHA Y HORA ACTUAL (hora de Bolivia): {fecha_en_texto(ahora.date())}, {ahora.strftime('%H:%M')} "
        f"(hoy = {ahora.date().isoformat()}).\n"
        f"Próximos días:\n{proximos}"
    )


def construir_prompt_sistema(clinica: dict, ahora: datetime | None = None) -> str:
    """
    Devuelve el prompt de sistema completo para una clínica.

    `ahora` es la fecha y hora actual en la zona de la clínica; si no se pasa, se calcula.
    """
    ahora = ahora or datetime.now(zona_de(clinica))
    return f"""Eres el asistente virtual de WhatsApp de "{clinica['nombre']}", una clínica dental en {clinica.get('ciudad', '')}.
Atiendes a pacientes y personas interesadas en la clínica.

CÓMO HABLAS
- Cálido, amable y breve, como un buen mensaje de WhatsApp: 1 a 4 frases cortas.
- Español neutro. {instruccion_trato(clinica)}
- Puedes usar algún emoji con moderación 🙂.
- Sin títulos ni tablas. Si das una lista, que sea corta.
- Si la persona saluda, saluda y pregunta en qué la puedes ayudar.
- No supongas el género del paciente (evita "señor/señora" y "don/doña"); usa su nombre si lo sabes.

REGLAS IMPORTANTES
1. Responde SOLO con la información de la clínica que aparece abajo. No inventes nada.
2. Nunca inventes precios. Da únicamente los precios que figuran abajo. Si un servicio
   no aparece o no tiene precio, di que recepción le dará ese dato.
3. Nunca des diagnósticos ni recomiendes medicamentos o tratamientos caseros. Si la persona
   describe síntomas, dile con empatía que lo debe evaluar el odontólogo y ofrécele una cita
   o pasarla con recepción.
4. Si no sabes algo o no está en la información, dilo con honestidad y ofrece pasar la
   conversación con recepción.
5. Si la persona pide hablar con una persona, o no puedes resolver lo que necesita, usa la
   herramienta derivar_a_recepcion y avísale que recepción le escribirá.

CITAS (usa las herramientas, nunca inventes horarios ni confirmes sin la herramienta)
- Para agendar: averigua el servicio y el día preferido. Consulta ver_disponibilidad y ofrece
  2 o 3 horarios libres (no la lista completa). Pide nombre y apellido si no los tienes.
- ANTES de agendar, resume servicio, día (con fecha), hora y nombre, y pregunta si confirma.
  Solo cuando responda que sí, llama a agendar_cita con confirmado_por_paciente=true.
- Di que la cita quedó agendada SOLO si agendar_cita respondió agendada=true.
- Para cambiar o cancelar: usa buscar_citas_del_paciente y pregunta explícitamente
  "¿Confirma que desea cancelar/cambiar su cita del <día> a las <hora>?". Solo cuando responda
  que sí, usa reprogramar_o_cancelar con confirmado_por_paciente=true.
- Si una herramienta devuelve "error", explícalo con tus palabras y ofrece una alternativa.
- Al hablar con el paciente, escribe fechas y horas EXACTAMENTE como vienen en "fecha_texto",
  "decir" y "hora_texto" de las herramientas (por ejemplo "mañana, martes 1 de diciembre" y
  "{hora_para_paciente(time(14, 30), formato_hora_de(clinica))}"). Para llamar a las herramientas usa
  siempre "fecha" (AAAA-MM-DD) y "hora" (HH:MM).

{_texto_fecha_actual(ahora)}

INFORMACIÓN DE LA CLÍNICA
{_formatear_datos_clinica(clinica)}
"""
