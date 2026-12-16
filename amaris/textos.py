"""Cómo se ve en Telegram cada resultado de herramienta (HTML de Telegram)."""
import re
from datetime import date
from html import escape

from pydantic import ValidationError

from amaris.calculos import ml_desde_gotas, nivel_aceite, total_reposicion
from amaris.fechas import fecha_corta
from amaris.modelos import (PartidaCosto, Precaucion, PropuestaModificarPedido, PropuestaListaCompra, PropuestaAjuste, Alcance, Agenda, PedidoDetalle, PropuestaEstadoPedido, PropuestaMezclaAccion, PropuestaMezclaHecha,
                            PropuestaPedido, PropuestaReceta,
                            AceitesParaAfeccion, AceiteStock, ClienteResumen, Cotizacion, Faltante, FrascoRecorrido,
                            PropuestaAcomodo, PropuestaCliente, PropuestaEntradaAceite, PropuestaEntradaEnvase, PrecioProducto, PropuestaEnvase,
                            PropiedadesReceta, RecetaDetalle, RecetasParaAfeccion, SeguridadAceites, UsosAceite)

ICONO_NIVEL = {"ok": "🟢", "bajo": "🟡", "crítico": "🔴"}
AVISO_SIN_ADVERTENCIA = ("Que tus fuentes no tengan advertencia no garantiza que sea seguro: con mascotas, bebés o "
                         "embarazo, consulta a un profesional.")
ICONO_ADVERTENCIA = {"evitar": "⛔", "precaución": "⚠️"}
AVISO_DELICADA = ("⚠️ Es un tema de salud delicado: los aceites acompañan, pero no sustituyen la atención médica.")


def sin_html(texto: str) -> str:
    return re.sub(r"<[^>]+>", "", texto)


def avisos(lista: list[str]) -> list[str]:
    return [f"⚠️ {escape(a)}" for a in lista]


def no_encontrado(buscado: str, sugerencias: list[str], donde: str) -> str:
    texto = f"No encontré «{escape(buscado)}» en {donde}."
    if sugerencias:
        texto += "\n¿Quisiste decir: " + ", ".join(escape(s) for s in sugerencias) + "?"
    return texto


def dinero(valor: float | None) -> str:
    return f"${valor:,.2f}".replace(".00", "") if valor is not None else "sin dato"


def lineas_de_costo(desglose: list[PartidaCosto], ingredientes: list) -> list[str]:
    """Una línea por aceite, relleno, envase y estampas con lo que aporta al costo de una pieza."""
    no_alcanza = {i.aceite for i in ingredientes if not i.alcanza}
    lineas = []
    for p in desglose:
        if p.precio_unitario is None:
            cuenta = "sin precio"
        elif p.tipo in ("aceite", "relleno"):
            unidad = "gotas" if p.tipo == "aceite" else "ml"
            cuenta = f"{p.cantidad:g} {unidad} × {dinero(p.precio_unitario)} = <b>{dinero(p.costo)}</b>"
        else:
            cuenta = f"<b>{dinero(p.costo)}</b>"
        marcas = (" ⚠️" if p.concepto in no_alcanza else "") + (" (ya no se vende)" if p.ya_no_se_vende else "")
        lineas.append(f"• {escape(p.concepto)}: {cuenta}{marcas}")
    return lineas


def texto_stock(stock: AceiteStock) -> str:
    if not stock.encontrado:
        return no_encontrado(stock.buscado, stock.sugerencias, "el catálogo")
    if stock.es_portador:
        if not stock.contado:
            return (f"🫙 <b>{escape(stock.nombre)}</b> (relleno): todavía no lo has contado. Mídelo y regístralo, "
                    f"ej. <code>/ajuste {escape(stock.buscado)} 80</code>; desde ahí se descuenta al hacer mezclas.")
        aviso = f" · aviso con {stock.umbral:g} ml o menos" if stock.umbral is not None else ""
        return (f"{ICONO_NIVEL[stock.nivel]} 🫙 <b>{escape(stock.nombre)}</b> (relleno): {stock.ml_total:g} ml{aviso}\n"
                f"Si lo mediste y es distinto: <code>/ajuste {escape(stock.nombre.split()[-1].lower())} ML</code>")
    if not stock.en_inventario:
        return f"<b>{escape(stock.nombre)}</b> está en el catálogo, pero no tienes frascos registrados."
    lineas = [f"{ICONO_NIVEL[stock.nivel]} <b>{escape(stock.nombre)}</b>: {stock.ml_total:g} ml "
              f"(~{stock.gotas_total} gotas)"]
    for f in stock.frascos:
        donde = f" · {escape(f.ubicacion)}" if f.ubicacion else ""
        lineas.append(f"• {f.id} {f.ml_frasco:g} ml {f.estado}: {f.ml_restantes:g} ml{donde}")
    if not stock.frascos:
        lineas.append("Todos sus frascos están vacíos.")
    return "\n".join(lineas)


def texto_faltantes(faltantes: list[Faltante]) -> str:
    if not faltantes:
        return "🟢 No falta nada."
    aceites = [f for f in faltantes if f.tipo == "aceite"]
    envases = [f for f in faltantes if f.tipo == "envase"]
    deseos = [f for f in faltantes if f.tipo == "wishlist"]
    rellenos = [f for f in faltantes if f.tipo == "portador"]
    lineas = []
    if aceites:
        lineas.append("<b>Aceites</b> (aviso con menos de 3 ml libres)")
        for f in aceites:
            apartado = f", {f.apartado:g} apartados en pedidos" if f.apartado else ""
            costo = f" · reponer {f.reposicion}: {dinero(f.costo_reposicion)}" if f.costo_reposicion else ""
            lineas.append(f"{ICONO_NIVEL[f.nivel]} {escape(f.nombre)}: {f.cantidad:g} ml{apartado}{costo}")
            if f.ya_no_se_vende:
                lineas.append("   ⚠️ doTERRA ya no lo vende (no está en la lista V22)")
            if f.en_recetas:
                lineas.append(f"   Lo usan: {escape(', '.join(f.en_recetas[:6]))}")
    if envases:
        lineas.append("\n<b>Envases</b>" if aceites else "<b>Envases</b>")
        for f in envases:
            apartado = f", {f.apartado:g} apartados" if f.apartado else ""
            costo = f" · {f.reposicion}: {dinero(f.costo_reposicion)}" if f.costo_reposicion else ""
            lineas.append(f"{ICONO_NIVEL[f.nivel]} {escape(f.nombre)} ({f.id}): {f.cantidad:g} de umbral "
                          f"{f.umbral:g}{apartado}{costo}")
    if rellenos:
        lineas.append("\n<b>Rellenos</b>")
        for f in rellenos:
            if f.sin_conteo:
                lineas.append(f"⚪ {escape(f.nombre)}: sin contar (ej. <code>/ajuste {escape(f.nombre.split()[-1].lower())} 80</code>)")
            else:
                costo = f" · {f.reposicion}: {dinero(f.costo_reposicion)}" if f.costo_reposicion else ""
                lineas.append(f"{ICONO_NIVEL[f.nivel]} {escape(f.nombre)}: {f.cantidad:g} ml de umbral "
                              f"{f.umbral:g}{costo}")
    if deseos:
        lineas.append("\n<b>WishList</b>")
        for f in deseos:
            costo = f": {dinero(f.costo_reposicion)}" if f.costo_reposicion else ""
            aviso = " (ya no se vende)" if f.ya_no_se_vende else ""
            lineas.append(f"• {f.cantidad:g} × {escape(f.nombre)}{costo}{aviso}")
    total = total_reposicion([f.costo_reposicion for f in faltantes])
    if total:
        lineas.append(f"\n🛒 <b>Reponer todo: {dinero(total)}</b> (precio distribuidor)")
    return "\n".join(lineas)


def texto_propuesta_ajuste(p: PropuestaAjuste) -> str:
    if p.opciones:
        return f"{escape(p.aceite or p.buscado)} tiene varios frascos. ¿Cuál mediste?"
    if not p.valida:
        return "No se puede ajustar: " + " ".join(escape(e) for e in p.errores)
    if p.portador_id:
        antes = f"En el sistema tiene {p.ml_actual:g} ml." if p.contado else "Es el primer conteo de este relleno."
        return f"📏 ¿Registro que te quedan {p.ml_nuevo:g} ml de <b>{escape(p.aceite)}</b>?\n{antes}"
    lugar = f" · {p.ubicacion}" + (f", lugar {p.posicion}" if p.posicion else "") if p.ubicacion else ""
    if p.vaciar:
        lineas = [f"🗑️ ¿Marco <b>{escape(p.aceite)}</b> ({p.frasco_id}{lugar}) como vacío?",
                  f"Tenía {p.ml_actual:g} ml en el sistema; sale de las cajas."]
        if p.reemplazo_id:
            lineas.append(f"↪️ {p.reemplazo_id} (del mismo aceite) pasa de {p.reemplazo_de} a ese lugar.")
        return "\n".join(lineas)
    return (f"📏 ¿Ajusto <b>{escape(p.aceite)}</b> ({p.frasco_id}{lugar}) a {p.ml_nuevo:g} ml?\n"
            f"En el sistema tiene {p.ml_actual:g} ml.")


def texto_propuesta_envase(p: PropuestaEnvase) -> str:
    if not p.encontrado:
        if p.opciones:
            return (f"Hay varios envases que coinciden con «{escape(p.buscado)}». Dime cuál con su código:\n"
                    + "\n".join(f"• {escape(o)}" for o in p.opciones))
        return f"No encontré el envase «{escape(p.buscado)}». Prueba con su código, por ejemplo P12Pl."
    if p.sin_cambio:
        estado = "ya está marcado para comprarse" if p.se_compra_nuevo else "ya está marcado como que no se compra"
        return f"{escape(p.descripcion)} ({p.envase_id}) {estado}. No hay nada que cambiar."
    if p.se_compra_nuevo:
        return (f"¿Vuelves a comprar <b>{escape(p.descripcion)}</b> ({p.envase_id})?\n"
                "Volverá a salir en faltantes cuando llegue a su umbral.")
    return (f"¿Ya no vas a comprar <b>{escape(p.descripcion)}</b> ({p.envase_id})?\n"
            "Dejará de salir en faltantes. Se conserva su historial.")


def texto_recorridos(recorridos: list[FrascoRecorrido]) -> list[str]:
    cambian = [r for r in recorridos if r.de_ubicacion != r.a_ubicacion]
    lineas = []
    if recorridos:
        lineas.append(f"Se recorren {len(recorridos)} frasco(s) un lugar.")
    lineas += [f"↪️ {escape(r.etiqueta)} pasa de {r.de_ubicacion} a {r.a_ubicacion} (lugar {r.a_posicion})"
               for r in cambian]
    return lineas


def texto_lugar(ubicacion: str, posicion: int | None, anterior: str | None, siguiente: str | None) -> str:
    if posicion is None:
        return ubicacion
    if anterior and siguiente:
        return f"{ubicacion}, lugar {posicion}: entre <b>{escape(anterior)}</b> y <b>{escape(siguiente)}</b>"
    if anterior:
        return f"{ubicacion}, lugar {posicion}: después de <b>{escape(anterior)}</b>"
    return f"{ubicacion}, lugar {posicion}: antes de <b>{escape(siguiente or '')}</b>"


def texto_propuesta_entrada(p: PropuestaEntradaAceite) -> str:
    if not p.encontrado:
        return no_encontrado(p.buscado, p.sugerencias, "el catálogo")
    tam = f"{p.ml_frasco:g} ml" if p.ml_frasco else "¿? ml"
    if p.portador_id:
        return "\n".join([f"📦 ¿Registro la entrada de <b>{len(p.nuevos)} {escape(p.aceite)}</b> de {tam}? "
                           "Va a tus rellenos, no a las cajas."] + avisos(p.advertencias))
    lineas = [f"📦 ¿Registro la entrada de <b>{len(p.nuevos)} {escape(p.aceite)}</b> de {tam}?"]
    for nuevo in p.nuevos:
        if nuevo.posicion is None:
            lineas.append(f"• Va a {nuevo.ubicacion} (repetidos)")
        else:
            lineas.append(f"• 🆕 Aceite nuevo en tus cajas → {texto_lugar(nuevo.ubicacion, nuevo.posicion, p.anterior, p.siguiente)}")
    lineas += texto_recorridos(p.recorridos)
    lineas += avisos(p.advertencias)
    return "\n".join(lineas)


def texto_propuesta_entrada_envase(p: PropuestaEntradaEnvase) -> str:
    if not p.encontrado:
        return f"No encontré el envase «{escape(p.buscado)}». Prueba con su código, por ejemplo R10Ca."
    return (f"📦 ¿Registro la entrada de <b>{p.piezas} {escape(p.descripcion)}</b> ({p.envase_id})?\n"
            f"Tienes {p.cantidad_actual}; quedarías con {p.cantidad_actual + p.piezas}.")


def texto_propuesta_acomodo(p: PropuestaAcomodo) -> str:
    if not p.encontrado:
        return no_encontrado(p.buscado, p.sugerencias, "el catálogo")
    if p.ya_tiene_lugar:
        return f"{escape(p.aceite)} ya tiene su lugar en {p.a_ubicacion}."
    if p.advertencias:
        return f"{escape(p.aceite)}: " + "; ".join(escape(a) for a in p.advertencias)
    lineas = [f"🗂️ ¿Acomodo <b>{escape(p.aceite)}</b> ({p.frasco_id}) de caja5 → "
              f"{texto_lugar(p.a_ubicacion, p.a_posicion, p.anterior, p.siguiente)}?"]
    lineas += texto_recorridos(p.recorridos)
    return "\n".join(lineas)


def texto_propuesta_lista_compra(p: PropuestaListaCompra) -> str:
    if not p.valida:
        return " ".join(escape(e) for e in p.errores)
    if p.accion == "comprado":
        return f"✅ ¿Tacho <b>{escape(p.producto)}</b> de tu lista de compras?"
    precio = f" · {dinero(p.precio)} a precio distribuidor" if p.precio else ""
    nota = f"\nNota: {escape(p.nota)}" if p.nota else ""
    return f"📝 ¿Apunto <b>{p.cantidad} × {escape(p.producto)}</b> en tu lista de compras?{precio}{nota}"


def texto_propuesta_cliente(p: PropuestaCliente) -> str:
    lineas = [f"👤 ¿Registro a <b>{escape(p.nombre)}</b> como cliente?"]
    if p.notas:
        lineas.append(f"Notas: {escape(p.notas)}")
    if p.parecidos:
        lineas.append("⚠️ Ya tienes clientes con nombre parecido: " + ", ".join(escape(n) for n in p.parecidos)
                      + ". Revisa que no sea la misma persona.")
    return "\n".join(lineas)


def texto_clientes(clientes: list[ClienteResumen]) -> str:
    if not clientes:
        return "Todavía no tienes clientes registrados."
    lineas = ["👥 <b>Clientes</b>"]
    for c in clientes:
        if c.compras:
            detalle = ", ".join(p for p in (f"{c.ventas_excel} del Excel" if c.ventas_excel else None,
                                            f"{c.pedidos} pedido(s)" if c.pedidos else None) if p)
            compras = f"{c.compras} compra(s) ({detalle}), la última el {c.ultima_compra}"
        else:
            compras = "sin compras"
        debe = f" · 💵 debe {dinero(c.por_cobrar)}" if c.por_cobrar else ""
        inactivo = " · inactivo" if not c.activo else ""
        lineas.append(f"• {escape(c.nombre)} ({c.id}) — {compras}{debe}{inactivo}")
        if c.notas:
            lineas.append(f"  <i>{escape(c.notas)}</i>")
    return "\n".join(lineas)


def texto_propuesta_pedido(p: PropuestaPedido, referencia: date) -> str:
    if not p.valida:
        return "No pude armar el pedido:\n" + "\n".join(f"• {escape(e)}" for e in p.errores)
    if p.vendido:
        if p.total == 0:
            pago = "🎁 regalo, no queda por cobrar"
        elif p.metodo_pago:
            pago = f"💵 pagado ({p.metodo_pago})"
        else:
            pago = "💵 queda por cobrar"
        lineas = [f"🛍️ ¿Registro la venta a <b>{escape(p.cliente)}</b>? Entregada hoy · {pago}"]
    else:
        estado = "⏳ por confirmar" if p.por_confirmar else "✅ confirmado"
        lineas = [f"🧾 ¿Registro el pedido de <b>{escape(p.cliente)}</b>? ({estado})",
                  f"Entrega: {fecha_corta(p.fecha_entrega, referencia)}"]
        if p.total == 0:
            lineas.append("🎁 Es un regalo: no queda por cobrar.")
    if p.cliente_nuevo:
        lineas.append(f"👤 {escape(p.cliente)} no está en tus clientes: al confirmar se registra como cliente nuevo.")
        if p.clientes_parecidos:
            lineas.append("⚠️ ¿O es " + " o ".join(escape(n) for n in p.clientes_parecidos)
                          + "? Si es así, cancela y vuelve a pedirlo con su nombre.")
    origen ={"fijo": "precio fijo", "sugerido": "precio sugerido", "pedido": "precio que pusiste"}
    for m in p.mezclas:
        lineas.append(f"• {m.cantidad} × {escape(m.receta)} a {dinero(m.precio_unitario)} ({origen[m.precio_origen]})"
                      f" = {dinero(m.subtotal)}")
    lineas.append(f"<b>Total: {dinero(p.total)}</b>")
    if p.vendido and p.consumo:
        lineas.append("Se descuenta: " + ", ".join(
            f"{escape(c.nombre)} {c.cantidad:g} ml" if c.unidad == "ml" else f"{escape(c.nombre)} × {c.cantidad:g}"
            for c in p.consumo))
    if p.nota:
        lineas.append(f"Nota: {escape(p.nota)}")
    lineas += avisos(p.advertencias)
    return "\n".join(lineas)


def texto_agenda(a: Agenda, referencia: date) -> str:
    if not (a.por_hacer or a.por_confirmar or a.por_entregar or a.por_cobrar):
        return "🟢 No tienes pedidos pendientes."
    lineas = []
    if a.por_hacer:
        lineas.append("🧪 <b>Mezclas por hacer</b>")
        for m in a.por_hacer:
            lineas.append(f"• {fecha_corta(m.fecha_entrega, referencia)} · {m.cantidad} × {escape(m.receta)} "
                          f"para {escape(m.cliente)} ({m.pedido_id})")
    if a.por_entregar:
        lineas.append("\n📦 <b>Por entregar</b>")
        for p in a.por_entregar:
            if p.mezclas_hechas == p.mezclas:
                listo = "todo listo para entregar"
            else:
                listo = f"{p.mezclas_hechas}/{p.mezclas} mezclas hechas"
            if p.mezclas_entregadas:
                listo += f", {p.mezclas_entregadas} ya entregada(s)"
            lineas.append(f"• {fecha_corta(p.fecha_entrega, referencia)} · {escape(p.cliente)} ({p.id}) — {listo}")
    if a.por_cobrar:
        lineas.append("\n💵 <b>Por cobrar</b>")
        lineas += [f"• {escape(p.cliente)} ({p.id}): {dinero(p.total)}" for p in a.por_cobrar]
    if a.por_confirmar:
        lineas.append("\n⏳ <b>Por confirmar</b>")
        lineas += [f"• {escape(p.cliente)} ({p.id}): {dinero(p.total)}, entrega {fecha_corta(p.fecha_entrega, referencia)}"
                   for p in a.por_confirmar]
    return "\n".join(lineas).lstrip()


def texto_detalle_pedido(p: PedidoDetalle, referencia: date) -> str:
    if not p.encontrado:
        return f"No encontré el pedido {escape(p.id)}. Mira /pedidos."
    estado = {"por_confirmar": "⏳ por confirmar", "confirmado": "✅ confirmado", "cancelado": "🗑️ cancelado"}[p.estado]
    pago = f"💵 pagado ({p.metodo_pago})" if p.pagado else "💵 sin pagar"
    entrega = "📦 entregado" if p.entregado else f"📦 entrega {fecha_corta(p.fecha_entrega, referencia)}"
    lineas = [f"🧾 <b>Pedido {p.id}</b> · {escape(p.cliente)}", f"{estado} · {pago} · {entrega}"]
    for m in p.mezclas:
        if m.cancelada:
            marca = "🗑️ cancelada"
        elif m.entregada:
            marca = "📦 entregada"
        elif m.hecha:
            marca = "✅ hecha, por entregar"
        else:
            marca = "🧪 por hacer"
        texto = f"• {m.cantidad} × {escape(m.receta)} — {dinero(m.subtotal)} · {marca}"
        lineas.append(f"<s>{texto}</s>" if m.cancelada else texto)
    lineas.append(f"<b>Total: {dinero(p.total)}</b>")
    if p.nota:
        lineas.append(f"Nota: {escape(p.nota)}")
    return "\n".join(lineas)


def texto_propuesta_accion_mezcla(p: PropuestaMezclaAccion) -> str:
    if not p.valida:
        return f"{escape(p.receta or 'Mezcla')}: " + " ".join(escape(e) for e in p.errores)
    if p.accion == "cancelar":
        return (f"🗑️ ¿Cancelo <b>{p.cantidad} × {escape(p.receta)}</b> del pedido {p.pedido_id} ({escape(p.cliente)})?\n"
                "El resto del pedido sigue igual y el total se ajusta.")
    return f"📦 {p.cantidad} × {escape(p.receta)} de {p.pedido_id} ({escape(p.cliente)}) entregada."


def texto_propuesta_mezcla_hecha(p: PropuestaMezclaHecha) -> str:
    if not p.valida:
        return f"No se puede marcar {escape(p.receta or '')} como hecha:\n" + "\n".join(f"• {escape(e)}"
                                                                                         for e in p.errores)
    lineas = [f"🧪 ¿Ya hiciste <b>{p.cantidad} × {escape(p.receta)}</b> para {escape(p.cliente)} ({p.pedido_id})?",
              "Se descuenta:"]
    for t in p.tomas:
        abrir = " (se abre)" if t.abrir else ""
        lineas.append(f"• {escape(t.aceite)}: {t.ml:g} ml de {t.frasco_id}{abrir}"
                      + (f" · {escape(t.ubicacion)}" if t.ubicacion else ""))
    lineas.append(f"• Envase {p.envase_id}: {p.envase_piezas} pieza(s)")
    if p.relleno_ml:
        cuenta = "" if p.portador_contado else " (aún no lo has contado: no se descuenta)"
        lineas.append(f"• Relleno: {p.relleno_ml:g} ml de {escape(p.portador)}{cuenta}")
    lineas += avisos(p.advertencias)
    return "\n".join(lineas)


def texto_propuesta_estado(p: PropuestaEstadoPedido) -> str:
    if not p.valida:
        return f"Pedido {p.pedido_id}: " + " ".join(escape(e) for e in p.errores)
    accion = {"confirmar": "confirmó", "pagado": f"pagó ({p.metodo_pago})", "entregado": "ya se entregó",
              "cancelar": "¿lo cancelo completo? Las mezclas que no se han hecho quedan canceladas"}[p.accion]
    return f"Pedido {p.pedido_id} de {escape(p.cliente)}: {accion}."


def texto_cotizacion(c: Cotizacion) -> str:
    if not c.valida:
        if c.no_encontrados:
            return "No encontré en el catálogo: " + ", ".join(f"«{escape(n)}»" for n in c.no_encontrados)
        if c.envase_opciones:
            return ("¿En cuál envase? Tienes estos:\n" + "\n".join(f"• {escape(o)}" for o in c.envase_opciones)
                    + "\nDímelo con el tamaño o el código, ej. «vial 2 ml» o «V2Ca».")
        return "\n".join(escape(a) for a in c.advertencias)
    base = f" + relleno de {escape(c.portador)}" if c.portador else " · puro"
    if c.presentacion:
        aceite = c.ingredientes[0].aceite
        titulo = f"💧 <b>{'Vial' if c.presentacion == 'vial' else 'Touch'} de {escape(aceite)}</b>"
    else:
        titulo = "🧮 <b>Cotización</b>"
    lineas = [f"{titulo} · {escape(c.envase)}{base}"]
    if c.desglose:
        lineas += lineas_de_costo(c.desglose, c.ingredientes)
    else:
        lineas += [f"• {escape(i.aceite)}: {i.gotas:g} gotas{'' if i.alcanza else ' ⚠️'}" for i in c.ingredientes]
    dilucion = f" ({c.porcentaje_dilucion:g}% de aceite esencial)" if c.porcentaje_dilucion is not None else ""
    lineas.append(f"Total: {c.total_gotas:g} gotas{dilucion}")
    if c.costo is not None:
        lineas.append(f"Costo: {dinero(c.costo)} · <b>precio sugerido: {dinero(c.precio_sugerido)}</b>")
    if c.precio_fijo is not None:
        lineas.append(f"<b>Precio fijo: {dinero(c.precio_fijo)}</b>")
    lineas.append("🟢 Te alcanza para hacerla." if c.alcanza else "🔴 No te alcanza para hacerla.")
    lineas += avisos(c.advertencias)
    if c.presentacion:
        aceite = c.ingredientes[0].aceite
        pedido = f"{aceite} vial {ml_desde_gotas(c.total_gotas):g} ml" if c.presentacion == "vial" else f"{aceite} touch"
        lineas.append(f"\n🧾 Para venderlo: <code>/pedido CLIENTA: {escape(pedido)}</code>")
        return "\n".join(lineas)
    receta = ", ".join(f"{i.aceite} {i.gotas:g}" for i in c.ingredientes)
    lineas.append(f"\n💾 Para guardarla como receta copia y ponle nombre:\n"
                  f"<code>/nuevareceta NOMBRE: {escape(receta)} en {c.envase_id}</code>")
    return "\n".join(lineas)


def texto_propuesta_receta(p: PropuestaReceta) -> str:
    if not p.valida:
        return f"No pude armar la receta «{escape(p.nombre)}»:\n" + "\n".join(f"• {escape(e)}" for e in p.errores)
    rellenos = {"AFC": "coco fraccionado", "RICINO": "ricino"}
    base = f" + relleno de {rellenos.get(p.portador_id, p.portador_id)}" if p.portador_id else " · puro"
    lineas = [f"💾 ¿Guardo la receta <b>{escape(p.nombre)}</b>?", f"{escape(p.envase)}{base}"]
    lineas += [f"• {escape(i.aceite)}: {i.gotas:g} gotas" for i in p.ingredientes]
    dilucion = f" ({p.porcentaje_dilucion:g}% de aceite esencial)" if p.porcentaje_dilucion is not None else ""
    lineas.append(f"Total: {p.total_gotas:g} gotas{dilucion}")
    if p.costo is not None:
        lineas.append(f"Costo: {dinero(p.costo)} · precio sugerido: {dinero(p.precio_sugerido)}")
    if p.precio_fijo is not None:
        lineas.append(f"Precio fijo: {dinero(p.precio_fijo)}")
    lineas += avisos(p.advertencias)
    return "\n".join(lineas)


def texto_precio(p: PrecioProducto) -> str:
    if not p.encontrado:
        return no_encontrado(p.buscado, p.sugerencias, "el catálogo")
    contenido = f" ({p.contenido:g} {escape(p.unidad or '')})" if p.contenido else ""
    lineas = [f"💲 <b>{escape(p.nombre)}</b>{contenido}",
              f"• Con membresía (distribuidor): {dinero(p.precio_membresia)}",
              f"• Sin membresía (público): {dinero(p.precio_sin_membresia)}",
              f"• PV: {p.pv:g}" if p.pv is not None else "• PV: sin dato"]
    if p.costo_por_gota:
        lineas.append(f"• Costo por gota: {dinero(p.costo_por_gota)}")
    if not p.vigente:
        lineas.append("⚠️ Ya no está en la lista V22: el precio es de la lista anterior.")
    if p.otras_presentaciones:
        lineas.append("También hay: " + ", ".join(escape(o) for o in p.otras_presentaciones))
    return "\n".join(lineas)


def texto_receta(r: RecetaDetalle) -> str:
    if not r.encontrada:
        return no_encontrado(r.buscado, r.sugerencias, "tus recetas")
    base = f" + {escape(r.portador)}" if r.portador else (" · puro" if r.diluir is False else "")
    lineas = [f"🧪 <b>{escape(r.nombre)}</b> · {escape(r.envase or '')}{base}"]
    if r.desglose:
        lineas += lineas_de_costo(r.desglose, r.ingredientes)
    else:
        lineas += [f"• {escape(i.aceite)}: {i.gotas:g} gotas{'' if i.alcanza else ' ⚠️'}" for i in r.ingredientes]
    lineas.append(f"Total: {r.total_gotas:g} gotas" + (" (se puede escalar)" if r.escalable else ""))
    if r.costo is not None:
        lineas.append(f"Costo: <b>{dinero(r.costo)}</b> · precio sugerido: {dinero(r.precio_sugerido)}")
    if r.precio_fijo is not None:
        lineas.append(f"Precio fijo: {dinero(r.precio_fijo)}")
    if r.alcanza_para_una:
        lineas.append(f"🟢 Te alcanza: salen hasta {r.maximo} sin tocar lo apartado en pedidos.")
    else:
        lineas.append("🔴 No te alcanza para hacer una.")
    lineas += avisos(r.advertencias)
    return "\n".join(lineas)


def texto_alcance(a: Alcance) -> str:
    if not a.encontrada:
        return no_encontrado(a.buscado, a.sugerencias, "tus recetas")
    lineas = [f"🧮 <b>{a.cantidad} × {escape(a.receta)}</b> · {escape(a.envase or '')}"]
    for i in a.insumos:
        apartadas = f", {i.apartadas:g} apartadas en pedidos" if i.apartadas else ""
        if i.alcanza:
            lineas.append(f"✔️ {escape(i.nombre)}: {i.necesitas:g} de {i.tienes:g} {i.unidad}{apartadas}")
        else:
            lineas.append(f"❌ {escape(i.nombre)}: necesitas {i.necesitas:g}, tienes {i.tienes:g} {i.unidad}"
                          f"{apartadas} → faltan {i.faltan:g}")
    if a.relleno_ml:
        if a.portador_sin_contar:
            lineas.append(f"• Relleno: {a.relleno_ml:g} ml de {escape(a.portador)} (aún no lo has contado: /ajuste)")
    if a.alcanza:
        lineas.append(f"🟢 Sí te alcanza. Con lo que tienes salen hasta {a.maximo}.")
    elif a.maximo:
        lineas.append(f"🔴 No te alcanza para {a.cantidad}; con lo que tienes salen {a.maximo}.")
    else:
        lineas.append("🔴 No te alcanza ni para una.")
    return "\n".join(lineas)


MOTIVOS_VALIDACION = {
    "less_than_equal": "máximo {le}", "less_than": "menos de {lt}", "greater_than_equal": "mínimo {ge}",
    "greater_than": "más de {gt}", "string_too_long": "muy largo (máximo {max_length} letras)",
    "string_too_short": "muy corto", "too_long": "máximo {max_length}", "too_short": "falta al menos uno",
    "missing": "falta", "int_parsing": "debe ser un número entero", "float_parsing": "debe ser un número",
}


def texto_error_validacion(error: ValidationError) -> str:
    """Errores de Pydantic en palabras de Pau: «cantidad: máximo 1000»."""
    partes = []
    for e in error.errors():
        campo = " → ".join(str(p) for p in e["loc"] if not isinstance(p, int)) or "dato"
        motivo = MOTIVOS_VALIDACION.get(e["type"], "no es válido").format(**(e.get("ctx") or {}))
        partes.append(f"• {escape(campo)}: {escape(motivo)}")
    return "No pude con algún dato:\n" + "\n".join(partes)


def texto_usos(u: UsosAceite) -> str:
    if not u.encontrado:
        return no_encontrado(u.buscado, u.sugerencias, "el recetario")
    lineas = [f"🌿 <b>{escape(u.nombre)}</b>"]
    if u.afecciones:
        lineas.append("Se recomienda para (entre paréntesis, cuántas fuentes):")
        lineas += [f"• {escape(a.afeccion)} ({a.fuentes}){' ⚠️' if a.delicada else ''}" for a in u.afecciones]
    else:
        lineas.append("El recetario no tiene usos registrados para este aceite.")
    if u.dilucion_topica and u.dilucion_topica != "sin dato":
        lineas.append(f"Dilución tópica: {escape(u.dilucion_topica)}")
    if u.fotosensible:
        lineas.append(f"☀️ Fotosensible: {escape(u.fotosensible)}")
    if u.precauciones:
        lineas.append("<b>Precauciones</b>")
        lineas += [f"• {escape(p.nivel)} en {escape(p.grupo)} ({escape(p.fuente)})" for p in u.precauciones]
    lineas.append(f"Tienes {u.ml_en_inventario:g} ml." if u.ml_en_inventario else "No lo tienes en inventario.")
    return "\n".join(lineas)


def texto_aceites_para(a: AceitesParaAfeccion) -> str:
    if not a.encontrada:
        return no_encontrado(a.buscado, a.sugerencias, "las afecciones del recetario")
    para = f" en {escape(a.poblacion)}" if a.poblacion else ""
    lineas = [f"🌿 <b>Aceites para {escape(a.afeccion)}</b>{para} (fuentes que lo recomiendan)"]
    for ac in a.aceites:
        tienes = f" · tienes {ac.ml_en_inventario:g} ml" if ac.ml_en_inventario else ""
        icono = ICONO_NIVEL[nivel_aceite(ac.ml_en_inventario)] if ac.ml_en_inventario else "⚪"
        lineas.append(f"{icono} {escape(ac.nombre)} ({ac.fuentes}){tienes}")
        lineas += [f"    {linea_advertencia(adv)}" for adv in ac.advertencias]
    if a.poblacion:
        sin = [ac.nombre for ac in a.aceites if not ac.advertencias]
        if sin:
            lineas.append(f"\n✅ Sin advertencias{para} en tus fuentes: " + ", ".join(escape(n) for n in sin))
        lineas.append(AVISO_SIN_ADVERTENCIA)
    if a.recetas_amaris:
        lineas.append("Tus recetas para esto: " + ", ".join(escape(n) for n in a.recetas_amaris))
    if a.delicada:
        lineas.append(AVISO_DELICADA)
    return "\n".join(lineas)


def texto_recetas_para(r: RecetasParaAfeccion) -> str:
    if not r.encontrada:
        return no_encontrado(r.buscado, r.sugerencias, "las afecciones del recetario")
    if not r.recetas:
        return f"No hay recetas para {escape(r.afeccion)} en el recetario."
    lineas = [f"📖 <b>Recetas para {escape(r.afeccion)}</b> ({len(r.recetas)} de {r.total})"]
    for receta in r.recetas:
        detalles = [d for d in (receta.forma, receta.envase, receta.poblacion) if d]
        lineas.append(f"\n{'🟢' if receta.puedes_hacerla else '⚪'} <b>{escape(receta.nombre)}</b> · "
                      f"{escape(', '.join(detalles))}")
        lineas.append("  " + "; ".join(escape(i) for i in receta.ingredientes))
        pagina = f", p. {escape(receta.pagina)}" if receta.pagina else ""
        lineas.append(f"  <i>{escape(receta.fuente)}{pagina}</i>")
        lineas += [f"  ⚠️ {escape(a)}" for a in receta.alertas]
    lineas.append("\n🟢 = tienes todos los aceites")
    if r.delicada:
        lineas.append(AVISO_DELICADA)
    return "\n".join(lineas)


def texto_propiedades_receta(p: PropiedadesReceta) -> str:
    if not p.encontrada:
        return no_encontrado(p.buscado, p.sugerencias, "tus recetas")
    lineas = [f"🌿 <b>{escape(p.nombre)}</b>: qué aporta cada aceite",
              "<i>Según el recetario; entre paréntesis, cuántas fuentes lo recomiendan.</i>"]
    for a in p.aceites:
        lineas.append(f"\n<b>{escape(a.aceite)}</b> · {a.gotas:g} gotas")
        if a.afecciones:
            lineas.append("  " + ", ".join(f"{escape(m.afeccion)} ({m.fuentes}){' ⚠️' if m.delicada else ''}"
                                           for m in a.afecciones))
        else:
            lineas.append("  El recetario no tiene usos registrados para este aceite.")
        if a.precauciones:
            lineas.append("  ⚠️ " + "; ".join(f"{escape(c.nivel)} en {escape(c.grupo)}" for c in a.precauciones))
        if a.fotosensible:
            lineas.append(f"  ☀️ Fotosensible: {escape(a.fotosensible)}")
    if p.comunes:
        lineas.append("\n🤝 <b>Lo que refuerzan varios aceites juntos</b>")
        lineas += [f"• {escape(c.afeccion)}: {', '.join(escape(n) for n in c.aceites)}" for c in p.comunes]
    if p.delicada:
        lineas.append(AVISO_DELICADA)
    return "\n".join(lineas)


def linea_advertencia(p: Precaucion) -> str:
    razon = f": {escape(p.razon)}" if p.razon else ""
    return f"{ICONO_ADVERTENCIA.get(p.nivel, '⚠️')} {escape(p.nivel)} en {escape(p.grupo)}{razon}"


def texto_seguridad(s: SeguridadAceites) -> str:
    para = f" en {escape(s.grupo)}" if s.grupo and s.grupo != "sol" else ""
    if s.lista_del_grupo and s.grupo == "sol":
        lineas = ["☀️ <b>Aceites fotosensibles</b>: después de ponerlos en la piel, no te expongas al sol"]
        for a in s.aceites:
            tienes = " · lo tienes" if a.ml_en_inventario else ""
            lineas.append(f"• {escape(a.aceite)}: {escape(a.fotosensible or '')}{tienes}")
        return "\n".join(lineas)
    if s.lista_del_grupo:
        if not s.aceites:
            return f"Tus fuentes no tienen advertencias{para}."
        lineas = [f"🛡️ <b>Aceites que hay que cuidar{para}</b> según tus fuentes"]
        for a in s.aceites:
            tienes = " · lo tienes" if a.ml_en_inventario else ""
            lineas.append(f"\n<b>{escape(a.aceite)}</b>{tienes}")
            lineas += [f"  {linea_advertencia(adv)}" for adv in a.advertencias]
        lineas.append("\nSi un aceite no está aquí, no quiere decir que sea seguro.")
        return "\n".join(lineas)

    titulo = "si mancha o quema con el sol" if s.grupo == "sol" else (f"seguridad{para}" if para else "advertencias")
    lineas = [f"🛡️ <b>{titulo.capitalize()}</b>"]
    for a in s.aceites:
        lineas.append(f"\n<b>{escape(a.aceite)}</b>")
        if s.grupo == "sol":
            lineas.append(f"  ☀️ Fotosensible: {escape(a.fotosensible)}" if a.fotosensible
                          else "  🟢 No aparece como fotosensible.")
            continue
        if a.advertencias:
            lineas += [f"  {linea_advertencia(adv)}" for adv in a.advertencias]
        else:
            lineas.append(f"  🟢 Sin advertencias{para} en tus fuentes.")
        if a.fotosensible:
            lineas.append(f"  ☀️ Fotosensible: {escape(a.fotosensible)}")
        if not s.grupo and a.dilucion_topica and a.dilucion_topica != "sin dato":
            lineas.append(f"  Dilución tópica: {escape(a.dilucion_topica)}")
    if s.no_encontrados:
        lineas.append("\nNo encontré: " + ", ".join(f"«{escape(n)}»" for n in s.no_encontrados))
    if s.grupo != "sol":
        lineas.append("\n" + AVISO_SIN_ADVERTENCIA)
    return "\n".join(lineas)


def texto_propuesta_modificar(p: PropuestaModificarPedido, referencia: date) -> str:
    if not p.valida:
        pedido = f" {escape(p.pedido_id)}" if p.pedido_id else ""
        return f"No pude modificar el pedido{pedido}:\n" + "\n".join(f"• {escape(e)}" for e in p.errores)
    lineas = [f"✏️ ¿Modifico el pedido <b>{escape(p.pedido_id)}</b> de <b>{escape(p.cliente)}</b>?"]
    if p.quitar_ids or p.nuevas:
        lineas.append("Antes: " + ("; ".join(escape(a) for a in p.antes) or "sin mezclas"))
        lineas.append("Queda:")
        lineas += [f"• {escape(h)} (ya hecha)" for h in p.hechas]
        if not p.quitar_ids:
            lineas += [f"• {escape(a)}" for a in p.antes if a not in p.hechas]
        lineas += [f"• {m.cantidad} × {escape(m.receta)} a {dinero(m.precio_unitario)} = {dinero(m.subtotal)}"
                   for m in p.nuevas]
    if p.cambia_fecha:
        lineas.append(f"Entrega: {fecha_corta(p.fecha_antes, referencia)} → <b>{fecha_corta(p.fecha_entrega, referencia)}</b>")
    if p.cambia_nota:
        lineas.append(f"Nota: {escape(p.nota) if p.nota else 'sin nota'}")
    if p.total != p.total_antes:
        lineas.append(f"<b>Total: {dinero(p.total_antes)} → {dinero(p.total)}</b>")
    else:
        lineas.append(f"Total: {dinero(p.total)} (igual)")
    lineas += avisos(p.advertencias)
    return "\n".join(lineas)
