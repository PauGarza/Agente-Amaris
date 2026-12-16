from evals.comparar import calificar, coincide


def test_texto_sin_acentos_y_contenido():
    assert coincide("apapacho", "Apapacho")
    assert coincide("vial", "vial 5 ml")
    assert coincide("arbol de te", "Árbol de Té")
    assert coincide("digestzen", "Digest Zen")
    assert not coincide("menta", "lavanda")


def test_numeros_booleanos_y_none():
    assert coincide(3, 3.0)
    assert not coincide(3, "3")
    assert coincide(True, True) and not coincide(True, 1)
    assert coincide(None, None) and not coincide(None, "algo")


def test_diccionarios_y_listas():
    real = {"cliente": "Daniela", "mezclas": [{"receta": "Psoriasis", "cantidad": 2, "precio_unitario": None}],
            "entrega": "el viernes"}
    assert coincide({"cliente": "daniela", "mezclas": [{"receta": "psoriasis", "cantidad": 2}], "entrega": "viernes"},
                    real)
    assert not coincide({"mezclas": [{"receta": "psoriasis"}, {"receta": "dormir"}]}, real)


def test_calificar_caso():
    caso = {"herramienta": "alcanza_receta", "argumentos": {"receta": "apapacho", "cantidad": 3},
            "propuesta": False, "texto_contiene": ["sí te alcanza"]}
    llamadas = [{"herramienta": "alcanza_receta", "argumentos": '{"receta": "Apapacho", "cantidad": 3}'}]
    assert calificar(caso, llamadas, ["🟢 <b>Sí te alcanza</b>."], False)["todo"]
    mal = calificar(caso, [{"herramienta": "buscar_receta", "argumentos": '{"nombre": "apapacho"}'}], [], False)
    assert not mal["herramienta"] and not mal["todo"]


def test_varias_herramientas_aceptadas():
    caso = {"herramienta": ["responder", "buscar_aceite"], "texto_contiene": ["/ajuste"]}
    llamadas = [{"herramienta": "buscar_aceite", "argumentos": '{"nombre": "coco"}'}]
    assert calificar(caso, llamadas, ["usa /ajuste coco 80"], False)["todo"]


def test_caso_de_decision_exige_el_paso_siguiente():
    caso = {"herramienta": "alcanza_receta", "argumentos": {"cantidad": 3},
            "despues": "proponer_pedido", "argumentos_despues": {"cliente": "daniela"}}
    consulta = {"herramienta": "alcanza_receta", "argumentos": '{"receta": "apapacho", "cantidad": 3, "luego": "x"}'}
    pedido = {"herramienta": "proponer_pedido", "argumentos": '{"cliente": "Daniela"}'}
    assert calificar(caso, [consulta, pedido], [], True)["todo"]
    assert not calificar(caso, [consulta], [], False)["herramienta"]
    assert not calificar(caso, [pedido, consulta], [], True)["herramienta"]


def test_caso_de_decision_prohibe_la_otra_rama():
    caso = {"herramienta": "alcanza_receta", "sin": ["proponer_pedido"]}
    consulta = {"herramienta": "alcanza_receta", "argumentos": '{"receta": "apapacho", "cantidad": 500}'}
    assert calificar(caso, [consulta], [], False)["todo"]
    pedido = {"herramienta": "proponer_pedido", "argumentos": "{}"}
    assert not calificar(caso, [consulta, pedido], [], True)["todo"]
