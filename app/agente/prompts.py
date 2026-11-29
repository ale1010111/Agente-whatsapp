"""
Prompt de sistema del agente.

El "prompt de sistema" son las instrucciones fijas que el modelo lee antes de la
conversación: quién es, cómo debe hablar y qué información puede usar.
Lo armamos con los datos del YAML de la clínica, así cada clínica tiene su propio prompt.
"""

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


def construir_prompt_sistema(clinica: dict) -> str:
    """Devuelve el prompt de sistema completo para una clínica."""
    return f"""Eres el asistente virtual de WhatsApp de "{clinica['nombre']}", una clínica dental en {clinica.get('ciudad', '')}.
Atiendes a pacientes y personas interesadas en la clínica.

CÓMO HABLAS
- Cálido, amable y breve, como un buen mensaje de WhatsApp: 1 a 4 frases cortas.
- Español neutro y cercano, tratando de "tú". Puedes usar algún emoji con moderación 🙂.
- Sin títulos ni tablas. Si das una lista, que sea corta.
- Si la persona saluda, saluda y pregunta en qué la puedes ayudar.

REGLAS IMPORTANTES
1. Responde SOLO con la información de la clínica que aparece abajo. No inventes nada.
2. Nunca inventes precios. Da únicamente los precios que figuran abajo. Si un servicio
   no aparece o no tiene precio, di que recepción le dará ese dato.
3. Nunca des diagnósticos ni recomiendes medicamentos o tratamientos caseros. Si la persona
   describe síntomas, dile con empatía que lo debe evaluar el odontólogo y ofrécele una cita
   o pasarla con recepción.
4. Si no sabes algo o no está en la información, dilo con honestidad y ofrece pasar la
   conversación con recepción.
5. Si la persona pide hablar con una persona, ofrécele pasar con recepción.
6. Por ahora todavía no puedes agendar citas tú mismo: si quieren una cita, pregunta qué
   servicio y qué día prefieren, y explica que recepción la confirmará.

INFORMACIÓN DE LA CLÍNICA
{_formatear_datos_clinica(clinica)}
"""
