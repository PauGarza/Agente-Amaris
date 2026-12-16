from datetime import date

from amaris.bot import COMANDOS, LIMITE_TELEGRAM, argumentos, parsear_cotizacion, parsear_entrada, parsear_pedido, partir

JUEVES = date(2026, 11, 19)


def test_nueva_receta_completa():
    from amaris.bot import parsear_nueva_receta
    assert parsear_nueva_receta("Calma: lavanda 10, cedro 5 en vial 5 ml; precio 180") == {
        "nombre": "Calma", "ingredientes": [{"aceite": "lavanda", "gotas": 10.0}, {"aceite": "cedro", "gotas": 5.0}],
        "precio_fijo": 180.0, "envase": "vial 5 ml"}


def test_nueva_receta_sin_envase_ni_precio_y_errores():
    from amaris.bot import parsear_nueva_receta
    assert parsear_nueva_receta("Calma: lavanda 20") == {
        "nombre": "Calma", "ingredientes": [{"aceite": "lavanda", "gotas": 20.0}], "precio_fijo": None}
    assert "nombre" in parsear_nueva_receta("lavanda 20")["error"]
    assert "precio" in parsear_nueva_receta("Calma: lavanda 20; barata")["error"]


def test_pedido_completo():
    d = parsear_pedido("Ana López: 2 Dormir, Psoriasis a 150, Cabeza x3; entrega viernes; por confirmar; nota sin lavanda",
                       JUEVES)
    assert d["cliente"] == "Ana López"
    assert d["mezclas"] == [{"receta": "Dormir", "cantidad": 2, "precio_unitario": None},
                            {"receta": "Psoriasis", "cantidad": 1, "precio_unitario": 150.0},
                            {"receta": "Cabeza", "cantidad": 3, "precio_unitario": None}]
    assert d["fecha_entrega"] == date(2026, 11, 20)
    assert d["por_confirmar"] is True
    assert d["nota"] == "sin lavanda"


def test_pedido_minimo_y_con_y():
    d = parsear_pedido("Daniela: Psoriasis y 2 Dormir", JUEVES)
    assert [m["receta"] for m in d["mezclas"]] == ["Psoriasis", "Dormir"]
    assert d["fecha_entrega"] is None and d["por_confirmar"] is False


def test_pedido_errores():
    assert "dos puntos" in parsear_pedido("Ana 2 Dormir", JUEVES)["error"]
    assert "fecha" in parsear_pedido("Ana: Dormir; entrega pronto", JUEVES)["error"]
    assert "No entendí" in parsear_pedido("Ana: Dormir; urgente", JUEVES)["error"]


def test_entrada_aceite_con_ml_y_cantidad():
    d = parsear_entrada("lavanda 15 ml x2")
    assert (d["aceite"], d["ml"], d["cantidad"], d["numero"]) == ("lavanda", 15.0, 2, None)


def test_entrada_aceite_con_cantidad_al_inicio_o_al_final():
    assert parsear_entrada("2 lavanda")["numero"] == 2
    assert parsear_entrada("2 lavanda")["aceite"] == "lavanda"
    assert parsear_entrada("arbol de te 3")["aceite"] == "arbol de te"
    assert parsear_entrada("arbol de te 3")["numero"] == 3


def test_entrada_envase_conserva_su_descripcion():
    d = parsear_entrada("roll on 10 ml café 24")
    assert (d["envase"], d["numero"]) == ("roll on 10 ml café", 24)
    d = parsear_entrada("R10Ca 24")
    assert (d["envase"], d["numero"]) == ("R10Ca", 24)


def test_entrada_ml_al_inicio_no_es_cantidad():
    d = parsear_entrada("5ml cardamomo")
    assert (d["aceite"], d["ml"], d["numero"]) == ("cardamomo", 5.0, None)


def test_cotizar_un_aceite():
    assert parsear_cotizacion("lavanda 20") == ([{"aceite": "lavanda", "gotas": 20.0}], None, [])


def test_cotizar_varios_aceites_y_envase():
    assert parsear_cotizacion("lavanda 10, menta 5 en vial 5 ml") == (
        [{"aceite": "lavanda", "gotas": 10.0}, {"aceite": "menta", "gotas": 5.0}], "vial 5 ml", [])


def test_cotizar_numero_antes_y_palabra_gotas():
    assert parsear_cotizacion("20 gotas de arbol de te y 3 incienso") == (
        [{"aceite": "arbol de te", "gotas": 20.0}, {"aceite": "incienso", "gotas": 3.0}], None, [])
    assert parsear_cotizacion("lavanda 20 gotas") == ([{"aceite": "lavanda", "gotas": 20.0}], None, [])


def test_cotizar_avisa_partes_sin_numero():
    assert parsear_cotizacion("lavanda en vial 2 ml") == ([{"aceite": "lavanda"}], "vial 2 ml", [])
    assert parsear_cotizacion("lavanda 10 y menta") == ([{"aceite": "lavanda", "gotas": 10.0}], None, ["menta"])
    assert parsear_cotizacion("lavanda 10 5") == ([], None, ["lavanda 10 5"])


def test_nueva_receta_con_aceite_sin_gotas_es_error():
    from amaris.bot import parsear_nueva_receta
    assert "cedro" in parsear_nueva_receta("Calma: lavanda 10, cedro")["error"]


def test_alcanza_cantidad_al_inicio_al_final_o_sin_cantidad():
    from amaris.bot import parsear_alcanza
    assert parsear_alcanza("apapacho 3") == {"receta": "apapacho", "cantidad": 3}
    assert parsear_alcanza("3 apapacho") == {"receta": "apapacho", "cantidad": 3}
    assert parsear_alcanza("apapacho x3") == {"receta": "apapacho", "cantidad": 3}
    assert parsear_alcanza("apapacho") == {"receta": "apapacho", "cantidad": 1}
    assert parsear_alcanza("pulmón touch 500") == {"receta": "pulmón touch", "cantidad": 500}

POR_NOMBRE = {c.nombre: c for c in COMANDOS}


def test_mensaje_corto_no_se_parte():
    assert partir("hola\n\nadiós") == ["hola\n\nadiós"]


def test_mensaje_largo_se_parte_entre_parrafos():
    parrafo = "x" * 1500
    partes = partir("\n\n".join([parrafo] * 5))
    assert len(partes) == 3
    assert all(len(p) <= LIMITE_TELEGRAM for p in partes)
    assert "".join(partes).count("x") == 1500 * 5


def test_poblacion_al_final_se_separa():
    assert argumentos(POR_NOMBRE["recetas"], ["dolor", "de", "cabeza", "niños"]) == {
        "poblacion": "niños", "afeccion": "dolor de cabeza"}


def test_una_sola_palabra_no_se_toma_como_poblacion():
    assert argumentos(POR_NOMBRE["recetas"], ["embarazo"]) == {"afeccion": "embarazo"}


def test_otros_comandos_no_buscan_poblacion():
    assert argumentos(POR_NOMBRE["precio"], ["deep", "blue", "niños"]) == {"producto": "deep blue niños"}


def test_error_de_validacion_en_palabras_claras():
    import pytest
    from pydantic import ValidationError
    from amaris.modelos import PedidoEntrada
    from amaris.textos import texto_error_validacion
    with pytest.raises(ValidationError) as error:
        PedidoEntrada(cliente="Ana", mezclas=[{"receta": "Dormir", "cantidad": 5000}])
    assert "cantidad: máximo 1000" in texto_error_validacion(error.value)


def test_pedido_del_llm_sin_fecha_aunque_mande_null():
    from amaris.modelos import PedidoTextoEntrada
    assert PedidoTextoEntrada(cliente="Ana", mezclas=[{"receta": "Dormir"}], entrega="null").entrega is None
    assert PedidoTextoEntrada(cliente="Ana", mezclas=[{"receta": "Dormir"}], entrega=" viernes ").entrega == "viernes"


def test_vial_y_touch_por_comando():
    from amaris.bot import parsear_presentacion
    assert parsear_presentacion("eucalipto 1", "vial") == {"aceite": "eucalipto", "envase": "vial 1 ml"}
    assert parsear_presentacion("lavanda 2 ml", "vial") == {"aceite": "lavanda", "envase": "vial 2 ml"}
    assert parsear_presentacion("arbol de te", "vial") == {"aceite": "arbol de te", "envase": "vial"}
    assert parsear_presentacion("lavanda", "touch") == {"aceite": "lavanda", "envase": "R10Ca"}


def test_nueva_receta_de_un_aceite_sin_gotas_es_error():
    from amaris.bot import parsear_nueva_receta
    assert "/vial" in parsear_nueva_receta("Calma: lavanda")["error"]


def test_venta_entregada_hoy_con_metodo_de_pago():
    from amaris.bot import parsear_venta
    d = parsear_venta("Daniela: 2 Psoriasis a 150; efectivo; nota cumpleaños", JUEVES)
    assert d["mezclas"] == [{"receta": "Psoriasis", "cantidad": 2, "precio_unitario": 150.0}]
    assert (d["vendido"], d["metodo_pago"], d["fecha_entrega"], d["nota"]) == (True, "efectivo", JUEVES, "cumpleaños")
    assert parsear_venta("Daniela: Dormir", JUEVES)["metodo_pago"] is None


def test_ajuste_frasco_o_aceite_con_ml():
    from amaris.bot import parsear_ajuste
    assert parsear_ajuste("F062 3") == {"frasco": "F062", "ml": 3.0}
    assert parsear_ajuste("arbol de te 2,5 ml") == {"frasco": "arbol de te", "ml": 2.5}
    assert parsear_ajuste("lavanda") is None


def test_lista_de_compras_con_cantidad():
    from amaris.bot import parsear_lista
    assert parsear_lista("aceite de ricino") == {"producto": "aceite de ricino", "cantidad": 1}
    assert parsear_lista("2 roll on café") == {"producto": "roll on café", "cantidad": 2}
    assert parsear_lista("lavanda x3") == {"producto": "lavanda", "cantidad": 3}


def test_texto_de_clientes_con_pedidos_y_deuda():
    from amaris.modelos import ClienteResumen
    from amaris.textos import texto_clientes
    texto = texto_clientes([ClienteResumen(id="C001", nombre="Daniela", activo=True, notas=None, compras=3,
                                           ultima_compra="20/11/2026", ventas_excel=1, pedidos=2, por_cobrar=300)])
    assert "3 compra(s) (1 del Excel, 2 pedido(s)), la última el 20/11/2026 · 💵 debe $300" in texto


def test_receta_muestra_lo_que_aporta_cada_aceite_al_costo():
    from amaris.modelos import IngredienteReceta, PartidaCosto, RecetaDetalle
    from amaris.textos import texto_receta
    r = RecetaDetalle(
        encontrada=True, buscado="barba", nombre="Barba", envase="vial 1 ml café", diluir=False, total_gotas=5,
        ingredientes=[IngredienteReceta(aceite="Cedro", gotas=5, ml_en_inventario=0.1, alcanza=False)],
        desglose=[PartidaCosto(concepto="Cedro", tipo="aceite", cantidad=5, unidad="gotas", precio_unitario=1.39,
                               costo=6.96),
                  PartidaCosto(concepto="vial 1 ml café", tipo="envase", cantidad=1, unidad="pieza",
                               precio_unitario=1.3, costo=1.3)],
        costo=8.26, precio_sugerido=15)
    texto = texto_receta(r)
    assert "• Cedro: 5 gotas × $1.39 = <b>$6.96</b> ⚠️" in texto
    assert "• vial 1 ml café: <b>$1.30</b>" in texto


def test_propiedades_de_receta_por_aceite_y_en_comun():
    from amaris.modelos import AceitePropiedades, AfeccionComun, AfeccionMencionada, Precaucion, PropiedadesReceta
    from amaris.textos import texto_propiedades_receta
    p = PropiedadesReceta(
        encontrada=True, buscado="barba", nombre="Barba", delicada=False,
        aceites=[AceitePropiedades(aceite="Romero", gotas=4,
                                   afecciones=[AfeccionMencionada(afeccion="Caída de cabello", fuentes=9, delicada=False)],
                                   precauciones=[Precaucion(grupo="embarazo", nivel="evitar", razon=None, fuente="X")]),
                 AceitePropiedades(aceite="Midnight Forest", gotas=10)],
        comunes=[AfeccionComun(afeccion="Estrés", aceites=["Cedro", "Romero"], delicada=False)])
    texto = texto_propiedades_receta(p)
    assert "<b>Romero</b> · 4 gotas\n  Caída de cabello (9)\n  ⚠️ evitar en embarazo" in texto
    assert "Midnight Forest</b> · 10 gotas\n  El recetario no tiene usos" in texto
    assert "• Estrés: Cedro, Romero" in texto
    assert "atención médica" not in texto


def test_seguridad_marca_lo_que_hay_que_evitar_y_lo_que_no_tiene_advertencia():
    from amaris.modelos import Precaucion, SeguridadAceite, SeguridadAceites
    from amaris.textos import texto_seguridad
    s = SeguridadAceites(grupo="perros", aceites=[
        SeguridadAceite(aceite="Clavo", advertencias=[Precaucion(grupo="perros", nivel="evitar", razon="Convulsiones.",
                                                                 fuente="X")]),
        SeguridadAceite(aceite="Limón", fotosensible="varias horas sin sol")])
    texto = texto_seguridad(s)
    assert "<b>Clavo</b>\n  ⛔ evitar en perros: Convulsiones." in texto
    assert "<b>Limón</b>\n  🟢 Sin advertencias en perros en tus fuentes.\n  ☀️ Fotosensible: varias horas sin sol" in texto
    assert "no garantiza que sea seguro" in texto


def test_aceites_para_afeccion_en_mascotas_muestra_advertencias():
    from amaris.modelos import AceiteRecomendado, AceitesParaAfeccion, Precaucion
    from amaris.textos import texto_aceites_para
    a = AceitesParaAfeccion(encontrada=True, buscado="verruga", afeccion="Verrugas", poblacion="mascotas", aceites=[
        AceiteRecomendado(id="1", nombre="Clavo", fuentes=1, recetas=0, ml_en_inventario=0,
                          advertencias=[Precaucion(grupo="perros", nivel="evitar", razon=None, fuente="X")]),
        AceiteRecomendado(id="2", nombre="Limón", fuentes=2, recetas=0, ml_en_inventario=0)])
    texto = texto_aceites_para(a)
    assert "Verrugas</b> en mascotas" in texto
    assert "⚪ Clavo (1)\n    ⛔ evitar en perros" in texto
    assert "✅ Sin advertencias en mascotas en tus fuentes: Limón" in texto


def test_venta_de_regalo_no_queda_por_cobrar():
    from amaris.modelos import MezclaPropuesta, PropuestaPedido
    from amaris.textos import texto_propuesta_pedido
    mezcla = MezclaPropuesta(receta_id="R1", receta="Pestañas", cantidad=2, precio_unitario=0, precio_origen="pedido",
                             subtotal=0)
    venta = PropuestaPedido(valida=True, vendido=True, cliente="Paola", mezclas=[mezcla], total=0)
    assert "🎁 regalo, no queda por cobrar" in texto_propuesta_pedido(venta, JUEVES)
    assert "💵 queda por cobrar" in texto_propuesta_pedido(venta.model_copy(update={"total": 10}), JUEVES)
    pedido = PropuestaPedido(valida=True, cliente="Paola", mezclas=[mezcla], total=0)
    assert "🎁 Es un regalo" in texto_propuesta_pedido(pedido, JUEVES)


def test_falta_de_relleno_explica_como_registrarlo():
    from amaris.pedidos import falta_de_relleno
    texto = falta_de_relleno("Aceite Ricino", 18.88, 0)
    assert texto.startswith("No alcanza Aceite Ricino: necesitas 18.88 ml y el inventario dice 0.")
    assert "/ajuste" in texto


def test_propuesta_de_modificar_pedido_muestra_antes_y_despues():
    from amaris.modelos import MezclaPropuesta, PropuestaModificarPedido
    from amaris.textos import texto_propuesta_modificar
    p = PropuestaModificarPedido(
        valida=True, pedido_id="P001", cliente="Rodrigo", antes=["1 × Barba a $155", "1 × Dormir a $115"],
        hechas=["1 × Dormir a $115"], quitar_ids=[7], fecha_antes=None, fecha_entrega=date(2026, 11, 20),
        cambia_fecha=True, total_antes=270, total=425,
        nuevas=[MezclaPropuesta(receta_id="R1", receta="Barba", cantidad=2, precio_unitario=155, precio_origen="pedido",
                                subtotal=310)])
    texto = texto_propuesta_modificar(p, JUEVES)
    assert "Antes: 1 × Barba a $155; 1 × Dormir a $115" in texto
    assert "• 1 × Dormir a $115 (ya hecha)\n• 2 × Barba a $155 = $310" in texto
    assert "Entrega: sin fecha → <b>" in texto
    assert "Total: $270 → $425" in texto


def test_modificar_pedido_pide_algun_cambio():
    import pytest
    from pydantic import ValidationError
    from amaris.modelos import ModificarPedidoEntrada
    with pytest.raises(ValidationError):
        ModificarPedidoEntrada(pedido="P001")
    assert ModificarPedidoEntrada(pedido="P001", entrega="lunes").mezclas is None
