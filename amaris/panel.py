"""Consultas de solo lectura para el panel web (panel_web.py).

Regresan listas de diccionarios que el panel muestra como tablas. Las cuentas salen de calculos.py.
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import psycopg

from amaris.calculos import (costo_por_gota, envase_bajo, gotas_desde_ml, libres, ml_desde_gotas, nivel_aceite,
                             portador_bajo, valor_proporcional)
from amaris.herramientas import descripcion_envase, envases_comprometidos, gotas_comprometidas
from amaris.normalizar import clave

ZONA = "America/Mexico_City"

NOMBRES_MOVIMIENTO = {
    "compra": "Compra", "venta": "Mezcla vendida", "ajuste": "Ajuste por conteo", "regalo": "Regalo",
    "uso_personal": "Uso personal", "merma": "Merma",
}


# ---------- Inventario ----------


def inventario_aceites(conexion: psycopg.Connection) -> list[dict]:
    """Un renglón por aceite con lo que queda, lo apartado en pedidos y lo libre."""
    apartadas = gotas_comprometidas(conexion)
    filas = conexion.execute(
        "select ef.aceite_id, ef.aceite, sum(ef.ml_restantes) as ml, "
        "count(*) filter (where ef.estado = 'abierto' and ef.ml_restantes > 0) as abiertos, "
        "count(*) filter (where ef.estado = 'cerrado') as cerrados, "
        "string_agg(distinct ef.ubicacion, ', ') filter (where ef.ml_restantes > 0) as ubicaciones, "
        "c.precio_membresia, c.contenido, c.vigente "
        "from existencias_frascos ef join catalogo c on c.id = ef.aceite_id "
        "group by ef.aceite_id, ef.aceite, c.precio_membresia, c.contenido, c.vigente order by ef.aceite").fetchall()
    resultado = []
    for f in filas:
        ml = float(f["ml"])
        apartado = ml_desde_gotas(apartadas.get(f["aceite_id"], 0.0))
        ml_libres = libres(ml, apartado)
        resultado.append({
            "Aceite": f["aceite"], "ml": round(ml, 2), "Gotas": gotas_desde_ml(ml),
            "Apartado (ml)": round(apartado, 2), "Libre (ml)": round(ml_libres, 2),
            "Nivel": nivel_aceite(ml_libres), "Abiertos": f["abiertos"], "Cerrados": f["cerrados"],
            "Dónde": f["ubicaciones"],
            "Valor": valor_proporcional(ml, f["precio_membresia"], f["contenido"]),
            "Se vende": "sí" if f["vigente"] else "ya no",
        })
    return resultado


def inventario_frascos(conexion: psycopg.Connection) -> list[dict]:
    """Cada frasco físico que no está vacío, con su lugar."""
    filas = conexion.execute(
        "select id, aceite, ml_frasco, estado, ubicacion, posicion, ml_restantes from existencias_frascos "
        "where estado <> 'vacío' order by ubicacion nulls last, posicion nulls last, aceite").fetchall()
    return [{"Frasco": f["id"], "Aceite": f["aceite"], "Tamaño (ml)": float(f["ml_frasco"]),
             "Quedan (ml)": round(float(f["ml_restantes"]), 2), "Estado": f["estado"], "Caja": f["ubicacion"],
             "Lugar": f["posicion"]} for f in filas]


def nivel_envase(libres_: int, umbral: int | None, se_compra: bool) -> str | None:
    """Igual que en faltantes: solo avisan los envases que se siguen comprando."""
    if not se_compra:
        return None
    if not envase_bajo(libres_, umbral):
        return "ok"
    return "crítico" if libres_ == 0 else "bajo"


def inventario_envases(conexion: psycopg.Connection) -> list[dict]:
    apartadas = envases_comprometidos(conexion)
    filas = conexion.execute(
        "select ee.id, ee.tipo, ee.ml, ee.color, ee.umbral, ee.cantidad, ee.se_compra, e.costo_paquete, "
        "e.piezas_paquete from existencias_envases ee join envases e on e.id = ee.id order by ee.tipo, ee.ml").fetchall()
    resultado = []
    for e in filas:
        apartado = apartadas.get(e["id"], 0)
        libres_ = libres(int(e["cantidad"]), apartado)
        resultado.append({
            "Clave": e["id"], "Envase": descripcion_envase(e), "Piezas": int(e["cantidad"]), "Apartadas": apartado,
            "Libres": libres_, "Aviso en": e["umbral"], "Nivel": nivel_envase(libres_, e["umbral"], e["se_compra"]),
            "Se compra": "sí" if e["se_compra"] else "no",
            "Valor": valor_proporcional(int(e["cantidad"]), e["costo_paquete"], e["piezas_paquete"])})
    return resultado


def nivel_relleno(p: dict) -> str:
    ml = float(p["ml"])
    umbral = float(p["umbral_ml"]) if p["umbral_ml"] is not None else None
    if not portador_bajo(ml, umbral):
        return "ok"
    return "crítico" if ml <= 0 else "bajo"


def inventario_rellenos(conexion: psycopg.Connection) -> list[dict]:
    filas = conexion.execute("select * from existencias_portadores order by nombre").fetchall()
    return [{"Relleno": p["nombre"], "ml": round(float(p["ml"]), 1) if p["contado"] else None,
             "Aviso en (ml)": float(p["umbral_ml"]) if p["umbral_ml"] is not None else None,
             "Nivel": nivel_relleno(p) if p["contado"] else None,
             "Contado": "sí" if p["contado"] else "falta contar",
             "Valor": valor_proporcional(float(p["ml"]), p["costo_paquete"], p["ml_paquete"]) if p["contado"]
             else None} for p in filas]


# ---------- Pedidos ----------


def hoy() -> date:
    return datetime.now(ZoneInfo(ZONA)).date()


def alerta_de_entrega(fecha_entrega: date | None, entregado: bool, dia: date) -> str | None:
    if fecha_entrega is None or entregado:
        return None
    if fecha_entrega < dia:
        return "atrasado"
    if fecha_entrega == dia:
        return "entrega hoy"
    return None


def pedidos_activos(conexion: psycopg.Connection) -> list[dict]:
    """Pedidos no cancelados que siguen por confirmar, por hacer, por entregar o por cobrar."""
    pedidos = conexion.execute(
        "select p.id, c.nombre as clienta, p.fecha_entrega, p.estado, p.pagado, p.metodo_pago, p.nota, "
        "(p.creado_en at time zone %s)::date as creado "
        "from pedidos p join clientes c on c.id = p.cliente_id where p.estado <> 'cancelado' "
        "order by p.fecha_entrega nulls last, p.creado_en", (ZONA,)).fetchall()
    mezclas: dict[str, list[dict]] = {}
    for m in conexion.execute(
            "select pm.pedido_id, r.nombre, pm.cantidad, pm.precio_unitario, pm.hecha, pm.entregada "
            "from pedido_mezclas pm join recetas r on r.id = pm.receta_id where not pm.cancelada order by pm.id"):
        mezclas.setdefault(m["pedido_id"], []).append(m)

    resultado = []
    dia = hoy()
    for p in pedidos:
        lista = mezclas.get(p["id"], [])
        if not lista:
            continue
        entregado = all(m["entregada"] for m in lista)
        if p["estado"] == "confirmado" and p["pagado"] and entregado:
            continue
        hechas = sum(m["hecha"] for m in lista)
        resultado.append({
            "Pedido": p["id"], "Clienta": p["clienta"], "Entrega": p["fecha_entrega"],
            "Alerta": alerta_de_entrega(p["fecha_entrega"], entregado, dia),
            "Estado": "por confirmar" if p["estado"] == "por_confirmar" else "confirmado",
            "Mezclas": ", ".join(f"{m['cantidad']}× {m['nombre']}" for m in lista),
            "Hechas": f"{hechas} de {len(lista)}", "Entregado": "sí" if entregado else "no",
            "Pagado": p["metodo_pago"] if p["pagado"] else "no",
            "Total": sum(m["cantidad"] * float(m["precio_unitario"]) for m in lista),
            "Pedido el": p["creado"], "Nota": p["nota"],
            "recetas": [(m["nombre"], m["cantidad"]) for m in lista],
        })
    return resultado


# ---------- Dinero y especie ----------


def movimientos_dinero(conexion: psycopg.Connection) -> list[dict]:
    """Lo que entró y salió en dinero, con fecha:

    - Ingresos: ventas del Excel (histórico) y pedidos del bot pagados (en la fecha en que se pagaron).
    - Egresos: entradas al inventario (compras) valuadas a precio distribuidor de hoy, porque el bot no guarda
      cuánto se pagó.
    """
    resultado = []
    for v in conexion.execute(
            "select v.fecha, coalesce(c.nombre, 'sin clienta') as clienta, "
            "coalesce(r.nombre, v.producto_original) as producto, v.cantidad, v.total from ventas v "
            "left join clientes c on c.id = v.cliente_id left join recetas r on r.id = v.receta_id"):
        resultado.append({"Fecha": v["fecha"], "Tipo": "Ingreso", "Concepto": "Venta (Excel)",
                          "Detalle": f"{v['clienta']}: {v['cantidad']}× {v['producto']}",
                          "Monto": float(v["total"])})

    for p in conexion.execute(
            "select p.id, c.nombre as clienta, p.metodo_pago, (p.pagado_en at time zone %s)::date as fecha, "
            "(p.creado_en at time zone %s)::date as creado, "
            "sum(pm.cantidad * pm.precio_unitario) as total, "
            "string_agg(pm.cantidad || '× ' || r.nombre, ', ' order by pm.id) as mezclas "
            "from pedidos p join clientes c on c.id = p.cliente_id "
            "join pedido_mezclas pm on pm.pedido_id = p.id and not pm.cancelada "
            "join recetas r on r.id = pm.receta_id "
            "where p.pagado and p.estado <> 'cancelado' group by p.id, c.nombre", (ZONA, ZONA)):
        resultado.append({"Fecha": p["fecha"] or p["creado"], "Tipo": "Ingreso",
                          "Concepto": f"Pedido {p['id']} ({p['metodo_pago']})",
                          "Detalle": f"{p['clienta']}: {p['mezclas']}", "Monto": float(p["total"])})

    for m in especie(conexion, tipos=("compra",)):
        resultado.append({"Fecha": m["Fecha"], "Tipo": "Egreso", "Concepto": "Compra (estimada)",
                          "Detalle": f"{m['Cantidad']:g} {m['Unidad']} de {m['Producto']}",
                          "Monto": -(m["Valor"] or 0)})
    resultado.sort(key=lambda r: r["Fecha"], reverse=True)
    return resultado


def especie(conexion: psycopg.Connection, tipos: tuple[str, ...] | None = None) -> list[dict]:
    """Cada movimiento del inventario (sin el conteo inicial) con su valor a precio distribuidor de hoy."""
    filtro = "and m.tipo = any(%(tipos)s)" if tipos else ""
    filas = conexion.execute(
        "select (m.fecha at time zone %(zona)s)::date as fecha, m.tipo, m.nota, m.delta_ml, m.delta_piezas, "
        "case when m.frasco_id is not null then 'Aceite' when m.envase_id is not null then 'Envase' "
        "     else 'Relleno' end as clase, "
        "coalesce(c.nombre, e.id, po.nombre) as producto, "
        "e.tipo as envase_tipo, e.ml as envase_ml, e.color as envase_color, "
        "coalesce(c.precio_membresia, e.costo_paquete, po.costo_paquete) as costo_paquete, "
        "coalesce(c.contenido, e.piezas_paquete, po.ml_paquete) as tamano_paquete "
        "from movimientos m "
        "left join frascos f on f.id = m.frasco_id left join catalogo c on c.id = f.aceite_id "
        "left join envases e on e.id = m.envase_id left join portadores po on po.id = m.portador_id "
        f"where m.tipo <> 'conteo_inicial' {filtro} order by m.fecha desc",
        {"zona": ZONA, "tipos": list(tipos) if tipos else None}).fetchall()
    resultado = []
    for f in filas:
        cantidad = float(f["delta_ml"]) if f["delta_ml"] is not None else float(f["delta_piezas"])
        producto = f["producto"]
        if f["clase"] == "Envase":
            producto = descripcion_envase({"tipo": f["envase_tipo"], "ml": f["envase_ml"], "color": f["envase_color"]})
        resultado.append({
            "Fecha": f["fecha"], "Movimiento": NOMBRES_MOVIMIENTO.get(f["tipo"], f["tipo"]),
            "Dirección": "Entra" if cantidad > 0 else "Sale", "Clase": f["clase"], "Producto": producto,
            "Cantidad": abs(cantidad), "Unidad": "piezas" if f["delta_piezas"] is not None else "ml",
            "Valor": abs(valor_proporcional(cantidad, f["costo_paquete"], f["tamano_paquete"]) or 0) or None,
            "Nota": f["nota"],
        })
    return resultado


def mes_de(fecha: date) -> str:
    return f"{fecha.year}-{fecha.month:02d}"


# ---------- Listas para los buscadores ----------


def nombres_recetas(conexion: psycopg.Connection) -> list[dict]:
    """Recetas de Amaris activas con sus aceites, para buscar por nombre o por ingrediente."""
    filas = conexion.execute(
        "select r.nombre, r.tipo, r.precio_fijo, e.tipo as envase_tipo, e.ml, e.color, "
        "string_agg(c.nombre, ', ' order by ri.gotas desc) as aceites, "
        "string_agg(c.nombre, ', ' order by c.nombre) filter (where not c.vigente) as ya_no_se_venden "
        "from recetas r join envases e on e.id = r.envase_id "
        "left join receta_ingredientes ri on ri.receta_id = r.id left join catalogo c on c.id = ri.aceite_id "
        "where r.activa and r.tipo in ('mezcla', 'difusor') "
        "group by r.id, e.tipo, e.ml, e.color order by r.nombre").fetchall()
    return [{"Receta": f["nombre"], "Tipo": f["tipo"],
             "Envase": descripcion_envase({"tipo": f["envase_tipo"], "ml": f["ml"], "color": f["color"]}),
             "Aceites": f["aceites"], "Precio fijo": float(f["precio_fijo"]) if f["precio_fijo"] else None,
             "Avisos": f"ya no se vende: {f['ya_no_se_venden']}" if f["ya_no_se_venden"] else None}
            for f in filas]


def nombres_afecciones(conexion: psycopg.Connection) -> list[str]:
    return [f["nombre"] for f in conexion.execute(
        "select distinct a.nombre from recetario.afecciones a where exists "
        "(select 1 from recetario.receta_afecciones ra where ra.afeccion_id = a.id) or exists "
        "(select 1 from recetario.aceite_usos u where u.afeccion_id = a.id) order by a.nombre")]


def nombres_aceites(conexion: psycopg.Connection) -> list[str]:
    """Aceites del catálogo: primero los que hay en inventario."""
    return [f["nombre"] for f in conexion.execute(
        "select c.nombre, bool_or(f.id is not null) as hay from catalogo c left join frascos f on f.aceite_id = c.id "
        "where c.es_aceite group by c.nombre order by hay desc, c.nombre")]


def recetas_con_aceite(conexion: psycopg.Connection, aceite: str) -> list[str]:
    return [f["nombre"] for f in conexion.execute(
        "select distinct r.nombre from recetas r join receta_ingredientes ri on ri.receta_id = r.id "
        "join catalogo c on c.id = ri.aceite_id where r.activa and r.tipo in ('mezcla', 'difusor') "
        "and c.nombre = %s order by r.nombre", (aceite,))]


# ---------- Cotizar ----------


def receta_del_recetario(conexion: psycopg.Connection, receta_id: str) -> dict:
    """Ingredientes de una receta de la literatura, listos para cotizar: el nombre del catálogo cuando lo hay."""
    receta = conexion.execute("select envase, envase_id from recetario.recetas where id = %s", (receta_id,)).fetchone()
    ingredientes = [{"Aceite": f["catalogo"] or f["nombre"], "Gotas": float(f["gotas"]) if f["gotas"] else None,
                     "Partes": float(f["partes"]) if f["partes"] else None, "En catálogo": f["catalogo"] is not None}
                    for f in conexion.execute(
        "select ac.nombre, c.nombre as catalogo, ri.gotas, ri.partes from recetario.receta_ingredientes ri "
        "join recetario.aceites ac on ac.id = ri.aceite_id left join catalogo c on c.id = ri.aceite_id "
        "where ri.receta_id = %s order by ri.id", (receta_id,))]
    return {"envase": receta["envase"], "envase_id": receta["envase_id"], "ingredientes": ingredientes}


def lista_envases(conexion: psycopg.Connection) -> list[dict]:
    """Envases con precio, para elegir en qué se cotiza una mezcla."""
    return [{"id": e["id"], "nombre": f"{descripcion_envase(e)} ({e['id']})"} for e in conexion.execute(
        "select id, tipo, ml, color from envases where costo_paquete is not null and piezas_paquete is not null "
        "order by tipo, ml, color")]


def precios_de_aceite(conexion: psycopg.Connection, nombre: str) -> list[dict]:
    """Cada presentación del catálogo doTERRA de ese aceite (frasco, Touch…) con precio distribuidor y público."""
    buscado = clave(nombre)
    filas = conexion.execute(
        "select nombre, contenido, unidad, precio_membresia, precio_sin_membresia, pv, vigente from catalogo "
        "order by contenido desc nulls last").fetchall()
    resultado = []
    for f in filas:
        if f" {buscado} " not in f" {clave(f['nombre'])} ":
            continue
        contenido = float(f["contenido"]) if f["contenido"] is not None else None
        distribuidor = float(f["precio_membresia"]) if f["precio_membresia"] is not None else None
        en_ml = f["unidad"] == "ml" and contenido
        resultado.append({
            "Presentación": f["nombre"], "Contenido": f"{contenido:g} {f['unidad']}" if contenido else None,
            "Distribuidor": distribuidor,
            "Público": float(f["precio_sin_membresia"]) if f["precio_sin_membresia"] is not None else None,
            "PV": float(f["pv"]) if f["pv"] is not None else None,
            "Por ml": round(distribuidor / contenido, 2) if en_ml and distribuidor else None,
            "Por gota": round(costo_por_gota(distribuidor, contenido), 2) if en_ml and distribuidor else None,
            "Se vende": "sí" if f["vigente"] else "ya no",
        })
    return sorted(resultado, key=lambda r: clave(r["Presentación"]) != buscado)
