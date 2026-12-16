"""Cuentas del negocio. Funciones puras: sin base de datos ni LLM."""
import math

GOTAS_POR_ML = 16
ML_POR_ONZA = 29.5735

ALTURA_LLENO_CM = {
    15.0: 4.0,
    5.0: 3.5,
}


def ml_desde_altura(ml_frasco: float, cm_aceite: float) -> float:
    """Convierte los cm de aceite medidos con regla a ml, con regla de tres sobre el frasco lleno.

    Supone que el frasco es recto. Lanza ValueError si no hay altura de referencia para ese tamaño
    o si la medida es negativa o mayor que la del frasco lleno.
    """
    altura_lleno = ALTURA_LLENO_CM.get(float(ml_frasco))
    if altura_lleno is None:
        raise ValueError(f"No hay altura de referencia para frascos de {ml_frasco:g} ml")
    if cm_aceite < 0 or cm_aceite > altura_lleno:
        raise ValueError(f"{cm_aceite:g} cm está fuera de rango para un frasco de {ml_frasco:g} ml (lleno = {altura_lleno:g} cm)")
    return round(ml_frasco * cm_aceite / altura_lleno, 2)


COSTO_ETIQUETA = 5.0
MARGEN = 0.30
REDONDEO_PRECIO = 5


def costo_por_gota(precio: float | None, contenido_ml: float | None) -> float | None:
    """Precio del frasco entre sus gotas. None si falta el precio o el contenido."""
    if not precio or not contenido_ml:
        return None
    return precio / (contenido_ml * GOTAS_POR_ML)


def costo_receta(costos_ingredientes: list[float], costo_envase: float, ml_envase: float | None,
                 total_gotas: float, costo_ml_portador: float | None) -> float:
    """Aceites + envase + relleno de portador (si hay) + etiqueta y empaque.

    costos_ingredientes: costo de cada aceite ya multiplicado por sus gotas.
    costo_ml_portador: None cuando la receta no se diluye.
    """
    costo = sum(costos_ingredientes) + costo_envase + COSTO_ETIQUETA
    if costo_ml_portador is not None:
        costo += ml_relleno(ml_envase, total_gotas) * costo_ml_portador
    return round(costo, 2)


def ml_relleno(ml_envase: float | None, total_gotas: float) -> float:
    """ml de portador que llenan el envase después de los aceites. 0 si no se conoce el envase o ya no cabe más."""
    if not ml_envase:
        return 0.0
    return max(ml_envase - total_gotas / GOTAS_POR_ML, 0)


GOTAS_TOUCH_SIN_DATO = 20
ML_TOUCH = 10


def gotas_vial(ml_vial: float) -> int:
    """Un vial de un aceite va lleno y puro: ml × 16 gotas."""
    return round(ml_vial * GOTAS_POR_ML)


def gotas_touch(gotas_catalogo: int | None, ml_roll_on: float = ML_TOUCH) -> int:
    """Gotas de un Touch según la dilución del aceite (verde 25, morado 20, rosa 15, sin dato 20) para 10 ml;
    en otro tamaño de roll on se escala."""
    return round((gotas_catalogo or GOTAS_TOUCH_SIN_DATO) * ml_roll_on / ML_TOUCH)


def ajuste_ml(ml_actual: float, ml_medidos: float) -> float:
    """Movimiento que deja el frasco con lo que Pau midió (positivo si había más, negativo si había menos)."""
    return round(ml_medidos - ml_actual, 2)


def total_reposicion(costos: list[float | None]) -> float:
    """Lo que costaría reponer lo que falta (los que no tienen precio no suman)."""
    return round(sum(c for c in costos if c is not None), 2)


TOLERANCIA_PRECIO = 0.25


def precio_muy_distinto(precio: float, referencia: float) -> bool:
    """True si un precio se aleja más de 25 % del de referencia (ej. Pau dio el total y no el precio por pieza)."""
    return referencia > 0 and abs(precio - referencia) / referencia > TOLERANCIA_PRECIO


def relleno_total(ml_envase: float | None, gotas_por_pieza: float, piezas: int) -> float:
    """ml de portador para `piezas` envases de una receta."""
    return round(ml_relleno(ml_envase, gotas_por_pieza) * piezas, 2)


def portador_bajo(ml: float, umbral: float | None) -> bool:
    """True si quedan tantos ml como el umbral o menos. Sin umbral nunca avisa."""
    return umbral is not None and ml <= umbral


def ml_de_piezas(ml_pieza: float, piezas: int) -> float:
    return round(ml_pieza * piezas, 2)


def libres(disponibles: float, apartadas: float) -> float:
    """Lo que queda para usar después de apartar lo de los pedidos pendientes (nunca negativo)."""
    return max(disponibles - apartadas, 0)


def faltan(necesarias: float, libres_: float) -> float:
    return max(necesarias - libres_, 0)


def piezas_posibles(limites: list[tuple[float, float]]) -> int:
    """Cuántas piezas salen con lo libre de cada insumo: (libres, por_pieza). El que menos alcanza manda."""
    cuentas = [int(libre // por_pieza) for libre, por_pieza in limites if por_pieza > 0]
    return min(cuentas) if cuentas else 0


def precio_sugerido(costo: float) -> int:
    """Costo más el margen, redondeado hacia arriba al múltiplo de 5."""
    return math.ceil(round(costo * (1 + MARGEN), 6) / REDONDEO_PRECIO) * REDONDEO_PRECIO


def gotas_desde_ml(ml: float) -> int:
    """Gotas aproximadas en esa cantidad de aceite (16 gotas = 1 ml, redondeado hacia abajo)."""
    return int(ml * GOTAS_POR_ML)


def costo_llm(tokens_entrada: int, tokens_salida: int, usd_millon_entrada: float, usd_millon_salida: float) -> float:
    """Costo en dólares de una llamada al modelo (los tokens de razonamiento cuentan como salida)."""
    return round(tokens_entrada * usd_millon_entrada / 1_000_000 + tokens_salida * usd_millon_salida / 1_000_000, 6)


def total_pedido(lineas: list[tuple[int, float]]) -> float:
    """Suma de cantidad × precio unitario de cada mezcla del pedido."""
    return round(sum(cantidad * precio for cantidad, precio in lineas), 2)


def ml_desde_gotas(gotas: float) -> float:
    return round(gotas / GOTAS_POR_ML, 2)


def repartir_ml(ml_necesarios: float, frascos: list[tuple[str, str, float]]) -> tuple[list[tuple[str, float]], float]:
    """De qué frascos se toma el aceite de una mezcla.

    frascos: (id, estado, ml_restantes). Primero los abiertos, empezando por el que tiene menos (para terminarlo);
    luego los cerrados en orden de id (se abren). Devuelve ([(id, ml_tomados)], ml_que_faltaron).
    """
    orden = sorted((f for f in frascos if f[2] > 0), key=lambda f: (f[1] != "abierto", f[2] if f[1] == "abierto" else 0,
                                                                      f[0]))
    pendiente = round(ml_necesarios, 2)
    tomas = []
    for frasco_id, _, disponible in orden:
        if pendiente <= 0:
            break
        tomado = round(min(pendiente, disponible), 2)
        tomas.append((frasco_id, tomado))
        pendiente = round(pendiente - tomado, 2)
    return tomas, max(pendiente, 0.0)


def envase_bajo(cantidad: int, umbral: int | None) -> bool:
    """True si quedan tantas piezas como el umbral o menos. Sin umbral nunca avisa."""
    return umbral is not None and cantidad <= umbral


ML_AVISO_ACEITE = 3.0
ML_CRITICO_ACEITE = 1.0


def nivel_aceite(ml_total: float | None) -> str | None:
    """Nivel de alerta de un aceite según los ml que quedan sumando todos sus frascos.

    'crítico' por debajo de 1 ml, 'bajo' por debajo de 3 ml, 'ok' en otro caso; None si no hay medida.
    """
    if ml_total is None:
        return None
    if ml_total < ML_CRITICO_ACEITE:
        return "crítico"
    if ml_total < ML_AVISO_ACEITE:
        return "bajo"
    return "ok"


def ml_de_envase(cantidad: float | None, unidad: str | None) -> float | None:
    """Capacidad del envase en ml. Acepta 'ml' y 'oz'; cualquier otra unidad (taza, cápsula) da None."""
    if cantidad is None or unidad is None:
        return None
    if unidad == "ml":
        return float(cantidad)
    if unidad == "oz":
        return round(cantidad * ML_POR_ONZA, 1)
    return None


def porcentaje_dilucion(total_gotas: float, ml_envase: float | None) -> float | None:
    """Porcentaje de aceite esencial en el envase: gotas / (ml × 16) × 100.

    Da None si no se conoce el envase. Puede pasar de 100 si la receta pide más gotas de las que caben.
    """
    if not ml_envase:
        return None
    return round(total_gotas / (ml_envase * GOTAS_POR_ML) * 100, 1)


GOTAS_ROLL_ON_POR_ML = 2
POBLACIONES_SIN_AJUSTE = {"niños", "bebés", "embarazo", "lactancia", "mascotas", "todos"}


def gotas_objetivo_roll_on(ml_envase: float | None) -> int | None:
    """Gotas totales que buscamos en un roll-on: 2 por ml (20 en uno de 10 ml)."""
    if not ml_envase:
        return None
    return round(ml_envase * GOTAS_ROLL_ON_POR_ML)


MARGEN_EXCESO_GOTAS = 0.2


def error_proporcion(originales: list[float], ajustadas: list[int]) -> float:
    """Cuánto se aleja la mezcla ajustada de la original: suma de diferencias de participación de cada aceite."""
    t_o, t_a = sum(originales), sum(ajustadas)
    return sum(abs(o / t_o - a / t_a) for o, a in zip(originales, ajustadas))


def ajustar_gotas(gotas: list[float], objetivo: int) -> list[int]:
    """Escala las gotas a gotas enteras manteniendo la proporción lo más fiel posible.

    Prueba totales desde `objetivo` hasta un 20 % más (20 a 24 en un roll-on de 10 ml) y se queda con
    el que menos deforma la proporción; en empate, el de menos gotas. Nunca deja medias gotas y cada
    aceite conserva al menos 1 gota. Si ningún total en ese rango funciona (más aceites que gotas),
    deja 1 gota por aceite y escala el resto.
    """
    total = sum(gotas)
    if total <= 0 or objetivo <= 0:
        raise ValueError("Las gotas y el objetivo deben ser positivos")
    tope = int(objetivo * (1 + MARGEN_EXCESO_GOTAS))
    mejor = None
    for meta in range(objetivo, tope + 1):
        factor = meta / total
        candidata = [max(1, round(g * factor)) for g in gotas]
        if not objetivo <= sum(candidata) <= tope:
            continue
        clave = (round(error_proporcion(gotas, candidata), 6), sum(candidata))
        if mejor is None or clave < mejor[0]:
            mejor = (clave, candidata)
    if mejor:
        return mejor[1]
    return [max(1, round(g * objetivo / total)) for g in gotas]


def valor_proporcional(cantidad: float, costo_paquete: float | None, tamano_paquete: float | None) -> float | None:
    """Lo que vale una parte de un paquete a su costo: ml de un frasco o de un relleno, piezas de un envase.

    Da None si falta el costo o el tamaño del paquete. Una cantidad negativa (salida) da un valor negativo.
    """
    if costo_paquete is None or not tamano_paquete:
        return None
    return round(cantidad * float(costo_paquete) / float(tamano_paquete), 2)


def cotizacion_piezas(cantidad: int, precio_unitario: float, costo_unitario: float | None) -> tuple[float, float | None, float | None]:
    """Total a cobrar, costo total y ganancia de `cantidad` piezas. Sin costo, el costo y la ganancia son None."""
    total = total_pedido([(cantidad, precio_unitario)])
    if costo_unitario is None:
        return total, None, None
    costo = total_pedido([(cantidad, costo_unitario)])
    return total, costo, round(total - costo, 2)


def escalar_gotas(gotas: list[float], factor: float) -> list[int]:
    """Las gotas de una receta multiplicadas por un factor, en gotas enteras (mínimo 1 por aceite)."""
    if factor <= 0:
        raise ValueError("El factor debe ser positivo")
    return [max(1, round(g * factor)) for g in gotas]


def factor_de_tamano(ml_origen: float, ml_destino: float) -> float:
    """Cuántas veces cabe la receta original en el envase nuevo (1 ml → 5 ml = 5)."""
    if ml_origen <= 0 or ml_destino <= 0:
        raise ValueError("Los ml deben ser positivos")
    return ml_destino / ml_origen
