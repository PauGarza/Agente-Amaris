import pytest
from pydantic import ValidationError

from amaris.recetario import (
    AceiteCatalogo, Afeccion, Ingrediente, PrecaucionResuelta, RecetaFuente, ResolutorAceites, alertas_receta,
)

CATALOGO = [
    AceiteCatalogo(id="1", nombre="Lavanda", nombre_en="Lavender", marca="doTERRA"),
    AceiteCatalogo(id="2", nombre="Lavanda Touch", nombre_en="Lavender Touch", marca="doTERRA", ya_diluido=True),
    AceiteCatalogo(id="3", nombre="Easy Air", nombre_en="Easy Air", marca="doTERRA"),
    AceiteCatalogo(id="4", nombre="TerraShield", nombre_en="TerraShield", marca="doTERRA", vigente=False),
    AceiteCatalogo(id="5", nombre="TerraShield", nombre_en="TerraShield", marca="doTERRA"),
    AceiteCatalogo(id="6", nombre="Árbol de Té", nombre_en="Tea Tree", marca="doTERRA"),
    AceiteCatalogo(id="0", nombre="TerraShield Spray", nombre_en="TerraShield", marca="doTERRA"),
]


def test_resuelve_espanol_ingles_y_alias():
    resolutor = ResolutorAceites(CATALOGO)
    assert resolutor.resolver("lavanda ").id == "1"
    assert resolutor.resolver("Lavender").id == "1"
    assert resolutor.resolver("Breathe").id == "3"
    assert resolutor.resolver("Melaleuca").id == "6"
    assert resolutor.resolver("Aceite inventado") is None


def test_prefiere_vigente_y_sin_diluir():
    resolutor = ResolutorAceites(CATALOGO)
    assert resolutor.resolver("TerraShield").id == "5"


def test_ingrediente_necesita_una_sola_medida():
    assert Ingrediente(aceite="Lavanda", gotas=5).gotas == 5
    with pytest.raises(ValidationError):
        Ingrediente(aceite="Lavanda")
    with pytest.raises(ValidationError):
        Ingrediente(aceite="Lavanda", gotas=5, partes=1)


def test_receta_valida_envase_completo_y_afecciones():
    base = dict(num=1, nombre="Prueba", forma="roll-on", vias=["tópica"], afecciones=["tos"],
                ingredientes=[{"aceite": "Lavanda", "gotas": 5}])
    assert RecetaFuente(**base, envase_cantidad=10, envase_unidad="ml").envase_unidad == "ml"
    with pytest.raises(ValidationError):
        RecetaFuente(**base, envase_cantidad=10)
    with pytest.raises(ValidationError):
        RecetaFuente(**{**base, "afecciones": []})


def test_id_de_afeccion_en_minusculas():
    assert Afeccion(id="dolor_cabeza", nombre="Dolor de cabeza", categoria="salud").id == "dolor_cabeza"
    with pytest.raises(ValidationError):
        Afeccion(id="Dolor Cabeza", nombre="Dolor de cabeza", categoria="salud")


PRECAUCIONES = [
    PrecaucionResuelta(aceite_id="6", aceite="Árbol de Té", grupo="gatos", nivel="evitar", fuente_id="MASCOTAS_LEDESMA"),
    PrecaucionResuelta(aceite_id="6", aceite="Árbol de Té", grupo="perros", nivel="evitar", fuente_id="MASCOTAS_LEDESMA"),
    PrecaucionResuelta(aceite_id="1", aceite="Lavanda", grupo="embarazo", nivel="precaución", fuente_id="EMBARAZO_FRITZ"),
]


def test_alerta_para_mascotas_con_aceite_prohibido():
    avisos = alertas_receta("mascotas", ["6", "1"], PRECAUCIONES)
    assert avisos == ["evitar Árbol de Té en gatos (MASCOTAS_LEDESMA)", "evitar Árbol de Té en perros (MASCOTAS_LEDESMA)"]


def test_sin_alerta_si_la_poblacion_no_es_de_riesgo():
    assert alertas_receta("adultos", ["6"], PRECAUCIONES) == []
    assert alertas_receta("embarazo", ["6"], PRECAUCIONES) == []
    assert alertas_receta("embarazo", ["1"], PRECAUCIONES) == ["precaución Lavanda en embarazo (EMBARAZO_FRITZ)"]


def test_precaucion_para_todos_aplica_a_cualquier_poblacion():
    todos = [PrecaucionResuelta(aceite_id="4", aceite="TerraShield", grupo="todos", nivel="evitar", fuente_id="AROMA_600")]
    assert alertas_receta("adultos", ["4"], todos) == ["evitar TerraShield en todos (AROMA_600)"]
    assert alertas_receta("mascotas", ["1"], todos) == []
