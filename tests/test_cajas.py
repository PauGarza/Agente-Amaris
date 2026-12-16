from amaris.cajas import CAPACIDAD, Lugar, acomodar


def cajas_con(*cantidades):
    """Llena las cajas con etiquetas en orden alfabético: a000, a001, …"""
    lugares, n = [], 0
    for caja, cantidad in enumerate(cantidades, start=1):
        for posicion in range(1, cantidad + 1):
            lugares.append(Lugar(id=f"F{n:03d}", etiqueta=f"a{n:03d}", ubicacion=f"caja{caja}", posicion=posicion))
            n += 1
    return lugares


def test_entra_en_su_lugar_y_solo_se_recorren_los_de_esa_caja():
    lugares = cajas_con(25, 25, 25, 19)
    acomodo = acomodar(lugares, "a080b")  # entre a080 y a081, en la caja4
    assert (acomodo.ubicacion, acomodo.posicion) == ("caja4", 7)
    assert (acomodo.anterior, acomodo.siguiente) == ("a080", "a081")
    assert acomodo.cambian_de_caja == []
    assert len(acomodo.cambios) == 13
    assert all(c.a_posicion == c.de_posicion + 1 for c in acomodo.cambios)


def test_caja_llena_empuja_su_ultimo_a_la_siguiente_en_cascada():
    lugares = cajas_con(25, 25, 25, 19)
    acomodo = acomodar(lugares, "a000b")  # segundo lugar de la caja1
    assert (acomodo.ubicacion, acomodo.posicion) == ("caja1", 2)
    movidos = {(c.etiqueta, c.de_ubicacion, c.a_ubicacion, c.a_posicion) for c in acomodo.cambian_de_caja}
    assert movidos == {("a024", "caja1", "caja2", 1), ("a049", "caja2", "caja3", 1), ("a074", "caja3", "caja4", 1)}


def test_al_final_del_abecedario_va_a_la_ultima_caja():
    acomodo = acomodar(cajas_con(25, 25, 25, 19), "zz")
    assert (acomodo.ubicacion, acomodo.posicion, acomodo.siguiente) == ("caja4", 20, None)
    assert acomodo.cambios == []


def test_entre_dos_cajas_se_pone_al_inicio_de_la_siguiente():
    acomodo = acomodar(cajas_con(25, 25, 25, 19), "a024b")  # entre a024 (último de caja1) y a025
    assert (acomodo.ubicacion, acomodo.posicion) == ("caja2", 1)


def test_sin_espacio_regresa_none():
    assert acomodar(cajas_con(CAPACIDAD, CAPACIDAD, CAPACIDAD, CAPACIDAD), "m") is None


def test_un_frasco_fuera_de_orden_no_jala_al_nuevo():
    lugares = [Lugar("F1", "Hinojo", "caja2", 1), Lugar("F2", "Island Mint", "caja2", 2),
               Lugar("F3", "Tumeric", "caja2", 3), Lugar("F4", "Jengibre", "caja3", 1), Lugar("F5", "Lavanda", "caja3", 2)]
    acomodo = acomodar(lugares, "Jazmín")
    assert (acomodo.ubicacion, acomodo.posicion, acomodo.siguiente) == ("caja3", 1, "Jengibre")


def test_ignora_acentos_y_mayusculas_al_ordenar():
    lugares = [Lugar("F1", "Abeto", "caja1", 1), Lugar("F2", "Cedro", "caja1", 2)]
    acomodo = acomodar(lugares, "Árbol de Té")
    assert (acomodo.ubicacion, acomodo.posicion, acomodo.anterior, acomodo.siguiente) == ("caja1", 2, "Abeto", "Cedro")
