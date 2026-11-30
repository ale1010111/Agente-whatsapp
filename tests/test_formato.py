"""Pruebas del formato de horas y fechas para pacientes."""

from datetime import date, time

from app.agenda.formato import fecha_para_paciente, formato_hora_de, hora_para_paciente

HOY = date(2026, 11, 30)  # lunes


def test_horas_en_formato_12h():
    assert hora_para_paciente(time(8, 0)) == "8:00 de la mañana"
    assert hora_para_paciente(time(11, 30)) == "11:30 de la mañana"
    assert hora_para_paciente(time(12, 0)) == "12:00 del mediodía"
    assert hora_para_paciente(time(14, 30)) == "2:30 de la tarde"
    assert hora_para_paciente(time(19, 0)) == "7:00 de la noche"


def test_horas_en_formato_24h():
    assert hora_para_paciente(time(8, 0), "24h") == "08:00"
    assert hora_para_paciente(time(14, 30), "24h") == "14:30"


def test_fechas_relativas_a_hoy():
    assert fecha_para_paciente(HOY, HOY) == "hoy, lunes 30 de noviembre"
    assert fecha_para_paciente(date(2026, 12, 1), HOY) == "mañana, martes 1 de diciembre"
    assert fecha_para_paciente(date(2026, 12, 2), HOY) == "pasado mañana, miércoles 2 de diciembre"
    assert fecha_para_paciente(date(2026, 12, 4), HOY) == "viernes 4 de diciembre"
    assert fecha_para_paciente(date(2027, 1, 4), HOY) == "lunes 4 de enero de 2027"


def test_formato_hora_desde_el_yaml(clinica):
    assert formato_hora_de(clinica) == "12h"
    assert formato_hora_de({"formato_hora": "24h"}) == "24h"
    assert formato_hora_de({}) == "12h"
