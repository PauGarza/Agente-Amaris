from amaris.lista_precios import separar_cantidad
from amaris.normalizar import clave
from amaris.recetas_excel import separar_nombre


def test_clave_quita_acentos_espacios_y_marcas():
    assert clave("  Melaleuca ") == "melaleuca"
    assert clave("Óregano") == clave("Orégano") == "oregano"
    assert clave("On Guard®") == "on guard"


def test_separar_cantidad():
    assert separar_cantidad("15 mL") == (15.0, "ml")
    assert separar_cantidad("115ml") == (115.0, "ml")
    assert separar_cantidad("125 perlas") == (125.0, "perlas")
    assert separar_cantidad("N/A") == (None, None)


def test_separar_nombre_de_receta():
    assert separar_nombre("Barba (frasco 5ml)") == ("Barba", 5.0)
    assert separar_nombre("Apapacho 10 ml") == ("Apapacho", 10.0)
    assert separar_nombre("Ansiedad 2ml") == ("Ansiedad", 2.0)
    assert separar_nombre("Psoriasis") == ("Psoriasis", None)


def test_clave_entiende_acentos_en_html():
    from amaris.normalizar import clave
    assert clave("Mam&aacute; Lupita") == clave("Mamá Lupita") == clave("Mam%C3%A1 Lupita") == "mama lupita"
