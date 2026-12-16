"""Herramientas de pedidos (solo lectura: arman propuestas y agendas; escribir lo hace amaris/escritura.py)."""
import re
from collections import defaultdict
from datetime import date
from difflib import get_close_matches

import psycopg

from amaris.calculos import (gotas_desde_ml, ml_desde_gotas, precio_muy_distinto, precio_sugerido, relleno_total,
                             repartir_ml, total_pedido)
from amaris.fechas import leer_fecha
from amaris.herramientas import (TIPOS_PRESENTACION, claves_de_recetas, costo_de_receta, cotizar_mezcla,
                                 existencias_portadores, gotas_comprometidas, leer_presentacion, ml_en_inventario,
                                 resolver_nombre)
from amaris.modelos import (Agenda, Consumo, CotizarEntrada, EstadoPedidoEntrada, MezclaAccionEntrada, MezclaDetalle,
                            MezclaPendiente, MezclaPropuesta, ModificarPedidoEntrada, PedidoDetalle, PedidoEntrada,
                            PedidoResumen, PropuestaModificarPedido,
                            PedidoTextoEntrada, PresentacionNueva, PropuestaEstadoPedido, PropuestaMezclaAccion,
                            PropuestaMezclaHecha, PropuestaPedido, TomaFrasco)
from amaris.normalizar import clave


PARECIDO_CLIENTA = 0.8


def resolver_cliente(conexion: psycopg.Connection, texto: str) -> tuple[dict | None, list[str]]:
    clientes = conexion.execute("select id, nombre from clientes where activo").fetchall()
    buscado = clave(texto)
    exactos = [c for c in clientes if clave(c["nombre"]) == buscado or c["id"].lower() == texto.strip().lower()]
    if len(exactos) == 1:
        return exactos[0], []
    contienen = [c for c in clientes if buscado and buscado in clave(c["nombre"]).split()]
    if len(contienen) == 1:
        return contienen[0], []
    por_clave = {clave(c["nombre"]): c["nombre"] for c in clientes}
    muy_parecidos = get_close_matches(buscado, list(por_clave), n=2, cutoff=PARECIDO_CLIENTA)
    if not contienen and len(muy_parecidos) == 1:
        return next(c for c in clientes if clave(c["nombre"]) == muy_parecidos[0]), []
    parecidos = [c["nombre"] for c in contienen] or [por_clave[k] for k in get_close_matches(buscado, list(por_clave),
                                                                                            n=3, cutoff=0.6)]
    return None, parecidos


def precio_de_receta(conexion: psycopg.Connection, receta_id: str) -> tuple[float | None, str, float | None]:
    """(precio, origen, costo): el precio fijo de la receta o el sugerido con los precios de hoy, y su costo."""
    costo = costo_de_receta(conexion, receta_id)
    fijo = conexion.execute("select precio_fijo from recetas where id = %s", (receta_id,)).fetchone()["precio_fijo"]
    if fijo is not None:
        return float(fijo), "fijo", costo
    return (float(precio_sugerido(costo)) if costo is not None else None), "sugerido", costo


def proponer_pedido_con_texto(conexion: psycopg.Connection, entrada: PedidoTextoEntrada,
                              referencia: date) -> PropuestaPedido:
    """El pedido que arma el LLM: la fecha llega como texto («viernes») y la interpreta el código.
    Una venta ya entregada (vendido) es de hoy."""
    fecha = None
    if entrada.vendido:
        fecha = referencia
    elif entrada.entrega:
        fecha = leer_fecha(entrada.entrega, referencia)
        if fecha is None:
            return PropuestaPedido(valida=False, cliente=entrada.cliente,
                                   errores=[f"No entendí la fecha «{entrada.entrega}». Usa por ejemplo 25/11, "
                                            "25 nov, viernes o mañana."])
    return proponer_pedido(conexion, PedidoEntrada(
        cliente=entrada.cliente, mezclas=entrada.mezclas, fecha_entrega=fecha,
        por_confirmar=entrada.por_confirmar and not entrada.vendido, nota=entrada.nota, vendido=entrada.vendido,
        metodo_pago=entrada.metodo_pago))


def revisar_precio(nombre: str, precio: float, origen: str, referencia: float | None, costo: float | None) -> list[str]:
    """Avisos de precio: debajo del costo, o un precio dado por Pau muy lejos del de referencia (¿por pieza o total?)."""
    avisos = []
    if precio == 0:
        if costo is not None:
            avisos.append(f"{nombre} de regalo: a ti te cuesta ${costo:,.2f} cada una")
    elif costo is not None and precio < costo:
        avisos.append(f"{nombre} a ${precio:,.0f} queda debajo del costo (${costo:,.2f})")
    elif origen == "pedido" and referencia and precio_muy_distinto(precio, referencia):
        avisos.append(f"{nombre}: el precio de referencia es ${referencia:,.0f} por pieza; revisa si ${precio:,.0f} "
                      "es por pieza o el total")
    return avisos


def proponer_pedido(conexion: psycopg.Connection, entrada: PedidoEntrada,
                    sin_pedido: str | None = None) -> PropuestaPedido:
    """Arma el pedido con precios y revisa si alcanza el inventario (contando otros pedidos pendientes).

    Si es una venta ya entregada (vendido), lo que no alcanza es error: al confirmar se descuenta en ese momento.
    """
    errores, advertencias = [], []
    cliente, parecidos = resolver_cliente(conexion, entrada.cliente)
    nombre_nuevo = " ".join(entrada.cliente.split())
    if cliente is None:
        if len(nombre_nuevo) < 2:
            errores.append("Falta el nombre de la clienta.")
    elif clave(entrada.cliente) != clave(cliente["nombre"]) and clave(entrada.cliente) not in clave(cliente["nombre"]).split():
        advertencias.append(f"Tomé «{entrada.cliente}» como {cliente['nombre']}: revisa que sea ella.")
    if cliente is not None and not entrada.vendido:
        abiertos = [f["id"] for f in conexion.execute(
            "select id from pedidos where cliente_id = %s and estado <> 'cancelado' and not entregado order by id",
            (cliente["id"],))]
        if len(abiertos) == 1:
            advertencias.append(f"{cliente['nombre']} ya tiene el pedido {abiertos[0]} sin entregar. Si querías "
                                f"cambiarlo, toca ❌ y dime «cambia el pedido {abiertos[0]}».")
        elif abiertos:
            advertencias.append(f"{cliente['nombre']} ya tiene los pedidos {', '.join(abiertos)} sin entregar. Si "
                                f"querías cambiar uno, toca ❌ y dime cuál («cambia el pedido {abiertos[0]}»).")

    claves = claves_de_recetas(conexion)
    mezclas = []
    necesarias: dict[str, float] = defaultdict(float)
    nombres = {}
    envases: dict[str, int] = defaultdict(int)
    rellenos: dict[str, float] = {}
    tienes_relleno: dict[str, float | None] = {}
    for m in entrada.mezclas:
        receta_id, _ = resolver_nombre(m.receta, claves)
        if receta_id is None:
            receta_id, otro_tamano = receta_con_tamano(conexion, m.receta, claves)
            if otro_tamano:
                errores.append(otro_tamano)
                continue
        presentacion = leer_presentacion(m.receta) if receta_id is None else None
        if receta_id is None and presentacion is None:
            errores.append(f"No encontré la receta «{m.receta}» (mira /receta). Si es un aceite solo, "
                           "escríbelo como «lavanda vial 2 ml» o «lavanda touch».")
            continue
        nueva = None
        if receta_id:
            fila = conexion.execute("select nombre, envase_id from recetas where id = %s", (receta_id,)).fetchone()
            nombre, envase_id = fila["nombre"], fila["envase_id"]
            ingredientes = [(f["aceite_id"], float(f["gotas"]), f["nombre"]) for f in conexion.execute(
                "select ri.aceite_id, ri.gotas, c.nombre from receta_ingredientes ri join catalogo c "
                "on c.id = ri.aceite_id where ri.receta_id = %s", (receta_id,))]
            referencia, origen_referencia, costo = precio_de_receta(conexion, receta_id)
        else:
            c = cotizar_mezcla(conexion, CotizarEntrada(aceite_solo=presentacion["aceite"],
                                                        envase=presentacion["envase"]))
            if not c.valida or not c.presentacion:
                if c.envase_opciones:
                    motivo = "¿de qué tamaño? " + ", ".join(c.envase_opciones)
                else:
                    motivo = "; ".join(c.advertencias) or f"no encontré {', '.join(c.no_encontrados)} en el catálogo"
                errores.append(f"No pude armar «{m.receta}»: {motivo}")
                continue
            aceite = c.ingredientes[0]
            receta_id, envase_id = c.receta_id, c.envase_id
            if receta_id:
                nombre = conexion.execute("select nombre from recetas where id = %s", (receta_id,)).fetchone()["nombre"]
            else:
                nombre = (f"{aceite.aceite} vial {ml_desde_gotas(aceite.gotas):g} ml" if c.presentacion == "vial"
                          else f"{aceite.aceite} Touch")
                nueva = PresentacionNueva(tipo=TIPOS_PRESENTACION[c.presentacion], aceite_id=c.aceite_ids[0],
                                          aceite=aceite.aceite, gotas=aceite.gotas, envase_id=c.envase_id,
                                          portador_id=c.portador_id)
            ingredientes = [(c.aceite_ids[0], aceite.gotas, aceite.aceite)]
            costo = c.costo
            if c.precio_fijo is not None:
                referencia, origen_referencia = c.precio_fijo, "fijo"
            else:
                referencia, origen_referencia = c.precio_sugerido, "sugerido"
        if m.precio_unitario is not None:
            precio, origen = m.precio_unitario, "pedido"
        else:
            precio, origen = referencia, origen_referencia
        if precio is None:
            errores.append(f"{nombre} no tiene precio: escríbelo, ej. «{nombre} a 150».")
            continue
        advertencias += revisar_precio(nombre, precio, origen, referencia, costo)
        mezclas.append(MezclaPropuesta(receta_id=receta_id, nueva=nueva, receta=nombre, cantidad=m.cantidad,
                                       precio_unitario=precio, precio_origen=origen,
                                       subtotal=total_pedido([(m.cantidad, precio)])))
        envases[envase_id] += m.cantidad
        if receta_id:
            relleno = calcular_relleno(conexion, receta_id, m.cantidad)
            if relleno["ml"]:
                rellenos[relleno["portador"]] = rellenos.get(relleno["portador"], 0) + relleno["ml"]
                tienes_relleno[relleno["portador"]] = relleno["tienes"]
        for aceite_id, gotas, nombre_aceite in ingredientes:
            necesarias[aceite_id] += gotas * m.cantidad
            nombres[aceite_id] = nombre_aceite

    faltas = errores if entrada.vendido else advertencias
    if mezclas:
        inventario = ml_en_inventario(conexion, list(necesarias))
        comprometidas = gotas_comprometidas(conexion, sin_pedido)
        for aceite_id, gotas in necesarias.items():
            disponibles = gotas_desde_ml(inventario.get(aceite_id, 0.0))
            otras = comprometidas.get(aceite_id, 0.0)
            if gotas > disponibles:
                faltas.append(f"No alcanza {nombres[aceite_id]}: necesitas {gotas:g} gotas y tienes {disponibles}")
            elif gotas + otras > disponibles:
                advertencias.append(f"{nombres[aceite_id]} alcanza para este pedido, pero no junto con los otros "
                                    f"pendientes ({gotas + otras:g} gotas de {disponibles})")
        existencias = {f["id"]: int(f["cantidad"]) for f in conexion.execute(
            "select id, cantidad from existencias_envases where id = any(%s)", (list(envases),))}
        for envase_id, piezas in envases.items():
            if piezas > existencias.get(envase_id, 0):
                faltas.append(f"No alcanzan los envases {envase_id}: necesitas {piezas} y tienes "
                              f"{existencias.get(envase_id, 0)}")
        for portador, ml in rellenos.items():
            if tienes_relleno[portador] is not None and ml > tienes_relleno[portador]:
                faltas.append(falta_de_relleno(portador, ml, tienes_relleno[portador]))

    consumo = ([Consumo(nombre=nombres[a], cantidad=ml_desde_gotas(g), unidad="ml") for a, g in necesarias.items()]
               + [Consumo(nombre=p, cantidad=round(ml, 2), unidad="ml") for p, ml in rellenos.items()]
               + [Consumo(nombre=e, cantidad=n, unidad="piezas") for e, n in envases.items()])
    return PropuestaPedido(
        valida=not errores and bool(mezclas), vendido=entrada.vendido,
        metodo_pago=entrada.metodo_pago if entrada.vendido else None, consumo=consumo,
        cliente_id=cliente["id"] if cliente else None, cliente=cliente["nombre"] if cliente else nombre_nuevo,
        cliente_nuevo=cliente is None, clientes_parecidos=parecidos if cliente is None else [],
        mezclas=mezclas, total=total_pedido([(m.cantidad, m.precio_unitario) for m in mezclas]),
        fecha_entrega=entrada.fecha_entrega, por_confirmar=entrada.por_confirmar and not entrada.vendido,
        nota=entrada.nota, errores=errores, advertencias=advertencias,
    )


def agenda(conexion: psycopg.Connection) -> Agenda:
    """Mezclas por hacer (de la entrega más próxima a la más lejana) y pedidos por confirmar, entregar y cobrar."""
    por_hacer = [MezclaPendiente(mezcla_id=f["id"], pedido_id=f["pedido_id"], cliente=f["cliente"], receta=f["receta"],
                                 cantidad=f["cantidad"], fecha_entrega=f["fecha_entrega"])
                 for f in conexion.execute(
        "select pm.id, pm.pedido_id, c.nombre as cliente, r.nombre as receta, pm.cantidad, p.fecha_entrega "
        "from pedido_mezclas pm join pedidos p on p.id = pm.pedido_id join clientes c on c.id = p.cliente_id "
        "join recetas r on r.id = pm.receta_id where not pm.hecha and not pm.cancelada and p.estado = 'confirmado' "
        "order by p.fecha_entrega nulls last, p.creado_en, pm.id")]
    resumenes = [PedidoResumen(
        id=f["id"], cliente=f["cliente"], fecha_entrega=f["fecha_entrega"], estado=f["estado"], pagado=f["pagado"],
        metodo_pago=f["metodo_pago"], entregado=f["entregadas"] == f["mezclas"], total=float(f["total"]),
        mezclas=f["mezclas"], mezclas_hechas=f["hechas"], mezclas_entregadas=f["entregadas"]) for f in conexion.execute(
        "select p.id, c.nombre as cliente, p.fecha_entrega, p.estado, p.pagado, p.metodo_pago, "
        "coalesce(sum(pm.cantidad * pm.precio_unitario) filter (where not pm.cancelada), 0) as total, "
        "count(pm.id) filter (where not pm.cancelada) as mezclas, "
        "count(pm.id) filter (where pm.hecha and not pm.cancelada) as hechas, "
        "count(pm.id) filter (where pm.entregada) as entregadas "
        "from pedidos p join clientes c on c.id = p.cliente_id "
        "left join pedido_mezclas pm on pm.pedido_id = p.id where p.estado <> 'cancelado' "
        "group by p.id, c.nombre order by p.fecha_entrega nulls last, p.creado_en")]
    resumenes = [r for r in resumenes if r.mezclas > 0 and (r.estado == "por_confirmar" or not r.pagado
                                                             or not r.entregado)]
    return Agenda(
        por_hacer=por_hacer,
        por_confirmar=[p for p in resumenes if p.estado == "por_confirmar"],
        por_entregar=[p for p in resumenes if p.estado == "confirmado" and not p.entregado],
        por_cobrar=[p for p in resumenes if p.estado == "confirmado" and not p.pagado],
    )


def proponer_mezcla_hecha(conexion: psycopg.Connection, mezcla_id: int) -> PropuestaMezclaHecha:
    """De qué frascos salen las gotas y qué envase se usa al hacer una mezcla. No escribe nada."""
    m = conexion.execute(
        "select pm.id, pm.pedido_id, pm.cantidad, pm.hecha, pm.cancelada, pm.receta_id, r.nombre as receta, r.envase_id, "
        "c.nombre as cliente, p.estado from pedido_mezclas pm join pedidos p on p.id = pm.pedido_id "
        "join recetas r on r.id = pm.receta_id join clientes c on c.id = p.cliente_id where pm.id = %s",
        (mezcla_id,)).fetchone()
    if m is None:
        return PropuestaMezclaHecha(valida=False, mezcla_id=mezcla_id, errores=["No existe esa mezcla."])
    base = dict(mezcla_id=mezcla_id, pedido_id=m["pedido_id"], cliente=m["cliente"], receta=m["receta"],
                cantidad=m["cantidad"], envase_id=m["envase_id"], envase_piezas=m["cantidad"])
    if m["hecha"]:
        return PropuestaMezclaHecha(valida=False, errores=["Esta mezcla ya estaba marcada como hecha."], **base)
    if m["cancelada"]:
        return PropuestaMezclaHecha(valida=False, errores=["Esta mezcla está cancelada."], **base)
    if m["estado"] != "confirmado":
        return PropuestaMezclaHecha(valida=False, errores=["El pedido no está confirmado."], **base)

    tomas, errores = [], []
    for ing in conexion.execute("select ri.aceite_id, ri.gotas, c.nombre from receta_ingredientes ri "
                                "join catalogo c on c.id = ri.aceite_id where ri.receta_id = %s order by c.nombre",
                                (m["receta_id"],)):
        ml = ml_desde_gotas(float(ing["gotas"]) * m["cantidad"])
        frascos = conexion.execute("select id, estado, ml_restantes, ubicacion from existencias_frascos "
                                   "where aceite_id = %s and estado <> 'vacío'", (ing["aceite_id"],)).fetchall()
        datos = {f["id"]: f for f in frascos}
        reparto, faltante = repartir_ml(ml, [(f["id"], f["estado"], float(f["ml_restantes"])) for f in frascos])
        if faltante > 0:
            errores.append(f"No alcanza {ing['nombre']}: faltan {faltante:g} ml")
        tomas += [TomaFrasco(frasco_id=i, aceite=ing["nombre"], ml=tomado, abrir=datos[i]["estado"] == "cerrado",
                             ubicacion=datos[i]["ubicacion"]) for i, tomado in reparto]
    envase = conexion.execute("select cantidad from existencias_envases where id = %s", (m["envase_id"],)).fetchone()
    if envase is None or int(envase["cantidad"]) < m["cantidad"]:
        errores.append(f"No alcanzan los envases {m['envase_id']}: tienes {int(envase['cantidad']) if envase else 0}")
    relleno = calcular_relleno(conexion, m["receta_id"], m["cantidad"])
    if relleno["tienes"] is not None and relleno["ml"] > relleno["tienes"]:
        errores.append(falta_de_relleno(relleno["portador"], relleno["ml"], relleno["tienes"]))
    return PropuestaMezclaHecha(valida=not errores, tomas=tomas, errores=errores,
                                portador_id=relleno["portador_id"], portador=relleno["portador"],
                                relleno_ml=relleno["ml"], portador_contado=relleno["contado"], **base)


def calcular_relleno(conexion: psycopg.Connection, receta_id: str, cantidad: int) -> dict:
    """ml de portador que lleva hacer `cantidad` piezas de una receta y cuántos ml hay (None si nunca se ha contado:
    entonces no se revisa ni se descuenta)."""
    r = conexion.execute(
        "select r.diluir, r.portador_id, e.ml, (select sum(gotas) from receta_ingredientes where receta_id = r.id) "
        "as gotas from recetas r join envases e on e.id = r.envase_id where r.id = %s", (receta_id,)).fetchone()
    vacio = {"portador_id": None, "portador": None, "ml": 0.0, "contado": False, "tienes": None}
    if not (r and r["diluir"] and r["portador_id"]):
        return vacio
    ml = relleno_total(float(r["ml"]) if r["ml"] else None, float(r["gotas"] or 0), cantidad)
    p = next((p for p in existencias_portadores(conexion) if p["id"] == r["portador_id"]), None)
    if not ml or p is None:
        return vacio
    return {"portador_id": p["id"], "portador": p["nombre"], "ml": ml, "contado": p["contado"],
            "tienes": float(p["ml"]) if p["contado"] else None}


def falta_de_relleno(portador: str, necesitas: float, tienes: float) -> str:
    return (f"No alcanza {portador}: necesitas {necesitas:g} ml y el inventario dice {tienes:g}. "
            "Si sí tienes, regístralo primero (/ajuste ricino 50, o «llegó un ricino de 50 ml»).")


def proponer_estado_pedido(conexion: psycopg.Connection, entrada: EstadoPedidoEntrada) -> PropuestaEstadoPedido:
    p = conexion.execute("select p.id, p.estado, p.pagado, p.entregado, c.nombre from pedidos p "
                         "join clientes c on c.id = p.cliente_id where p.id = %s", (entrada.pedido_id,)).fetchone()
    base = dict(pedido_id=entrada.pedido_id, accion=entrada.accion, metodo_pago=entrada.metodo_pago)
    if p is None:
        return PropuestaEstadoPedido(valida=False, errores=["No existe ese pedido."], **base)
    errores = []
    if p["estado"] == "cancelado":
        errores.append("El pedido está cancelado.")
    elif entrada.accion == "confirmar" and p["estado"] == "confirmado":
        errores.append("Ya estaba confirmado.")
    elif entrada.accion == "pagado" and (p["pagado"] or entrada.metodo_pago is None):
        errores.append("Ya estaba pagado." if p["pagado"] else "Falta el método de pago.")
    elif entrada.accion == "entregado":
        mezclas = conexion.execute(
            "select r.nombre, pm.hecha, pm.entregada from pedido_mezclas pm join recetas r on r.id = pm.receta_id "
            "where pm.pedido_id = %s and not pm.cancelada", (entrada.pedido_id,)).fetchall()
        sin_hacer = [m["nombre"] for m in mezclas if not m["hecha"]]
        if p["estado"] != "confirmado":
            errores.append("El pedido no está confirmado.")
        elif mezclas and all(m["entregada"] for m in mezclas):
            errores.append("Ya estaba entregado.")
        elif sin_hacer:
            errores.append(f"Faltan por hacer: {', '.join(sin_hacer)}. Para entregar solo una parte, usa "
                           f"/pedido {entrada.pedido_id} y marca qué mezcla entregaste.")
    return PropuestaEstadoPedido(valida=not errores, cliente=p["nombre"], errores=errores, **base)


def detalle_pedido(conexion: psycopg.Connection, pedido_id: str) -> PedidoDetalle:
    p = conexion.execute("select p.*, c.nombre as cliente from pedidos p join clientes c on c.id = p.cliente_id "
                         "where upper(p.id) = upper(%s)", (pedido_id,)).fetchone()
    if p is None:
        return PedidoDetalle(encontrado=False, id=pedido_id)
    mezclas = [MezclaDetalle(id=m["id"], receta=m["receta"], cantidad=m["cantidad"],
                             precio_unitario=float(m["precio_unitario"]),
                             subtotal=total_pedido([(m["cantidad"], float(m["precio_unitario"]))]), hecha=m["hecha"],
                             entregada=m["entregada"], cancelada=m["cancelada"])
               for m in conexion.execute(
        "select pm.*, r.nombre as receta from pedido_mezclas pm join recetas r on r.id = pm.receta_id "
        "where pm.pedido_id = %s order by pm.id", (p["id"],))]
    vigentes = [m for m in mezclas if not m.cancelada]
    return PedidoDetalle(
        encontrado=True, id=p["id"], cliente=p["cliente"], fecha_entrega=p["fecha_entrega"], estado=p["estado"],
        pagado=p["pagado"], metodo_pago=p["metodo_pago"], entregado=bool(vigentes) and all(m.entregada for m in vigentes),
        total=total_pedido([(m.cantidad, m.precio_unitario) for m in vigentes]), nota=p["nota"], mezclas=mezclas)


def proponer_accion_mezcla(conexion: psycopg.Connection, entrada: MezclaAccionEntrada) -> PropuestaMezclaAccion:
    """Entregar o cancelar una sola mezcla de un pedido. No escribe nada."""
    m = conexion.execute(
        "select pm.*, r.nombre as receta, c.nombre as cliente, p.estado from pedido_mezclas pm "
        "join pedidos p on p.id = pm.pedido_id join recetas r on r.id = pm.receta_id "
        "join clientes c on c.id = p.cliente_id where pm.id = %s", (entrada.mezcla_id,)).fetchone()
    if m is None:
        return PropuestaMezclaAccion(valida=False, mezcla_id=entrada.mezcla_id, accion=entrada.accion,
                                     errores=["No existe esa mezcla."])
    errores = []
    if m["estado"] == "cancelado":
        errores.append("El pedido está cancelado.")
    elif m["cancelada"]:
        errores.append("Esta mezcla ya está cancelada.")
    elif m["entregada"]:
        errores.append("Esta mezcla ya se entregó.")
    elif entrada.accion == "entregar" and not m["hecha"]:
        errores.append("Primero márcala como hecha.")
    elif entrada.accion == "cancelar" and m["hecha"]:
        errores.append("Ya está hecha y el inventario ya se descontó; no se puede cancelar.")
    return PropuestaMezclaAccion(valida=not errores, mezcla_id=m["id"], accion=entrada.accion, pedido_id=m["pedido_id"],
                                 cliente=m["cliente"], receta=m["receta"], cantidad=m["cantidad"], errores=errores)


TAMANO = re.compile(r"\s*(?:de\s+)?(\d+(?:[.,]\d+)?)\s*ml\b", re.IGNORECASE)


def solo_tamano(texto: str) -> bool:
    """«5 ml», «de 5ml»: un tamaño sin receta."""
    return TAMANO.fullmatch(texto.strip()) is not None


def receta_con_tamano(conexion: psycopg.Connection, texto: str,
                      claves: dict[str, str]) -> tuple[str | None, str | None]:
    """Una receta escrita con su tamaño. «Barba 1 ml» → la receta Barba (es de 1 ml). «Barba 5 ml» → error que
    explica que Barba es de 1 ml. (receta_id, error); (None, None) si no es una receta con tamaño."""
    tamano = TAMANO.search(texto)
    if not tamano:
        return None, None
    base = TAMANO.sub("", texto).strip()
    ml = float(tamano.group(1).replace(",", "."))
    con_tamano, _ = resolver_nombre(f"{base} {ml:g} ml", claves)
    if con_tamano:
        return con_tamano, None
    receta_id, _ = resolver_nombre(base, claves)
    if receta_id is None:
        return None, None
    r = conexion.execute("select r.nombre, e.tipo, e.ml from recetas r join envases e on e.id = r.envase_id "
                         "where r.id = %s", (receta_id,)).fetchone()
    if r["ml"] is None or float(r["ml"]) == ml:
        return receta_id, None
    return None, (f"La receta {r['nombre']} es de {r['tipo']} {float(r['ml']):g} ml; no tengo una de "
                  f"{tamano.group(1)} ml. Si la vas a vender así, pídeme «crea {r['nombre']} de {tamano.group(1)} ml»: "
                  "multiplico las gotas y la guardo; luego cambias el pedido.")


def buscar_pedido_para_cambiar(conexion: psycopg.Connection, texto: str) -> tuple[dict | None, str | None]:
    """El pedido por su id (P001) o el único pedido vigente sin entregar de una clienta. (pedido, error)."""
    if re.fullmatch(r"\s*[Pp]\d+\s*", texto):
        p = conexion.execute("select p.*, c.nombre as cliente from pedidos p join clientes c on c.id = p.cliente_id "
                             "where upper(p.id) = upper(%s)", (texto.strip(),)).fetchone()
        return (p, None) if p else (None, f"No existe el pedido {texto.strip().upper()}.")
    cliente, parecidos = resolver_cliente(conexion, texto)
    if cliente is None:
        sugerencia = f" ¿Quisiste decir: {', '.join(parecidos)}?" if parecidos else ""
        return None, f"No encontré a «{texto}» en tus clientes.{sugerencia}"
    pedidos = conexion.execute(
        "select p.*, c.nombre as cliente from pedidos p join clientes c on c.id = p.cliente_id "
        "where p.cliente_id = %s and p.estado <> 'cancelado' and not p.entregado order by p.id",
        (cliente["id"],)).fetchall()
    if not pedidos:
        return None, f"{cliente['nombre']} no tiene pedidos sin entregar."
    if len(pedidos) > 1:
        return None, f"{cliente['nombre']} tiene varios pedidos: {', '.join(p['id'] for p in pedidos)}. ¿Cuál cambio?"
    return pedidos[0], None


def describir(cantidad: int, receta: str, precio: float) -> str:
    return f"{cantidad} × {receta} a ${precio:,.2f}".replace(".00", "")


def proponer_modificar_pedido(conexion: psycopg.Connection, entrada: ModificarPedidoEntrada,
                              referencia: date) -> PropuestaModificarPedido:
    """Cambia las mezclas que faltan por hacer de un pedido (o les agrega), la fecha o la nota. Las hechas no cambian;
    una mezcla que se queda conserva el precio acordado. No escribe nada."""
    pedido, error = buscar_pedido_para_cambiar(conexion, entrada.pedido)
    if pedido is None:
        return PropuestaModificarPedido(valida=False, errores=[error])
    base = dict(pedido_id=pedido["id"], cliente=pedido["cliente"], fecha_antes=pedido["fecha_entrega"],
                fecha_entrega=pedido["fecha_entrega"], nota=pedido["nota"])
    if pedido["estado"] == "cancelado":
        return PropuestaModificarPedido(valida=False, errores=["El pedido está cancelado."], **base)

    mezclas = conexion.execute(
        "select pm.id, pm.receta_id, pm.cantidad, pm.precio_unitario, pm.hecha, r.nombre from pedido_mezclas pm "
        "join recetas r on r.id = pm.receta_id where pm.pedido_id = %s and not pm.cancelada order by pm.id",
        (pedido["id"],)).fetchall()
    hechas = [m for m in mezclas if m["hecha"]]
    pendientes = [m for m in mezclas if not m["hecha"]]
    errores, advertencias = [], []
    cambios = dict(antes=[describir(m["cantidad"], m["nombre"], float(m["precio_unitario"])) for m in mezclas],
                   hechas=[describir(m["cantidad"], m["nombre"], float(m["precio_unitario"])) for m in hechas],
                   total_antes=total_pedido([(m["cantidad"], float(m["precio_unitario"])) for m in mezclas]))

    if entrada.entrega:
        fecha = leer_fecha(entrada.entrega, referencia)
        if fecha is None:
            errores.append(f"No entendí la fecha «{entrada.entrega}». Usa por ejemplo 25/11, 25 nov, viernes o mañana.")
        else:
            base["fecha_entrega"] = fecha
            cambios["cambia_fecha"] = fecha != pedido["fecha_entrega"]
    if entrada.nota is not None:
        base["nota"] = entrada.nota.strip() or None
        cambios["cambia_nota"] = base["nota"] != pedido["nota"]

    nuevas = []
    pedidas = entrada.mezclas if entrada.mezclas is not None else []
    recetas_pendientes = {m["nombre"] for m in pendientes}
    if len(recetas_pendientes) == 1:
        receta = recetas_pendientes.pop()
        pedidas = [m.model_copy(update={"receta": f"{receta} {m.receta.strip()}"}) if solo_tamano(m.receta) else m
                   for m in pedidas]
    if entrada.mezclas is not None and not pendientes and entrada.mezclas:
        errores.append("Todas las mezclas de este pedido ya están hechas; lo nuevo va en «agregar» o en otro pedido.")
    elif entrada.mezclas is not None and not entrada.mezclas and not entrada.agregar:
        errores.append("Para quitar todas las mezclas, cancela el pedido en /pedidos.")
    if pedidas or entrada.agregar:
        armado = proponer_pedido(conexion, PedidoEntrada(cliente=pedido["cliente"],
                                                         mezclas=[*pedidas, *entrada.agregar]),
                                 sin_pedido=pedido["id"])
        errores += [e for e in armado.errores if "clienta" not in e]
        advertencias += [a for a in armado.advertencias
                         if not a.startswith("Tomé") and "sin entregar. Si querías" not in a]
        acordados = {m["receta_id"]: float(m["precio_unitario"]) for m in pendientes}
        for m in armado.mezclas:
            if m.precio_origen != "pedido" and m.receta_id in acordados and entrada.mezclas is not None:
                m = m.model_copy(update={"precio_unitario": acordados[m.receta_id], "precio_origen": "pedido",
                                         "subtotal": total_pedido([(m.cantidad, acordados[m.receta_id])])})
            nuevas.append(m)
        if not armado.mezclas and not errores:
            errores.append("No pude armar las mezclas nuevas.")

    quitar_ids = [m["id"] for m in pendientes] if entrada.mezclas is not None else []
    quedan = [(m["cantidad"], float(m["precio_unitario"])) for m in mezclas if m["id"] not in quitar_ids]
    total = total_pedido(quedan + [(m.cantidad, m.precio_unitario) for m in nuevas])
    if pedido["pagado"] and pedido["metodo_pago"] != "regalo" and total != cambios["total_antes"]:
        advertencias.append(f"Este pedido ya estaba pagado ({pedido['metodo_pago']}) por "
                            f"${cambios['total_antes']:,.2f}; revisa la diferencia con la clienta.")
    mismas = sorted((m["receta_id"], m["cantidad"], float(m["precio_unitario"])) for m in pendientes)
    iguales = bool(quitar_ids) and mismas == sorted((m.receta_id, m.cantidad, m.precio_unitario) for m in nuevas)
    if iguales:
        quitar_ids, nuevas = [], []
    sin_cambio = not quitar_ids and not nuevas and not cambios.get("cambia_fecha") and not cambios.get("cambia_nota")
    if sin_cambio and not errores:
        errores.append("Con eso el pedido queda igual.")
    return PropuestaModificarPedido(valida=not errores, quitar_ids=quitar_ids, nuevas=nuevas, total=total,
                                    errores=errores, advertencias=advertencias, **base, **cambios)
