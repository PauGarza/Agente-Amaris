import pytest

from amaris.calculos import (costo_llm, costo_por_gota, costo_receta, envase_bajo, gotas_desde_ml, ml_de_envase,
                             ml_desde_altura, ml_desde_gotas, nivel_aceite, porcentaje_dilucion, precio_sugerido,
                             repartir_ml)


def test_costo_por_gota():
    assert costo_por_gota(734, 15) == pytest.approx(734 / 240)
    assert costo_por_gota(None, 15) is None
    assert costo_por_gota(734, None) is None


def test_costo_receta_con_relleno_de_portador():
    # 20 gotas (1.25 ml) en roll-on de 10 ml: 8.75 ml de relleno a $2 el ml
    costo = costo_receta([30.0, 20.0], costo_envase=12.0, ml_envase=10, total_gotas=20, costo_ml_portador=2.0)
    assert costo == 50 + 12 + 5 + 17.5


def test_costo_receta_sin_diluir_no_lleva_relleno():
    assert costo_receta([40.0], costo_envase=2.35, ml_envase=2, total_gotas=32, costo_ml_portador=None) == 47.35


def test_precio_sugerido_redondea_hacia_arriba_a_multiplo_de_5():
    assert precio_sugerido(100) == 130
    assert precio_sugerido(100.01) == 135
    assert precio_sugerido(103.33) == 135


def test_costo_llm():
    assert costo_llm(1_000_000, 0, 0.05, 0.40) == 0.05
    assert costo_llm(2000, 500, 0.05, 0.40) == 0.0003


def test_ml_desde_gotas():
    assert ml_desde_gotas(16) == 1
    assert ml_desde_gotas(20) == 1.25


def test_repartir_usa_primero_el_abierto_con_menos():
    frascos = [("F1", "abierto", 4.0), ("F2", "abierto", 0.5), ("F3", "cerrado", 15.0)]
    assert repartir_ml(1.25, frascos) == ([("F2", 0.5), ("F1", 0.75)], 0.0)


def test_repartir_abre_un_cerrado_si_no_alcanza_lo_abierto():
    frascos = [("F9", "cerrado", 15.0), ("F1", "abierto", 0.3), ("F5", "cerrado", 15.0)]
    assert repartir_ml(1.0, frascos) == ([("F1", 0.3), ("F5", 0.7)], 0.0)


def test_repartir_dice_cuanto_falta():
    assert repartir_ml(2.0, [("F1", "abierto", 0.5), ("F2", "abierto", 0.0)]) == ([("F1", 0.5)], 1.5)


def test_gotas_desde_ml():
    assert gotas_desde_ml(15) == 240
    assert gotas_desde_ml(1.43) == 22
    assert gotas_desde_ml(0) == 0


def test_envase_bajo():
    assert envase_bajo(5, 5)
    assert envase_bajo(0, 5)
    assert not envase_bajo(6, 5)
    assert not envase_bajo(0, None)


def test_nivel_aceite():
    assert nivel_aceite(0.5) == "crítico"
    assert nivel_aceite(1) == "bajo"
    assert nivel_aceite(2.9) == "bajo"
    assert nivel_aceite(3) == "ok"
    assert nivel_aceite(None) is None


def test_frasco_lleno_da_su_capacidad():
    assert ml_desde_altura(15, 4) == 15
    assert ml_desde_altura(5, 3.5) == 5


def test_regla_de_tres():
    assert ml_desde_altura(15, 2) == 7.5
    assert ml_desde_altura(5, 1.75) == 2.5
    assert ml_desde_altura(15, 0) == 0


def test_medidas_invalidas():
    with pytest.raises(ValueError):
        ml_desde_altura(15, 4.5)
    with pytest.raises(ValueError):
        ml_desde_altura(15, -1)
    with pytest.raises(ValueError):
        ml_desde_altura(10, 2)


def test_ml_de_envase():
    assert ml_de_envase(10, "ml") == 10
    assert ml_de_envase(2, "oz") == 59.1
    assert ml_de_envase(1, "taza") is None
    assert ml_de_envase(None, "ml") is None


def test_porcentaje_dilucion():
    assert porcentaje_dilucion(16, 10) == 10.0
    assert porcentaje_dilucion(20, 10) == 12.5
    assert porcentaje_dilucion(33, 5) == 41.2
    assert porcentaje_dilucion(10, None) is None


def test_gotas_objetivo_roll_on():
    from amaris.calculos import gotas_objetivo_roll_on
    assert gotas_objetivo_roll_on(10) == 20
    assert gotas_objetivo_roll_on(5) == 10
    assert gotas_objetivo_roll_on(None) is None


def test_ajustar_gotas_duplica_y_reduce():
    from amaris.calculos import ajustar_gotas
    assert ajustar_gotas([4, 4, 2], 20) == [8, 8, 4]
    assert ajustar_gotas([10, 10, 10], 20) == [7, 7, 7]
    assert ajustar_gotas([5, 5, 5, 5, 5, 5], 20) == [4, 4, 4, 4, 4, 4]


def test_ajustar_gotas_sin_medias_gotas_y_poco_exceso():
    from amaris.calculos import ajustar_gotas, error_proporcion
    original = [40, 15, 15, 10, 8, 5]
    ajustada = ajustar_gotas(original, 20)
    assert all(isinstance(g, int) and g >= 1 for g in ajustada)
    assert 20 <= sum(ajustada) <= 24
    assert error_proporcion(original, ajustada) < 0.15


def test_ajustar_gotas_deja_minimo_una():
    from amaris.calculos import ajustar_gotas
    resultado = ajustar_gotas([30, 1, 1], 20)
    assert min(resultado) >= 1 and 20 <= sum(resultado) <= 24
    assert ajustar_gotas([1] * 25, 20) == [1] * 25


def test_relleno_del_envase():
    from amaris.calculos import ml_relleno
    assert ml_relleno(10, 20) == 8.75
    assert ml_relleno(1, 32) == 0
    assert ml_relleno(None, 20) == 0


def test_libres_y_faltan():
    from amaris.calculos import faltan, libres
    assert libres(40, 10) == 30
    assert libres(5, 12) == 0
    assert faltan(54, 30) == 24
    assert faltan(10, 30) == 0


def test_piezas_posibles_manda_el_que_menos_alcanza():
    from amaris.calculos import piezas_posibles
    assert piezas_posibles([(36, 6), (100, 18), (37, 1)]) == 5
    assert piezas_posibles([(36, 6), (5, 18)]) == 0
    assert piezas_posibles([]) == 0


def test_vial_lleno_y_touch_por_dilucion():
    from amaris.calculos import gotas_touch, gotas_vial
    assert gotas_vial(1) == 16 and gotas_vial(2) == 32 and gotas_vial(5) == 80
    assert gotas_touch(25) == 25 and gotas_touch(15) == 15
    assert gotas_touch(None) == 20
    assert gotas_touch(20, 5) == 10


def test_precio_muy_distinto():
    from amaris.calculos import precio_muy_distinto
    assert precio_muy_distinto(225, 150) and precio_muy_distinto(100, 150)
    assert not precio_muy_distinto(160, 150)
    assert not precio_muy_distinto(50, 0)


def test_total_reposicion_ignora_sin_precio():
    from amaris.calculos import total_reposicion
    assert total_reposicion([508, None, 120.5]) == 628.5
    assert total_reposicion([]) == 0


def test_ajuste_ml():
    from amaris.calculos import ajuste_ml
    assert ajuste_ml(4.88, 3) == -1.88
    assert ajuste_ml(0, 2.5) == 2.5


def test_relleno_total_y_portador_bajo():
    from amaris.calculos import ml_de_piezas, portador_bajo, relleno_total
    assert relleno_total(10, 24, 3) == 25.5
    assert relleno_total(1, 16, 2) == 0
    assert portador_bajo(30, 30) and not portador_bajo(31, 30) and not portador_bajo(5, None)
    assert ml_de_piezas(115, 2) == 230


def test_valor_proporcional():
    from amaris.calculos import valor_proporcional
    assert valor_proporcional(15, 734, 15) == 734
    assert valor_proporcional(-1.25, 240, 15) == -20
    assert valor_proporcional(12, 120, 24) == 60
    assert valor_proporcional(3, None, 15) is None
    assert valor_proporcional(3, 100, 0) is None


def test_alerta_de_entrega():
    from datetime import date
    from amaris.panel import alerta_de_entrega
    dia = date(2026, 12, 1)
    assert alerta_de_entrega(date(2026, 11, 30), False, dia) == "atrasado"
    assert alerta_de_entrega(date(2026, 12, 1), False, dia) == "entrega hoy"
    assert alerta_de_entrega(date(2026, 12, 2), False, dia) is None
    assert alerta_de_entrega(date(2026, 11, 30), True, dia) is None
    assert alerta_de_entrega(None, False, dia) is None


def test_cotizacion_piezas():
    from amaris.calculos import cotizacion_piezas
    assert cotizacion_piezas(3, 185, 103.33) == (555, 309.99, 245.01)
    assert cotizacion_piezas(2, 150, None) == (300, None, None)


def test_escalar_gotas_redondea_y_deja_al_menos_una():
    from amaris.calculos import escalar_gotas
    assert escalar_gotas([5, 4, 4, 2, 1], 5) == [25, 20, 20, 10, 5]
    assert escalar_gotas([10, 3, 1], 0.5) == [5, 2, 1]
    with pytest.raises(ValueError):
        escalar_gotas([1], 0)


def test_factor_de_tamano():
    from amaris.calculos import factor_de_tamano
    assert factor_de_tamano(1, 5) == 5
    assert factor_de_tamano(10, 5) == 0.5
    with pytest.raises(ValueError):
        factor_de_tamano(0, 5)
