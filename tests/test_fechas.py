from datetime import date

from amaris.fechas import fecha_corta, leer_fecha

JUEVES = date(2026, 11, 19)


def test_palabras():
    assert leer_fecha("hoy", JUEVES) == JUEVES
    assert leer_fecha("mañana", JUEVES) == date(2026, 11, 20)
    assert leer_fecha("Pasado mañana", JUEVES) == date(2026, 11, 21)


def test_dia_de_la_semana_es_el_proximo():
    assert leer_fecha("viernes", JUEVES) == date(2026, 11, 20)
    assert leer_fecha("el miércoles", JUEVES) == date(2026, 11, 25)
    assert leer_fecha("jueves", JUEVES) == date(2026, 11, 26)


def test_numeros_y_meses():
    assert leer_fecha("25/11", JUEVES) == date(2026, 11, 25)
    assert leer_fecha("25 nov", JUEVES) == date(2026, 11, 25)
    assert leer_fecha("3 de diciembre", JUEVES) == date(2026, 12, 3)
    assert leer_fecha("5/1", JUEVES) == date(2027, 1, 5)
    assert leer_fecha("5/1/27", JUEVES) == date(2027, 1, 5)


def test_fecha_que_ya_paso_sin_anio_es_del_proximo():
    assert leer_fecha("10 nov", JUEVES) == date(2027, 11, 10)


def test_no_entiende():
    assert leer_fecha("la otra semana", JUEVES) is None
    assert leer_fecha("31/02", JUEVES) is None


def test_fecha_corta():
    assert fecha_corta(JUEVES, JUEVES) == "hoy (jue 19 nov)"
    assert fecha_corta(date(2026, 11, 25), JUEVES) == "mié 25 nov"
    assert fecha_corta(date(2026, 11, 17), JUEVES) == "mar 17 nov ⏰ atrasado"
    assert fecha_corta(None, JUEVES) == "sin fecha"


def test_proximo_y_formato_iso():
    assert leer_fecha("el próximo lunes", JUEVES) == date(2026, 11, 23)
    assert leer_fecha("este sábado", JUEVES) == date(2026, 11, 21)
    assert leer_fecha("2026-11-27", JUEVES) == date(2026, 11, 27)


def test_fecha_larga_para_el_prompt():
    from amaris.fechas import fecha_larga
    assert fecha_larga(JUEVES) == "jueves 19 de noviembre de 2026"
