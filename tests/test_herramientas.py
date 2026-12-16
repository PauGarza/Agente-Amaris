from amaris.herramientas import resolver_envase, resolver_nombre

ENVASES = [
    {"id": i, "tipo": t, "ml": ml, "color": c} for i, t, ml, c in [
        ("BMalla", "bolsa de malla 10x15 cm", None, None), ("F20Tr", "frasco", 20, "transparente"),
        ("P10Ne", "pestañas", 10, "negro"), ("P10Pl", "pestañas", 10, "plateado"), ("P12Pl", "pestañas", 12, "plateado"),
        ("R10Az", "roll on", 10, "azul"), ("R10Ca", "roll on", 10, "café"), ("R10Ro", "roll on", 10, "rosa"),
        ("R10Tr", "roll on", 10, "transparente"), ("R10Ve", "roll on", 10, "verde"), ("R2Ca", "roll on", 2, "café"),
        ("R5Ca", "roll on", 5, "café"), ("V1Ca", "vial", 1, "café"), ("V2Ca", "vial", 2, "café"),
        ("V5Ca", "vial", 5, "café"),
    ]
]


def id_de(texto):
    envase, _ = resolver_envase(texto, ENVASES)
    return envase["id"] if envase else None


def test_envase_por_codigo_sin_importar_mayusculas():
    assert id_de("P12Pl") == "P12Pl"
    assert id_de("r10ve") == "R10Ve"


def test_envase_por_descripcion():
    assert id_de("pestañas 12 ml plateado") == "P12Pl"
    assert id_de("pestañas 12ml plateadas") == "P12Pl"
    assert id_de("roll on 10 ml verde") == "R10Ve"
    assert id_de("rollon transparente") == "R10Tr"
    assert id_de("bolsas") == "BMalla"
    assert id_de("vial 5 ml") == "V5Ca"


def test_envase_ambiguo_regresa_candidatos():
    envase, candidatos = resolver_envase("pestañas plateado", ENVASES)
    assert envase is None
    assert {c["id"] for c in candidatos} == {"P10Pl", "P12Pl"}


def test_envase_en_plural_o_en_ingles():
    assert id_de("roll on transparentes") == "R10Tr"
    assert id_de("roll on transparent") == "R10Tr"
    assert id_de("rolls azules") == "R10Az"
    assert id_de("viales cafés de 2 ml") == "V2Ca"
    assert id_de("pestañas negras") == "P10Ne"


def test_envase_con_color_desconocido_no_asume_cafe():
    envase, candidatos = resolver_envase("roll on morado", ENVASES)
    assert envase is None
    assert "R10Tr" in {c["id"] for c in candidatos}


def test_envase_sin_pistas_no_adivina():
    assert resolver_envase("algo raro", ENVASES) == (None, [])

CLAVES = {
    "lavanda": "L1",
    "lavender": "L1",
    "menta": "M1",
    "naranja": "N1",
    "naranja silvestre": "N1",
    "arbol de te": "T1",
    "melaleuca": "T1",
    "eucalipto": "E1",
    "eucalipto limon": "E2",
    "limon verde": "L2",
}


def test_nombre_exacto_sin_acentos_ni_mayusculas():
    assert resolver_nombre("Lavanda", CLAVES) == ("L1", [])
    assert resolver_nombre("ÁRBOL DE TÉ", CLAVES) == ("T1", [])


def test_alias_e_ingles():
    assert resolver_nombre("melaleuca", CLAVES) == ("T1", [])
    assert resolver_nombre("lavender", CLAVES) == ("L1", [])


def test_error_de_dedo_da_sugerencias():
    aceite, sugerencias = resolver_nombre("lavnda", CLAVES)
    assert aceite is None
    assert "lavanda" in sugerencias


def test_palabra_ambigua_no_adivina():
    aceite, _ = resolver_nombre("limon", CLAVES)
    assert aceite is None


def test_buscar_en_lista_por_catalogo_o_por_texto():
    from amaris.herramientas import buscar_en_lista
    pendientes = [{"id": 1, "producto": "Copaiba", "aceite_id": "C1", "cantidad": 1},
                  {"id": 2, "producto": "aceite de ricino", "aceite_id": None, "cantidad": 1}]
    assert buscar_en_lista(pendientes, "copaiba", "C1")["id"] == 1
    assert buscar_en_lista(pendientes, "ricino", None)["id"] == 2
    assert buscar_en_lista(pendientes, "Aceite de Ricino", None)["id"] == 2
    assert buscar_en_lista(pendientes, "lavanda", "L1") is None


def test_leer_presentacion_de_un_aceite():
    from amaris.herramientas import leer_presentacion
    assert leer_presentacion("eucalipto de 1 ml") == {"aceite": "eucalipto", "envase": "vial 1 ml"}
    assert leer_presentacion("Eucalipto vial 1 ml") == {"aceite": "eucalipto", "envase": "vial 1 ml"}
    assert leer_presentacion("lavanda en vial de 2 ml") == {"aceite": "lavanda", "envase": "vial 2 ml"}
    assert leer_presentacion("vial de 5 ml de menta") == {"aceite": "menta", "envase": "vial 5 ml"}
    assert leer_presentacion("vial de menta") == {"aceite": "menta", "envase": "vial"}
    assert leer_presentacion("lavanda vial") == {"aceite": "lavanda", "envase": "vial"}
    assert leer_presentacion("touch de lavanda") == {"aceite": "lavanda", "envase": "R10Ca"}
    assert leer_presentacion("Lavanda Touch") == {"aceite": "lavanda", "envase": "R10Ca"}
    assert leer_presentacion("Dormir") is None


def test_envase_sin_color_es_cafe_y_roll_on_de_10():
    assert id_de("roll on") == "R10Ca"
    assert id_de("roll on 5 ml") == "R5Ca"
    assert id_de("Touch") == "R10Ca"
    assert id_de("roll on rosa") == "R10Ro"
    envase, candidatos = resolver_envase("vial", ENVASES)
    assert envase is None and len(candidatos) == 3


def test_mezcla_de_varios_aceites_exige_gotas():
    import pytest
    from pydantic import ValidationError
    from amaris.modelos import CotizarEntrada
    with pytest.raises(ValidationError):
        CotizarEntrada(ingredientes=[{"aceite": "lavanda"}, {"aceite": "menta", "gotas": 5}])
    with pytest.raises(ValidationError):
        CotizarEntrada(ingredientes=[{"aceite": "lavanda", "gotas": 5}], aceite_solo="menta")
    assert CotizarEntrada(aceite_solo="lavanda", presentacion="touch").aceite_solo == "lavanda"


def test_roll_on_cafe_sin_tamano_es_el_de_10():
    assert id_de("roll on café") == "R10Ca"


PORTADORES = [{"id": "AFC", "nombre": "Aceite Fraccionado de Coco"}, {"id": "ALMENDRAS", "nombre": "Aceite Almendras"},
              {"id": "RICINO", "nombre": "Aceite Ricino"}]


def test_portador_por_como_lo_dice_pau():
    from amaris.herramientas import portador_de_texto
    assert portador_de_texto("coco", PORTADORES)["id"] == "AFC"
    assert portador_de_texto("aceite de coco fraccionado", PORTADORES)["id"] == "AFC"
    assert portador_de_texto("AFC", PORTADORES)["id"] == "AFC"
    assert portador_de_texto("aceite de ricino", PORTADORES)["id"] == "RICINO"
    assert portador_de_texto("almendra", PORTADORES)["id"] == "ALMENDRAS"
    assert portador_de_texto("lavanda", PORTADORES) is None
    assert portador_de_texto("aceite", PORTADORES) is None


def test_singular_y_plural():
    from amaris.herramientas import singular_y_plural
    assert "verrugas" in singular_y_plural("verruga")
    assert "dolor" in singular_y_plural("dolores")
    assert "colico" in singular_y_plural("colicos")
