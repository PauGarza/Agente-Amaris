"""Escrituras con confirmación. Solo las usa el bot al apretar un botón; nunca se exponen al LLM.

Flujo: una herramienta de lectura arma la propuesta → guardar_propuesta la deja 'pendiente' →
Pau aprieta Confirmar → confirmar_propuesta la aplica en una sola transacción.
"""
from datetime import timedelta
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from amaris.calculos import ajuste_ml, ml_de_piezas
from amaris.herramientas import (buscar_en_lista, pendientes_de_comprar, plan_entrada_aceite, proponer_acomodo,
                                 proponer_ajuste, proponer_lista_compra, receta_de_presentacion)
from amaris.modelos import (AcomodarEntrada, AjusteEntrada, EstadoPedidoEntrada, FrascoRecorrido, ListaCompraEntrada,
                            MezclaAccionEntrada, PresentacionNueva, PropuestaAcomodo, PropuestaAjuste, PropuestaCliente,
                            PropuestaEntradaAceite, PropuestaEntradaEnvase, PropuestaEnvase, PropuestaEstadoPedido,
                            PropuestaListaCompra, PropuestaMezclaAccion, PropuestaMezclaHecha,
                            PropuestaModificarPedido, PropuestaPedido,
                            PropuestaReceta, ResultadoConfirmacion)
from amaris.pedidos import proponer_accion_mezcla, proponer_estado_pedido, proponer_mezcla_hecha

VIGENCIA = timedelta(minutes=30)
CAJAS_CAMBIARON = "Las cajas cambiaron desde que se armó la propuesta. Pídela de nuevo."


def conectar_escritura(database_url: str) -> psycopg.Connection:
    return psycopg.connect(database_url, row_factory=dict_row)


def guardar_propuesta(conexion: psycopg.Connection, chat_id: int, tipo: str, contenido: dict) -> UUID:
    with conexion.transaction():
        fila = conexion.execute(
            "insert into propuestas (chat_id, tipo, contenido) values (%s, %s, %s) returning id",
            (chat_id, tipo, Jsonb(contenido))).fetchone()
    return fila["id"]


def tomar_pendiente(conexion: psycopg.Connection, propuesta_id: UUID, chat_id: int) -> dict | None:
    """Bloquea la propuesta para que dos clics no la apliquen dos veces."""
    return conexion.execute(
        "select id, tipo, contenido, creada_en, now() - creada_en as edad from propuestas "
        "where id = %s and chat_id = %s and estado = 'pendiente' for update", (propuesta_id, chat_id)).fetchone()


def cerrar(conexion: psycopg.Connection, propuesta_id: UUID, estado: str):
    conexion.execute("update propuestas set estado = %s, resuelta_en = now() where id = %s", (estado, propuesta_id))


def aplicar_envase(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaEnvase(**contenido)
    cambiados = conexion.execute("update envases set se_compra = %s where id = %s",
                                 (propuesta.se_compra_nuevo, propuesta.envase_id)).rowcount
    if cambiados != 1:
        raise RuntimeError(f"No existe el envase {propuesta.envase_id}")
    if propuesta.se_compra_nuevo:
        return f"Listo: {propuesta.descripcion} ({propuesta.envase_id}) vuelve a avisarte cuando se acabe."
    return f"Listo: {propuesta.descripcion} ({propuesta.envase_id}) ya no sale en faltantes."


class PropuestaObsoleta(Exception):
    """Algo cambió entre la propuesta y la confirmación (ej. otra entrada movió las cajas)."""


def exigir_valida(actual):
    """La propuesta se vuelve a armar al confirmar; si ya no es válida, no se aplica."""
    if not actual.valida:
        raise PropuestaObsoleta(" ".join(actual.errores))


def recorrer(conexion: psycopg.Connection, recorridos: list[FrascoRecorrido]):
    for r in recorridos:
        conexion.execute("update frascos set ubicacion = %s, posicion = %s where id = %s",
                         (r.a_ubicacion, r.a_posicion, r.id))


def siguiente_numero(conexion: psycopg.Connection, tabla: str, prefijo: str) -> int:
    """El número que sigue en ids como F012, C003, R045 o P007."""
    fila = conexion.execute(f"select coalesce(max(substring(id from 2)::int), 0) + 1 as n from {tabla} "
                            f"where id ~ '^{prefijo}[0-9]+$'").fetchone()
    return fila["n"]


def aplicar_entrada_aceite(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaEntradaAceite(**contenido)
    if propuesta.ml_frasco is None:
        raise PropuestaObsoleta("Falta de cuántos ml es el frasco.")
    if propuesta.portador_id:
        return aplicar_entrada_portador(conexion, propuesta, propuesta_id)
    conexion.execute("lock table frascos in share row exclusive mode")
    nuevos, acomodo, _ = plan_entrada_aceite(conexion, propuesta.aceite_id, propuesta.aceite, len(propuesta.nuevos))
    recorridos = [FrascoRecorrido(**vars(c)) for c in acomodo.cambios] if acomodo else []
    if nuevos != propuesta.nuevos or recorridos != propuesta.recorridos:
        raise PropuestaObsoleta(CAJAS_CAMBIARON)
    recorrer(conexion, recorridos)
    numero = siguiente_numero(conexion, "frascos", "F")
    ids = []
    for nuevo in nuevos:
        frasco_id = f"F{numero:03d}"
        numero += 1
        conexion.execute(
            "insert into frascos (id, aceite_id, nombre_original, etiqueta, ml_frasco, estado, ubicacion, posicion, "
            "origen) values (%s, %s, %s, %s, %s, 'cerrado', %s, %s, 'Entrada por el bot')",
            (frasco_id, propuesta.aceite_id, propuesta.aceite, propuesta.aceite, propuesta.ml_frasco, nuevo.ubicacion,
             nuevo.posicion))
        conexion.execute(
            "insert into movimientos (tipo, frasco_id, delta_ml, propuesta_id, nota) "
            "values ('compra', %s, %s, %s, 'Entrada por el bot')", (frasco_id, propuesta.ml_frasco, propuesta_id))
        ids.append(f"{frasco_id} → {nuevo.ubicacion}")
    texto = f"Listo: {len(ids)} frasco(s) de {propuesta.aceite} de {propuesta.ml_frasco:g} ml ({', '.join(ids)})."
    tachados = conexion.execute("update lista_compras set comprado = true, comprado_en = now() "
                                "where aceite_id = %s and not comprado", (propuesta.aceite_id,)).rowcount
    if tachados:
        texto += " Lo taché de tu lista de compras."
    return texto


def aplicar_entrada_portador(conexion: psycopg.Connection, propuesta: PropuestaEntradaAceite,
                             propuesta_id: UUID) -> str:
    ml = ml_de_piezas(propuesta.ml_frasco, len(propuesta.nuevos))
    conexion.execute("insert into movimientos (tipo, portador_id, delta_ml, propuesta_id, nota) "
                     "values ('compra', %s, %s, %s, 'Entrada por el bot')", (propuesta.portador_id, ml, propuesta_id))
    total = conexion.execute("select ml from existencias_portadores where id = %s",
                             (propuesta.portador_id,)).fetchone()["ml"]
    texto = f"Listo: +{ml:g} ml de {propuesta.aceite}. Ahora tienes {float(total):g} ml."
    renglon = buscar_en_lista(pendientes_de_comprar(conexion), propuesta.aceite, None)
    if renglon:
        conexion.execute("update lista_compras set comprado = true, comprado_en = now() where id = %s", (renglon["id"],))
        texto += " Lo taché de tu lista de compras."
    return texto


def aplicar_entrada_envase(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaEntradaEnvase(**contenido)
    conexion.execute("insert into movimientos (tipo, envase_id, delta_piezas, propuesta_id, nota) "
                     "values ('compra', %s, %s, %s, 'Entrada por el bot')",
                     (propuesta.envase_id, propuesta.piezas, propuesta_id))
    total = conexion.execute("select cantidad from existencias_envases where id = %s",
                             (propuesta.envase_id,)).fetchone()["cantidad"]
    return f"Listo: +{propuesta.piezas} {propuesta.descripcion} ({propuesta.envase_id}). Ahora tienes {total}."


def aplicar_acomodo(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaAcomodo(**contenido)
    conexion.execute("lock table frascos in share row exclusive mode")
    actual = proponer_acomodo(conexion, AcomodarEntrada(aceite=propuesta.aceite))
    if (actual.frasco_id, actual.a_ubicacion, actual.a_posicion, actual.recorridos) != (
            propuesta.frasco_id, propuesta.a_ubicacion, propuesta.a_posicion, propuesta.recorridos):
        raise PropuestaObsoleta(CAJAS_CAMBIARON)
    recorrer(conexion, propuesta.recorridos)
    conexion.execute("update frascos set ubicacion = %s, posicion = %s, etiqueta = coalesce(etiqueta, nombre_original) "
                     "where id = %s", (propuesta.a_ubicacion, propuesta.a_posicion, propuesta.frasco_id))
    return f"Listo: {propuesta.aceite} ({propuesta.frasco_id}) quedó en {propuesta.a_ubicacion}, lugar {propuesta.a_posicion}."


def aplicar_cliente(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaCliente(**contenido)
    cliente_id = crear_cliente(conexion, propuesta.nombre, propuesta.notas)
    return f"Listo: {propuesta.nombre} quedó registrada como cliente ({cliente_id})."


def crear_cliente(conexion: psycopg.Connection, nombre: str, notas: str | None = None) -> str:
    conexion.execute("lock table clientes in share row exclusive mode")
    cliente_id = f"C{siguiente_numero(conexion, 'clientes', 'C'):03d}"
    conexion.execute("insert into clientes (id, nombre, activo, notas) values (%s, %s, true, %s)",
                     (cliente_id, nombre, notas))
    return cliente_id


def siguiente_id_receta(conexion: psycopg.Connection) -> str:
    return f"R{siguiente_numero(conexion, 'recetas', 'R'):03d}"


def receta_interna(conexion: psycopg.Connection, nombre: str, nueva: PresentacionNueva) -> str:
    """La receta oculta de un vial o Touch de un aceite. Si alguien ya la creó mientras tanto, usa esa."""
    conexion.execute("lock table recetas in share row exclusive mode")
    existente = receta_de_presentacion(conexion, nueva.aceite_id, nueva.envase_id)
    if existente:
        return existente["id"]
    receta_id = siguiente_id_receta(conexion)
    conexion.execute(
        "insert into recetas (id, nombre, tipo, envase_id, portador_id, diluir, escalable, activa, origen, "
        "nombre_original) values (%s, %s, %s, %s, %s, %s, false, true, 'Presentación de un aceite', %s)",
        (receta_id, nombre, nueva.tipo, nueva.envase_id, nueva.portador_id, nueva.portador_id is not None, nombre))
    conexion.execute("insert into receta_ingredientes (receta_id, aceite_id, nombre_original, gotas) "
                     "values (%s, %s, %s, %s)", (receta_id, nueva.aceite_id, nueva.aceite, nueva.gotas))
    return receta_id


def aplicar_pedido(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaPedido(**contenido)
    if not propuesta.valida:
        raise PropuestaObsoleta("El pedido tenía errores.")
    pedido_id = crear_pedido(conexion, propuesta)
    sigue = "Cuando confirme, usa /pedidos." if propuesta.por_confirmar else "Ya está en tus mezclas por hacer."
    if propuesta.total == 0:
        sigue += " " + AVISO_REGALO
    return (f"Listo: pedido {pedido_id} de {propuesta.cliente} por ${propuesta.total:,.2f}. {sigue}"
            + aviso_cliente_nuevo(propuesta))


def aplicar_venta(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    """Venta ya entregada: pedido confirmado + cada mezcla hecha (descuenta inventario) + entregada, y pagada si
    se dijo cómo. Todo en la misma transacción: si algo ya no alcanza, no se guarda nada."""
    propuesta = PropuestaPedido(**contenido)
    if not propuesta.valida or not propuesta.vendido:
        raise PropuestaObsoleta("La venta tenía errores.")
    pedido_id = crear_pedido(conexion, propuesta)
    abiertos = []
    for fila in conexion.execute("select id from pedido_mezclas where pedido_id = %s order by id",
                                 (pedido_id,)).fetchall():
        abiertos += hacer_mezcla(conexion, fila["id"], propuesta_id)
    conexion.execute("update pedido_mezclas set entregada = true, entregada_en = now() where pedido_id = %s",
                     (pedido_id,))
    actualizar_entregado(conexion, pedido_id)
    if propuesta.total == 0:
        pago = AVISO_REGALO
    elif propuesta.metodo_pago:
        conexion.execute("update pedidos set pagado = true, metodo_pago = %s, pagado_en = now() where id = %s",
                         (propuesta.metodo_pago, pedido_id))
        pago = f"Pagado ({propuesta.metodo_pago})."
    else:
        pago = "Queda por cobrar: márcalo en /pedidos cuando te pague."
    texto = (f"Listo: venta {pedido_id} a {propuesta.cliente} por ${propuesta.total:,.2f}, entregada; "
             f"se descontó del inventario. {pago}")
    if abiertos:
        texto += " Se abrieron: " + ", ".join(abiertos) + "."
    return texto + aviso_cliente_nuevo(propuesta)


AVISO_REGALO = "🎁 Es un regalo: no queda nada por cobrar."


def aviso_cliente_nuevo(propuesta: PropuestaPedido) -> str:
    if not propuesta.cliente_nuevo:
        return ""
    return f" Se registró a {propuesta.cliente} como cliente nuevo ({propuesta.cliente_id})."


def crear_pedido(conexion: psycopg.Connection, propuesta: PropuestaPedido) -> str:
    """Si la clienta es nueva, la registra en la misma transacción. Si el total es $0 es un regalo: queda pagado
    con método «regalo» para que no aparezca por cobrar."""
    if propuesta.cliente_nuevo:
        propuesta.cliente_id = crear_cliente(conexion, propuesta.cliente)
    conexion.execute("lock table pedidos in share row exclusive mode")
    pedido_id = f"P{siguiente_numero(conexion, 'pedidos', 'P'):03d}"
    estado = "por_confirmar" if propuesta.por_confirmar else "confirmado"
    conexion.execute("insert into pedidos (id, cliente_id, fecha_entrega, estado, nota) values (%s, %s, %s, %s, %s)",
                     (pedido_id, propuesta.cliente_id, propuesta.fecha_entrega, estado, propuesta.nota))
    insertar_mezclas(conexion, pedido_id, propuesta.mezclas)
    if propuesta.total == 0:
        conexion.execute("update pedidos set pagado = true, metodo_pago = 'regalo', pagado_en = now() where id = %s",
                         (pedido_id,))
    return pedido_id


def insertar_mezclas(conexion: psycopg.Connection, pedido_id: str, mezclas: list) -> None:
    receta_ids = [m.receta_id or receta_interna(conexion, m.receta, m.nueva) for m in mezclas]
    conexion.cursor().executemany(
        "insert into pedido_mezclas (pedido_id, receta_id, cantidad, precio_unitario) values (%s, %s, %s, %s)",
        [(pedido_id, receta_id, m.cantidad, m.precio_unitario) for m, receta_id in zip(mezclas, receta_ids)])


def aplicar_modificar_pedido(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    """Quita las mezclas pendientes que se reemplazan, agrega las nuevas y cambia fecha o nota. Si el pedido cambió
    desde la propuesta (alguna mezcla ya se hizo o se canceló), no aplica nada. Un total de $0 queda como regalo;
    un regalo que ahora cuesta algo vuelve a quedar por cobrar."""
    propuesta = PropuestaModificarPedido(**contenido)
    if not propuesta.valida:
        raise PropuestaObsoleta("La propuesta tenía errores.")
    pedido = conexion.execute("select estado, pagado, metodo_pago from pedidos where id = %s for update",
                              (propuesta.pedido_id,)).fetchone()
    if pedido is None or pedido["estado"] == "cancelado":
        raise PropuestaObsoleta("El pedido ya no existe o se canceló.")
    if propuesta.quitar_ids:
        siguen = {f["id"] for f in conexion.execute(
            "select id from pedido_mezclas where id = any(%s) and not hecha and not cancelada",
            (propuesta.quitar_ids,))}
        if siguen != set(propuesta.quitar_ids):
            raise PropuestaObsoleta("El pedido cambió desde la propuesta (se hizo o canceló una mezcla). Pídelo de nuevo.")
        conexion.execute("delete from pedido_mezclas where id = any(%s)", (propuesta.quitar_ids,))
    insertar_mezclas(conexion, propuesta.pedido_id, propuesta.nuevas)
    if propuesta.cambia_fecha:
        conexion.execute("update pedidos set fecha_entrega = %s where id = %s",
                         (propuesta.fecha_entrega, propuesta.pedido_id))
    if propuesta.cambia_nota:
        conexion.execute("update pedidos set nota = %s where id = %s", (propuesta.nota, propuesta.pedido_id))
    total = float(conexion.execute(
        "select coalesce(sum(cantidad * precio_unitario), 0) as total from pedido_mezclas "
        "where pedido_id = %s and not cancelada", (propuesta.pedido_id,)).fetchone()["total"])
    extra = ""
    if total == 0 and not pedido["pagado"]:
        conexion.execute("update pedidos set pagado = true, metodo_pago = 'regalo', pagado_en = now() where id = %s",
                         (propuesta.pedido_id,))
        extra = " " + AVISO_REGALO
    elif total > 0 and pedido["metodo_pago"] == "regalo":
        conexion.execute("update pedidos set pagado = false, metodo_pago = null, pagado_en = null where id = %s",
                         (propuesta.pedido_id,))
        extra = " Ya no es regalo: queda por cobrar."
    actualizar_entregado(conexion, propuesta.pedido_id)
    return f"Listo: pedido {propuesta.pedido_id} de {propuesta.cliente} modificado; total ${total:,.2f}.{extra}"


def aplicar_mezcla_hecha(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaMezclaHecha(**contenido)
    abiertos = hacer_mezcla(conexion, propuesta.mezcla_id, propuesta_id)
    texto = (f"Listo: {propuesta.cantidad} {propuesta.receta} para {propuesta.cliente} hecha(s); "
             "se descontó del inventario.")
    if abiertos:
        texto += " Se abrieron: " + ", ".join(abiertos) + "."
    return texto


def hacer_mezcla(conexion: psycopg.Connection, mezcla_id: int, propuesta_id: UUID) -> list[str]:
    """Descuenta aceites y envases de una mezcla y la marca hecha. Revisa de nuevo que alcance; si no, no aplica.
    Devuelve los frascos que se abrieron."""
    conexion.execute("select 1 from pedido_mezclas where id = %s for update", (mezcla_id,))
    conexion.execute("lock table frascos in share row exclusive mode")
    actual = proponer_mezcla_hecha(conexion, mezcla_id)
    exigir_valida(actual)
    abiertos = []
    for toma in actual.tomas:
        conexion.execute("insert into movimientos (tipo, frasco_id, delta_ml, pedido_mezcla_id, propuesta_id, nota) "
                         "values ('venta', %s, %s, %s, %s, %s)",
                         (toma.frasco_id, -toma.ml, actual.mezcla_id, propuesta_id, f"{actual.receta} x{actual.cantidad}"))
        if toma.abrir:
            conexion.execute("update frascos set estado = 'abierto' where id = %s", (toma.frasco_id,))
            abiertos.append(f"{toma.aceite} ({toma.frasco_id})")
    conexion.execute("insert into movimientos (tipo, envase_id, delta_piezas, pedido_mezcla_id, propuesta_id, nota) "
                     "values ('venta', %s, %s, %s, %s, %s)",
                     (actual.envase_id, -actual.envase_piezas, actual.mezcla_id, propuesta_id,
                      f"{actual.receta} x{actual.cantidad}"))
    if actual.portador_id and actual.relleno_ml and actual.portador_contado:
        conexion.execute("insert into movimientos (tipo, portador_id, delta_ml, pedido_mezcla_id, propuesta_id, nota) "
                         "values ('venta', %s, %s, %s, %s, %s)",
                         (actual.portador_id, -actual.relleno_ml, actual.mezcla_id, propuesta_id,
                          f"Relleno {actual.receta} x{actual.cantidad}"))
    conexion.execute("update pedido_mezclas set hecha = true, hecha_en = now() where id = %s", (actual.mezcla_id,))
    return abiertos


def aplicar_estado_pedido(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaEstadoPedido(**contenido)
    conexion.execute("select 1 from pedidos where id = %s for update", (propuesta.pedido_id,))
    actual = proponer_estado_pedido(conexion, EstadoPedidoEntrada(pedido_id=propuesta.pedido_id,
                                                                  accion=propuesta.accion,
                                                                  metodo_pago=propuesta.metodo_pago))
    exigir_valida(actual)
    pedido_id = propuesta.pedido_id
    if propuesta.accion == "confirmar":
        conexion.execute("update pedidos set estado = 'confirmado' where id = %s", (pedido_id,))
        texto = "confirmado; ya está en tus mezclas por hacer"
    elif propuesta.accion == "pagado":
        conexion.execute("update pedidos set pagado = true, metodo_pago = %s, pagado_en = now() where id = %s",
                         (propuesta.metodo_pago, pedido_id))
        texto = f"pagado ({propuesta.metodo_pago})"
    elif propuesta.accion == "entregado":
        conexion.execute("update pedido_mezclas set entregada = true, entregada_en = now() "
                         "where pedido_id = %s and not cancelada and not entregada", (pedido_id,))
        actualizar_entregado(conexion, pedido_id)
        texto = "entregado completo"
    else:
        conexion.execute("update pedido_mezclas set cancelada = true, cancelada_en = now() "
                         "where pedido_id = %s and not hecha and not cancelada", (pedido_id,))
        conexion.execute("update pedidos set estado = 'cancelado' where id = %s", (pedido_id,))
        texto = "cancelado"
    return f"Listo: pedido {pedido_id} de {actual.cliente} {texto}."


def actualizar_entregado(conexion: psycopg.Connection, pedido_id: str):
    """El pedido queda entregado cuando todas sus mezclas no canceladas ya se entregaron."""
    conexion.execute(
        "update pedidos p set entregado = x.todas, entregado_en = case when x.todas then now() end "
        "from (select bool_and(entregada) filter (where not cancelada) is true as todas from pedido_mezclas "
        "where pedido_id = %s) x where p.id = %s", (pedido_id, pedido_id))


def aplicar_accion_mezcla(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaMezclaAccion(**contenido)
    conexion.execute("select 1 from pedido_mezclas where id = %s for update", (propuesta.mezcla_id,))
    actual = proponer_accion_mezcla(conexion, MezclaAccionEntrada(mezcla_id=propuesta.mezcla_id,
                                                                  accion=propuesta.accion))
    exigir_valida(actual)
    if actual.accion == "entregar":
        conexion.execute("update pedido_mezclas set entregada = true, entregada_en = now() where id = %s",
                         (actual.mezcla_id,))
    else:
        conexion.execute("update pedido_mezclas set cancelada = true, cancelada_en = now() where id = %s",
                         (actual.mezcla_id,))
    actualizar_entregado(conexion, actual.pedido_id)
    hecho = "entregada" if actual.accion == "entregar" else "cancelada"
    return f"Listo: {actual.cantidad} {actual.receta} de {actual.pedido_id} ({actual.cliente}) {hecho}."


def aplicar_receta(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaReceta(**contenido)
    if not propuesta.valida:
        raise PropuestaObsoleta("La receta tenía errores.")
    conexion.execute("lock table recetas in share row exclusive mode")
    if conexion.execute("select 1 from recetas where lower(nombre) = lower(%s)", (propuesta.nombre,)).fetchone():
        raise PropuestaObsoleta(f"Ya existe una receta llamada «{propuesta.nombre}».")
    receta_id = siguiente_id_receta(conexion)
    conexion.execute(
        "insert into recetas (id, nombre, tipo, envase_id, portador_id, diluir, escalable, precio_fijo, activa, origen, "
        "nombre_original) values (%s, %s, 'mezcla', %s, %s, %s, false, %s, true, 'Bot', %s)",
        (receta_id, propuesta.nombre, propuesta.envase_id, propuesta.portador_id, propuesta.diluir,
         propuesta.precio_fijo, propuesta.nombre))
    conexion.cursor().executemany(
        "insert into receta_ingredientes (receta_id, aceite_id, nombre_original, gotas) values (%s, %s, %s, %s)",
        [(receta_id, i.aceite_id, i.aceite, i.gotas) for i in propuesta.ingredientes])
    return f"Listo: receta {propuesta.nombre} guardada ({receta_id}). Ya la puedes usar en /pedido."


def aplicar_ajuste(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaAjuste(**contenido)
    if propuesta.portador_id:
        return aplicar_ajuste_portador(conexion, propuesta, propuesta_id)
    conexion.execute("lock table frascos in share row exclusive mode")
    actual = proponer_ajuste(conexion, AjusteEntrada(frasco=propuesta.frasco_id, ml=propuesta.ml_nuevo,
                                                     vaciar=propuesta.vaciar))
    exigir_valida(actual)
    if actual.reemplazo_id != propuesta.reemplazo_id:
        raise PropuestaObsoleta(CAJAS_CAMBIARON)
    delta = ajuste_ml(actual.ml_actual, actual.ml_nuevo)
    if delta:
        conexion.execute("insert into movimientos (tipo, frasco_id, delta_ml, propuesta_id, nota) "
                         "values ('ajuste', %s, %s, %s, 'Conteo físico por el bot')",
                         (actual.frasco_id, delta, propuesta_id))
    texto = f"Listo: {actual.aceite} ({actual.frasco_id}) quedó en {actual.ml_nuevo:g} ml"
    if actual.vaciar:
        conexion.execute("update frascos set estado = 'vacío', ubicacion = null, posicion = null where id = %s",
                         (actual.frasco_id,))
        texto = f"Listo: {actual.aceite} ({actual.frasco_id}) quedó vacío y fuera de las cajas"
        if actual.reemplazo_id:
            conexion.execute(
                "update frascos set ubicacion = %s, posicion = %s, etiqueta = coalesce(etiqueta, "
                "(select etiqueta from frascos where id = %s), nombre_original) where id = %s",
                (actual.ubicacion, actual.posicion, actual.frasco_id, actual.reemplazo_id))
            texto += f"; {actual.reemplazo_id} pasa de caja5 a {actual.ubicacion}, lugar {actual.posicion}"
    elif actual.estado == "cerrado" and actual.ml_nuevo < (actual.ml_frasco or 0):
        conexion.execute("update frascos set estado = 'abierto' where id = %s", (actual.frasco_id,))
        texto += " (lo marqué como abierto)"
    return texto + f" (antes {actual.ml_actual:g} ml)."


def aplicar_lista_compra(conexion: psycopg.Connection, contenido: dict, propuesta_id: UUID) -> str:
    propuesta = PropuestaListaCompra(**contenido)
    conexion.execute("lock table lista_compras in share row exclusive mode")
    actual = proponer_lista_compra(conexion, ListaCompraEntrada(producto=propuesta.buscado, cantidad=propuesta.cantidad,
                                                                accion=propuesta.accion, nota=propuesta.nota))
    exigir_valida(actual)
    if actual.accion == "comprado":
        conexion.execute("update lista_compras set comprado = true, comprado_en = now() where id = %s",
                         (actual.renglon_id,))
        return f"Listo: taché «{actual.producto}» de tu lista de compras."
    conexion.execute("insert into lista_compras (producto, aceite_id, cantidad, agregado_en, nota) "
                     "values (%s, %s, %s, to_char(now() at time zone 'America/Mexico_City', 'YYYY-MM-DD'), %s)",
                     (actual.producto, actual.aceite_id, actual.cantidad, actual.nota))
    return f"Listo: {actual.cantidad} × {actual.producto} quedó en tu lista de compras (sale en /faltantes)."


def aplicar_ajuste_portador(conexion: psycopg.Connection, propuesta: PropuestaAjuste, propuesta_id: UUID) -> str:
    """Conteo de un relleno. El primero lo deja «contado» aunque la diferencia sea 0."""
    conexion.execute("lock table movimientos in share row exclusive mode")
    actual = conexion.execute("select nombre, ml, contado from existencias_portadores where id = %s",
                              (propuesta.portador_id,)).fetchone()
    delta = ajuste_ml(float(actual["ml"]), propuesta.ml_nuevo)
    if delta or not actual["contado"]:
        conexion.execute("insert into movimientos (tipo, portador_id, delta_ml, propuesta_id, nota) "
                         "values ('ajuste', %s, %s, %s, 'Conteo físico por el bot')",
                         (propuesta.portador_id, delta, propuesta_id))
    antes = f"antes {float(actual['ml']):g} ml" if actual["contado"] else "primer conteo"
    return f"Listo: {actual['nombre']} quedó en {propuesta.ml_nuevo:g} ml ({antes}). Desde ahora se descuenta al hacer mezclas."


APLICAR = {
    "lista_compra": aplicar_lista_compra,
    "ajuste": aplicar_ajuste,
    "receta": aplicar_receta,
    "pedido": aplicar_pedido,
    "pedido_modificar": aplicar_modificar_pedido,
    "venta": aplicar_venta,
    "mezcla_hecha": aplicar_mezcla_hecha,
    "pedido_estado": aplicar_estado_pedido,
    "mezcla_estado": aplicar_accion_mezcla,
    "cliente": aplicar_cliente,
    "envase_se_compra": aplicar_envase,
    "entrada": aplicar_entrada_aceite,
    "entrada_envase": aplicar_entrada_envase,
    "acomodo": aplicar_acomodo,
}


def confirmar_propuesta(conexion: psycopg.Connection, propuesta_id: UUID, chat_id: int) -> ResultadoConfirmacion:
    try:
        with conexion.transaction():
            propuesta = tomar_pendiente(conexion, propuesta_id, chat_id)
            if propuesta is None:
                return ResultadoConfirmacion(aplicada=False,
                                             mensaje="Esta propuesta ya se confirmó, se canceló o no existe.")
            if propuesta["edad"] > VIGENCIA:
                cerrar(conexion, propuesta_id, "expirada")
                return ResultadoConfirmacion(aplicada=False,
                                             mensaje="Pasaron más de 30 minutos: la propuesta expiró. Pídela de nuevo.")
            mensaje = APLICAR[propuesta["tipo"]](conexion, propuesta["contenido"], propuesta_id)
            cerrar(conexion, propuesta_id, "confirmada")
    except PropuestaObsoleta as error:
        with conexion.transaction():
            cerrar(conexion, propuesta_id, "expirada")
        return ResultadoConfirmacion(aplicada=False, mensaje=f"No se aplicó: {error}")
    return ResultadoConfirmacion(aplicada=True, mensaje=mensaje)


def cancelar_propuesta(conexion: psycopg.Connection, propuesta_id: UUID, chat_id: int) -> ResultadoConfirmacion:
    with conexion.transaction():
        if tomar_pendiente(conexion, propuesta_id, chat_id) is None:
            return ResultadoConfirmacion(aplicada=False, mensaje="Esta propuesta ya se había resuelto.")
        cerrar(conexion, propuesta_id, "cancelada")
    return ResultadoConfirmacion(aplicada=False, mensaje="Cancelado: no se cambió nada.")
