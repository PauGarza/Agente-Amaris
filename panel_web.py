"""Panel web de Amaris Pociones: ver el inventario, lo que falta, los pedidos, el dinero y los buscadores.

Es solo lectura: entra con la conexión que Postgres no deja escribir. Para cambiar algo se usa el bot.

Local:   uv run streamlit run panel_web.py
Nube:    uv run modal deploy modal_app.py  (función `panel`)

Pide la contraseña de PANEL_CLAVE (en .env o en el secreto de Modal).

Diseño de cada vista (ver BITACORA, 1 dic):
- Primero el resumen, luego filtrar, al final el detalle (Shneiderman): indicadores arriba, filtros junto a la tabla,
  la ficha solo cuando se elige algo.
- Pirámide invertida: lo que pide acción va primero (pestaña «Hoy», lo crítico arriba en cada tabla).
- Color solo para las excepciones (Few): rojo = problema, amarillo = pendiente; lo demás, neutro.
"""
import hmac
import os
from datetime import date, datetime

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from amaris import panel
from amaris.config import RAIZ
from amaris.db import conectar_lectura
from amaris.calculos import cotizacion_piezas
from amaris.herramientas import (aceites_para_afeccion, buscar_aceite, buscar_receta, consultar_faltantes,
                                 consultar_precio, cotizar_mezcla, existencias_portadores, recetas_para_afeccion,
                                 revisar_alcance,
                                 texto_no_alcanza, usos_aceite)
from amaris.modelos import (AfeccionEntrada, BuscarAceiteEntrada, BuscarRecetaEntrada, ConsultarPrecioEntrada,
                            CotizarEntrada, IngredienteCotizar, UsosAceiteEntrada)
from amaris.normalizar import clave
from amaris.pedidos import agenda

st.set_page_config(page_title="Amaris Pociones", page_icon="🌿", layout="wide")
load_dotenv(RAIZ / ".env")

MINUTOS_CACHE = 5
POBLACIONES = ["adultos", "niños", "bebés", "embarazo", "lactancia", "mascotas"]

CONSULTAS = {
    "aceites": panel.inventario_aceites,
    "frascos": panel.inventario_frascos,
    "envases": panel.inventario_envases,
    "rellenos": panel.inventario_rellenos,
    "existencias_rellenos": existencias_portadores,
    "faltantes": consultar_faltantes,
    "pedidos": panel.pedidos_activos,
    "agenda": agenda,
    "dinero": panel.movimientos_dinero,
    "especie": panel.especie,
    "lista_recetas": panel.nombres_recetas,
    "lista_afecciones": panel.nombres_afecciones,
    "lista_aceites": panel.nombres_aceites,
    "receta": lambda c, nombre: buscar_receta(c, BuscarRecetaEntrada(nombre=nombre)),
    "stock": lambda c, nombre: buscar_aceite(c, BuscarAceiteEntrada(nombre=nombre)),
    "precio": lambda c, nombre: consultar_precio(c, ConsultarPrecioEntrada(producto=nombre)),
    "usos": lambda c, nombre: usos_aceite(c, UsosAceiteEntrada(aceite=nombre)),
    "recetas_con_aceite": panel.recetas_con_aceite,
    "aceites_afeccion": lambda c, nombre, poblacion: aceites_para_afeccion(
        c, AfeccionEntrada(afeccion=nombre, poblacion=poblacion, limite=15)),
    "recetas_afeccion": lambda c, nombre, poblacion: recetas_para_afeccion(
        c, AfeccionEntrada(afeccion=nombre, poblacion=poblacion, limite=15)),
    "alcance": revisar_alcance,
    "receta_recetario": panel.receta_del_recetario,
    "envases_cotizar": panel.lista_envases,
    "precios_aceite": panel.precios_de_aceite,
    "cotizar": lambda c, lineas, envase: cotizar_mezcla(c, CotizarEntrada(
        ingredientes=[IngredienteCotizar(aceite=aceite, gotas=gotas) for aceite, gotas in lineas], envase=envase)),
}


@st.cache_data(ttl=MINUTOS_CACHE * 60, show_spinner="Consultando…")
def leer(consulta: str, *argumentos):
    with conectar_lectura(os.environ["DATABASE_URL"]) as conexion:
        return CONSULTAS[consulta](conexion, *argumentos)


@st.cache_data(ttl=MINUTOS_CACHE * 60)
def hora_de_carga() -> datetime:
    return datetime.now(panel.ZoneInfo(panel.ZONA))


# ---------- Tablas y colores ----------

# Derivados de la paleta de la marca (rosa viejo #A57980 y beige #C7BA99): se usan solo en las excepciones.
ROJO = "background-color: #F3E0E2; color: #6E3540"
ROJO_FUERTE = "background-color: #DDB0B6; color: #4F1F29; font-weight: 600"
AMARILLO = "background-color: #EFE9DA; color: #5C5236"

COLORES = {
    "Nivel": {"bajo": ROJO, "crítico": ROJO_FUERTE},
    "Se vende": {"ya no": ROJO},
    "Alcanza": {"❌": ROJO, "sin contar": AMARILLO},
    "Alerta": {"atrasado": ROJO_FUERTE, "entrega hoy": AMARILLO},
    "Contado": {"falta contar": AMARILLO},
    "Estado": {"por confirmar": AMARILLO},
    "Nivel de precaución": {"evitar": ROJO, "precaución": AMARILLO},
}
COLUMNAS_DE_PESOS = {"Valor", "Total", "Monto", "Costo", "Precio fijo", "Distribuidor", "Público", "Por ml",
                     "Por gota"}
ORDEN_NIVEL = {"crítico": 0, "bajo": 1}


def color_de_celda(columna: str):
    reglas = COLORES[columna]

    def color(valor) -> str:
        return reglas.get(valor, "")
    return color


def color_de_aviso(valor) -> str:
    return ROJO if isinstance(valor, str) and valor else ""


def formato_de_pesos(valor) -> str:
    return f"${valor:,.2f}" if isinstance(valor, (int, float)) else ""


def formato_de_celda(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float):
        return f"{valor:,.2f}".rstrip("0").rstrip(".")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    return str(valor)


def tabla(filas: list[dict], total: int | None = None, clave_tabla: str | None = None, alto: int | None = None):
    """Tabla con colores en las excepciones. Con `clave_tabla` se puede elegir un renglón (con su casilla o dando
    clic en cualquier celda, como el nombre de la receta); regresa su índice."""
    if total is not None:
        st.caption(f"Mostrando {len(filas)} de {total}")
    if not filas:
        st.info("No hay nada que mostrar con estos filtros.")
        return None
    datos = pd.DataFrame(filas).astype(object)
    datos = datos.where(datos.notna(), "")
    estilo = datos.style.format(formato_de_celda)
    for columna in datos.columns:
        if columna in COLUMNAS_DE_PESOS:
            estilo = estilo.format(formato_de_pesos, subset=[columna])
        if columna in COLORES:
            estilo = estilo.map(color_de_celda(columna), subset=[columna])
        elif columna == "Avisos":
            estilo = estilo.map(color_de_aviso, subset=[columna])
    opciones = {"hide_index": True, "width": "stretch"}
    if alto:
        opciones["height"] = alto
    if clave_tabla:
        evento = st.dataframe(estilo, key=clave_tabla, on_select="rerun",
                              selection_mode=["single-row", "single-cell"], **opciones)
        renglones = evento.selection.rows or [renglon for renglon, _ in evento.selection.cells]
        return renglones[0] if renglones else None
    st.dataframe(estilo, **opciones)
    return None


def filtrar(filas: list[dict], texto: str, *campos: str) -> list[dict]:
    buscado = clave(texto)
    if not buscado:
        return filas
    return [f for f in filas if any(buscado in clave(str(f.get(c) or "")) for c in campos)]


def por_urgencia(filas: list[dict], campo: str = "Nivel") -> list[dict]:
    return sorted(filas, key=lambda f: ORDEN_NIVEL.get(f.get(campo), 9))


def pesos(valor: float | None) -> str:
    return "—" if valor is None else f"${valor:,.2f}"


def columnas_en_orden(filas: list[dict], orden: list[str]) -> list[dict]:
    return [{c: f[c] for c in orden if c in f} for f in filas]


# ---------- Acceso ----------


def pedir_clave() -> bool:
    correcta = os.environ.get("PANEL_CLAVE")
    if not correcta:
        st.error("Falta PANEL_CLAVE en .env o en el secreto de Modal.")
        return False
    if st.session_state.get("dentro"):
        return True
    _, centro, _ = st.columns([1, 1, 1])
    with centro:
        st.title("🌿 Amaris Pociones")
        escrita = st.text_input("Contraseña", type="password")
        if escrita and hmac.compare_digest(escrita.encode(), correcta.encode()):
            st.session_state["dentro"] = True
            st.rerun()
        elif escrita:
            st.error("Contraseña incorrecta.")
    return False


# ---------- Hoy ----------


def pestana_hoy() -> None:
    pendientes = leer("agenda")
    pedidos = leer("pedidos")
    faltantes = leer("faltantes")
    urgentes = [p for p in pedidos if p["Alerta"]]
    por_cobrar = sum(p["Total"] for p in pedidos if p["Pagado"] == "no" and p["Estado"] == "confirmado")
    acabandose = [f for f in faltantes if f.nivel in ("crítico", "bajo")]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Mezclas por hacer", sum(m.cantidad for m in pendientes.por_hacer), border=True)
    c2.metric("Entregas atrasadas o de hoy", len(urgentes), border=True)
    c3.metric("Por cobrar", pesos(por_cobrar), border=True)
    c4.metric("Se está acabando", len(acabandose), border=True,
              help="Aceites, envases y rellenos en su aviso. El costo de reponer está en «Por comprar».")

    if not (pendientes.por_hacer or urgentes or acabandose or pendientes.por_confirmar):
        st.success("Todo al día: no hay mezclas por hacer, entregas urgentes ni faltantes.")
        return

    izquierda, derecha = st.columns(2, gap="large")
    with izquierda:
        with st.container(border=True):
            st.markdown("#### 🧪 Por hacer")
            tabla([{"Entrega": m.fecha_entrega, "Clienta": m.cliente, "Receta": m.receta, "Piezas": m.cantidad}
                   for m in pendientes.por_hacer])
        if urgentes:
            with st.container(border=True):
                st.markdown("#### 🚚 Entregas urgentes")
                tabla(columnas_en_orden(urgentes, ["Alerta", "Entrega", "Clienta", "Mezclas", "Pagado"]))
        if pendientes.por_confirmar:
            with st.container(border=True):
                st.markdown("#### ❓ Por confirmar")
                tabla([{"Clienta": p.cliente, "Entrega": p.fecha_entrega, "Total": p.total}
                       for p in pendientes.por_confirmar])
    with derecha:
        with st.container(border=True):
            st.markdown("#### 🛒 Se está acabando")
            tabla(por_urgencia([{"Producto": f.nombre, "Nivel": f.nivel,
                                 "Tienes": f"{f.cantidad:g} {f.unidad}", "Costo": f.costo_reposicion}
                                for f in acabandose]))


# ---------- Inventario ----------


def pestana_inventario() -> None:
    aceites = leer("aceites")
    frascos = leer("frascos")
    envases = leer("envases")
    rellenos = leer("rellenos")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Aceites con existencia", sum(1 for f in aceites if f["ml"] > 0), border=True)
    c2.metric("Aceites por acabarse", sum(1 for f in aceites if f["Nivel"] in ORDEN_NIVEL), border=True)
    c3.metric("Envases en su aviso", sum(1 for f in envases if f["Nivel"] in ORDEN_NIVEL), border=True)
    valor = sum(f["Valor"] or 0 for f in aceites + envases + rellenos)
    c4.metric("Valor del inventario", pesos(valor), border=True, help="A precio distribuidor de hoy.")

    vistas = {f"Aceites ({len(aceites)})": "aceites", f"Frascos ({len(frascos)})": "frascos",
              f"Envases ({len(envases)})": "envases", f"Rellenos ({len(rellenos)})": "rellenos"}
    elegida = st.segmented_control("Vista", list(vistas), default=list(vistas)[0], key="vista_inventario",
                                   label_visibility="collapsed")
    vista = vistas.get(elegida or list(vistas)[0])

    if vista == "aceites":
        f1, f2, f3 = st.columns([3, 1, 1], vertical_alignment="bottom")
        buscado = f1.text_input("Buscar aceite", placeholder="lavanda, menta…", key="buscar_inv_aceite")
        solo_con = f2.toggle("Solo con existencia", value=True)
        solo_alerta = f3.toggle("Solo por acabarse")
        filas = [f for f in filtrar(aceites, buscado, "Aceite") if (f["ml"] > 0 or not solo_con)
                 and (f["Nivel"] in ORDEN_NIVEL or not solo_alerta)]
        tabla(columnas_en_orden(por_urgencia(filas), [
            "Aceite", "Nivel", "Libre (ml)", "ml", "Apartado (ml)", "Gotas", "Abiertos", "Cerrados", "Dónde",
            "Se vende", "Valor"]), total=len(aceites), alto=560)
        st.caption("«Libre» = lo que queda menos lo apartado en pedidos que aún no se hacen. El nivel se mide sobre "
                   "lo libre: bajo con menos de 3 ml, crítico con menos de 1 ml.")
    elif vista == "frascos":
        cajas = sorted({f["Caja"] for f in frascos if f["Caja"]})
        f1, f2 = st.columns([3, 1], vertical_alignment="bottom")
        buscado = f1.text_input("Buscar aceite", placeholder="lavanda, menta…", key="buscar_inv_frasco")
        caja = f2.selectbox("Caja", ["Todas"] + cajas)
        filas = [f for f in filtrar(frascos, buscado, "Aceite") if caja == "Todas" or f["Caja"] == caja]
        tabla(columnas_en_orden(filas, ["Caja", "Lugar", "Aceite", "Quedan (ml)", "Tamaño (ml)", "Estado", "Frasco"]),
              total=len(frascos), alto=560)
    elif vista == "envases":
        f1, f2 = st.columns([3, 1], vertical_alignment="bottom")
        buscado = f1.text_input("Buscar envase", placeholder="roll on, vial…", key="buscar_inv_envase")
        solo_alerta = f2.toggle("Solo en su aviso", key="envases_alerta")
        filas = [f for f in filtrar(envases, buscado, "Envase", "Clave")
                 if f["Nivel"] in ORDEN_NIVEL or not solo_alerta]
        tabla(columnas_en_orden(por_urgencia(filas), [
            "Envase", "Nivel", "Libres", "Piezas", "Apartadas", "Aviso en", "Se compra", "Clave", "Valor"]),
            total=len(envases))
    else:
        tabla(columnas_en_orden(por_urgencia(rellenos), ["Relleno", "Nivel", "ml", "Aviso en (ml)", "Contado",
                                                        "Valor"]))


# ---------- Por comprar ----------


def pestana_faltantes() -> None:
    faltantes = leer("faltantes")
    tipos = {"aceite": "Aceite", "envase": "Envase", "portador": "Relleno", "wishlist": "Lista de compras"}

    columnas = st.columns(len(tipos) + 1)
    columnas[0].metric("Costo de reponer todo", pesos(sum(f.costo_reposicion or 0 for f in faltantes)), border=True)
    for columna, (tipo, nombre) in zip(columnas[1:], tipos.items()):
        del_tipo = [f for f in faltantes if f.tipo == tipo]
        columna.metric(nombre, len(del_tipo), border=True,
                       help=f"Cuesta {pesos(sum(f.costo_reposicion or 0 for f in del_tipo))}")

    filas = []
    for f in faltantes:
        avisos = []
        if f.ya_no_se_vende:
            avisos.append("doTERRA ya no lo vende")
        if f.sin_conteo:
            avisos.append("falta contarlo")
        filas.append({
            "Producto": f.nombre, "Nivel": f.nivel, "Tipo": tipos[f.tipo],
            "Tienes": None if f.sin_conteo or f.tipo == "wishlist" else f"{f.cantidad:g} {f.unidad}",
            "Apartado": f"{f.apartado:g}" if f.apartado else None,
            "Comprar": f.reposicion or (f"{f.cantidad:g} pz" if f.tipo == "wishlist" else None),
            "Costo": f.costo_reposicion, "Avisos": ", ".join(avisos) or None,
            "Recetas que lo usan": ", ".join(f.en_recetas) or None,
        })
    elegidos = st.pills("Tipo", list(tipos.values()), default=list(tipos.values()), selection_mode="multi",
                        label_visibility="collapsed")
    visibles = [f for f in filas if f["Tipo"] in (elegidos or [])]
    tabla(por_urgencia(visibles), total=len(filas))
    st.caption("Primero lo crítico. Aceites con menos de 3 ml libres, envases en su aviso, rellenos bajos y lo que "
               "apuntaste en la lista de compras.")


# ---------- Pedidos ----------


def pestana_pedidos() -> None:
    pedidos = leer("pedidos")
    pendientes = leer("agenda")
    por_cobrar = sum(p["Total"] for p in pedidos if p["Pagado"] == "no" and p["Estado"] == "confirmado")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Mezclas por hacer", sum(m.cantidad for m in pendientes.por_hacer), border=True)
    c2.metric("Por entregar", len(pendientes.por_entregar), border=True)
    c3.metric("Por cobrar", pesos(por_cobrar), border=True)
    c4.metric("Por confirmar", len(pendientes.por_confirmar), border=True)

    izquierda, derecha = st.columns([1, 2], gap="large")
    with izquierda:
        st.markdown("#### 🧪 Por hacer")
        hecha = tabla([{"Entrega": m.fecha_entrega, "Receta": m.receta, "Piezas": m.cantidad, "Clienta": m.cliente}
                       for m in pendientes.por_hacer], clave_tabla="tabla_por_hacer")
    with derecha:
        st.markdown("#### 📋 Pedidos activos")
        f1, f2 = st.columns([2, 1], vertical_alignment="bottom")
        buscado = f1.text_input("Buscar clienta o receta", key="buscar_pedido")
        solo_cobrar = f2.toggle("Solo sin pagar")
        filas = [p for p in filtrar(pedidos, buscado, "Clienta", "Mezclas") if p["Pagado"] == "no" or not solo_cobrar]
        filas = sorted(filas, key=lambda p: ({"atrasado": 0, "entrega hoy": 1}.get(p["Alerta"], 2),
                                             p["Entrega"] or date.max))
        elegido = tabla(columnas_en_orden(filas, ["Alerta", "Entrega", "Clienta", "Mezclas", "Hechas", "Entregado",
                                                  "Pagado", "Total", "Estado", "Pedido", "Pedido el", "Nota"]),
                        total=len(pedidos), clave_tabla=f"tabla_pedidos_{clave(buscado)}_{solo_cobrar}")

    recetas = []
    if hecha is not None:
        m = pendientes.por_hacer[hecha]
        recetas.append((m.receta, m.cantidad, f"{m.cliente} · por hacer"))
    if elegido is not None:
        p = filas[elegido]
        recetas += [(nombre, piezas, f"{p['Clienta']} · pedido {p['Pedido']}") for nombre, piezas in p["recetas"]]
    if not recetas:
        st.caption("👆 Elige una mezcla por hacer o un pedido para ver qué lleva cada receta y cuánto cuesta.")
    for nombre, piezas, origen in recetas:
        desglose_en_pedido(nombre, piezas, origen)


def desglose_en_pedido(nombre: str, piezas: int, origen: str) -> None:
    """Aceites, relleno, envase y estampas de una pieza de la receta, para saber qué sacar al hacerla."""
    r = leer("receta", nombre)
    if not r.encontrada:
        return
    with st.container(border=True):
        st.markdown(f"#### {r.nombre} × {piezas}")
        st.caption(f"{origen} · {r.envase}" + (f" · relleno de {r.portador}" if r.portador else " · sin diluir")
                   + f" · {r.total_gotas:g} gotas por pieza")
        for aviso in r.advertencias:
            st.warning(aviso)
        tabla(filas_de_costo(r.desglose, r.ingredientes, r.costo))
        st.caption("Cantidades y costo de una pieza.")


# ---------- Dinero y especie ----------


def mes_anterior(mes: str) -> str:
    anio, numero = (int(x) for x in mes.split("-"))
    return f"{anio - 1}-12" if numero == 1 else f"{anio}-{numero - 1:02d}"


def nombre_mes(mes: str) -> str:
    nombres = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
               "noviembre", "diciembre"]
    if mes == "Todos":
        return "Todos los meses"
    anio, numero = mes.split("-")
    return f"{nombres[int(numero) - 1]} {anio}"


def totales_dinero(filas: list[dict]) -> tuple[float, float]:
    ingresos = sum(f["Monto"] for f in filas if f["Tipo"] == "Ingreso")
    egresos = -sum(f["Monto"] for f in filas if f["Tipo"] == "Egreso")
    return ingresos, egresos


def pestana_dinero() -> None:
    dinero = leer("dinero")
    especie = leer("especie")
    meses = sorted({panel.mes_de(f["Fecha"]) for f in dinero + especie}, reverse=True)
    actual = panel.mes_de(panel.hoy())
    if actual not in meses:
        meses.insert(0, actual)

    f1, _ = st.columns([1, 3])
    mes = f1.selectbox("Mes", meses + ["Todos"], format_func=nombre_mes)

    def del_mes(filas: list[dict], cual: str) -> list[dict]:
        return [f for f in filas if cual == "Todos" or panel.mes_de(f["Fecha"]) == cual]

    filas_dinero = del_mes(dinero, mes)
    filas_especie = del_mes(especie, mes)
    ingresos, egresos = totales_dinero(filas_dinero)
    entra_especie = sum(f["Valor"] or 0 for f in filas_especie if f["Dirección"] == "Entra")
    sale_especie = sum(f["Valor"] or 0 for f in filas_especie if f["Dirección"] == "Sale")

    cambio_ingresos = cambio_egresos = None
    if mes != "Todos":
        antes_ingresos, antes_egresos = totales_dinero(del_mes(dinero, mes_anterior(mes)))
        cambio_ingresos = f"{ingresos - antes_ingresos:+,.2f} vs. mes anterior"
        cambio_egresos = f"{egresos - antes_egresos:+,.2f} vs. mes anterior"

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Entró en dinero", pesos(ingresos), cambio_ingresos, border=True)
    c2.metric("Salió en compras", pesos(egresos), cambio_egresos, delta_color="inverse", border=True,
              help="Estimado a precio distribuidor de hoy: el bot no guarda cuánto se pagó.")
    c3.metric("Diferencia", pesos(ingresos - egresos), border=True)
    c4.metric("Salió del inventario", pesos(sale_especie), border=True,
              help=f"Aceites, envases y rellenos usados, regalados o mermados. Entró: {pesos(entra_especie)}.")

    vista = st.segmented_control("Ver", ["💵 Dinero", "📦 Especie"], default="💵 Dinero", key="vista_dinero",
                                 label_visibility="collapsed")
    if vista == "📦 Especie":
        if not filas_especie:
            st.info(f"No hubo movimientos de inventario en {nombre_mes(mes).lower()}.")
            return
        resumen = (pd.DataFrame(filas_especie).groupby(["Dirección", "Movimiento", "Clase", "Unidad"], as_index=False)
                   .agg(Cantidad=("Cantidad", "sum"), Valor=("Valor", "sum"), Movimientos=("Producto", "count")))
        tabla(resumen.to_dict("records"))
        with st.expander("Ver cada movimiento"):
            tabla(columnas_en_orden(filas_especie, ["Fecha", "Movimiento", "Dirección", "Producto", "Cantidad",
                                                    "Unidad", "Valor", "Clase", "Nota"]))
        st.caption("Aceites en ml, envases en piezas, rellenos en ml, valuados a precio distribuidor. "
                   "No incluye el conteo inicial.")
    else:
        tipo = st.pills("Tipo", ["Ingreso", "Egreso"], default=["Ingreso", "Egreso"], selection_mode="multi",
                        label_visibility="collapsed", key="tipo_dinero")
        visibles = [f for f in filas_dinero if f["Tipo"] in (tipo or [])]
        tabla(columnas_en_orden(visibles, ["Fecha", "Tipo", "Concepto", "Detalle", "Monto"]), total=len(filas_dinero))
        st.caption("Ingresos: ventas del Excel y pedidos pagados (en la fecha de pago).")


# ---------- Recetas ----------


def ficha_receta(nombre: str) -> None:
    r = leer("receta", nombre)
    if not r.encontrada:
        st.warning("No encontré esa receta.")
        return
    with st.container(border=True):
        st.markdown(f"### {r.nombre}")
        st.caption(f"{r.envase}" + (f" · relleno de {r.portador}" if r.portador else " · sin diluir")
                   + f" · {r.total_gotas:g} gotas")
        c1, c2, c3 = st.columns(3)
        c1.metric("Costo", pesos(r.costo))
        c2.metric("Precio de venta", pesos(r.precio_fijo or r.precio_sugerido),
                  "precio fijo" if r.precio_fijo else "sugerido", delta_color="off")
        c3.metric("Salen con lo que hay", r.maximo)
        descontinuados = [p.concepto for p in r.desglose if p.ya_no_se_vende]
        if descontinuados:
            st.error(f"Lleva {', '.join(descontinuados)}: doTERRA ya no lo vende. Cuando se acabe no podrás "
                     "reponerlo; conviene buscarle sustituto.")
        for aviso in r.advertencias:
            st.warning(aviso)
        tabla(filas_de_costo(r.desglose, r.ingredientes, r.costo))
        st.caption(EXPLICACION_COSTO)
    cotizar_receta_amaris(r)


def cotizar_receta_amaris(r) -> None:
    """Cuánto se cobra, cuánto cuesta y cuánto se gana por N piezas, y si alcanza el inventario."""
    with st.container(border=True):
        st.markdown("#### 🧾 Cotizar")
        c1, c2 = st.columns(2)
        cantidad = c1.number_input("Piezas", min_value=1, max_value=50, value=1, step=1, key=f"piezas_{r.id}")
        precio = c2.number_input("Precio por pieza", min_value=0.0,
                                 value=float(r.precio_fijo or r.precio_sugerido or 0), step=5.0, key=f"precio_{r.id}",
                                 help="Viene con el precio fijo o el sugerido; puedes cambiarlo.")
        total, costo, ganancia = cotizacion_piezas(int(cantidad), precio, r.costo)
        m1, m2, m3 = st.columns(3)
        m1.metric("Total a cobrar", pesos(total))
        m2.metric("Costo", pesos(costo))
        m3.metric("Ganancia", pesos(ganancia))
        if ganancia is not None and ganancia < 0:
            st.error("Ese precio queda debajo del costo.")
        alcance = leer("alcance", r.id, int(cantidad))
        if alcance.alcanza:
            st.success(f"Te alcanza para {int(cantidad)}. Con lo que hay salen hasta {alcance.maximo}.")
        else:
            st.error("No alcanza. " + "; ".join(texto_no_alcanza(i) for i in alcance.insumos if not i.alcanza) + ".")
        st.caption("Es solo la cotización: para apartarlo como pedido, pídeselo al bot.")


UNIDAD_CORTA = {"gotas": "gota", "ml": "ml", "pieza": "pieza"}
EXPLICACION_COSTO = ("Costo = gotas × precio por gota de cada aceite (precio distribuidor ÷ ml del frasco ÷ 16) "
                     "+ relleno (ml × precio por ml) + envase + estampas. Precio sugerido = costo × 1.30, redondeado "
                     "hacia arriba a múltiplo de 5.")


def filas_de_costo(desglose, ingredientes, costo: float | None) -> list[dict]:
    """Una fila por aceite, relleno, envase y estampas, con lo que cuesta cada uno, y la fila del total.
    En aceites y rellenos, cuánto tienes y si alcanza para una pieza (un relleno nunca contado dice «sin contar»)."""
    inventario = {i.aceite: i for i in ingredientes}
    rellenos = {f"Relleno: {r['nombre']}": r for r in leer("existencias_rellenos")}
    filas = []
    for p in desglose:
        ingrediente = inventario.get(p.concepto) if p.tipo == "aceite" else None
        tienes = ingrediente.ml_en_inventario if ingrediente else None
        alcanza = ("✔️" if ingrediente.alcanza else "❌") if ingrediente else None
        relleno = rellenos.get(p.concepto) if p.tipo == "relleno" else None
        if relleno and relleno["contado"]:
            tienes = float(relleno["ml"])
            alcanza = "✔️" if tienes >= p.cantidad else "❌"
        elif relleno:
            alcanza = "sin contar"
        filas.append({
            "Concepto": p.concepto,
            "Se vende": "ya no" if p.ya_no_se_vende else None,
            "Cantidad": f"{p.cantidad:g} {p.unidad}",
            "Precio unitario": (f"${p.precio_unitario:,.2f} / {UNIDAD_CORTA[p.unidad]}"
                                if p.precio_unitario is not None else "sin precio"),
            "Costo": round(p.costo, 2) if p.costo is not None else None,
            "Tienes (ml)": tienes,
            "Alcanza": alcanza,
        })
    filas.append({"Concepto": "Total", "Se vende": None, "Cantidad": None, "Precio unitario": None, "Costo": costo,
                  "Tienes (ml)": None, "Alcanza": None})
    return filas


def pestana_recetas() -> None:
    recetas = leer("lista_recetas")
    lista, detalle = st.columns([2, 3], gap="large")
    with lista:
        buscado = st.text_input("Buscar por nombre o por aceite", placeholder="dormir, lavanda…")
        con_aviso = sum(1 for f in recetas if f["Avisos"])
        solo_aviso = st.toggle(f"Solo las que llevan un aceite que ya no se vende ({con_aviso})")
        filas = [f for f in filtrar(recetas, buscado, "Receta", "Aceites") if f["Avisos"] or not solo_aviso]
        elegida = tabla(columnas_en_orden(filas, ["Receta", "Avisos", "Aceites", "Precio fijo"]), total=len(recetas),
                        clave_tabla=f"tabla_recetas_{clave(buscado)}_{solo_aviso}", alto=520)
    with detalle:
        if elegida is None and len(filas) == 1:
            elegida = 0
        if elegida is None:
            st.info("👈 Elige una receta de la lista para ver su costo, precio y si te alcanza.")
        else:
            ficha_receta(filas[elegida]["Receta"])


# ---------- Afecciones ----------


def pestana_afecciones() -> None:
    f1, f2, _ = st.columns([2, 1, 1])
    nombre = f1.selectbox("Afección o enfermedad", leer("lista_afecciones"), index=None,
                          placeholder="Escribe: ansiedad, tos, insomnio…")
    poblacion = f2.selectbox("Para", ["todos"] + POBLACIONES)
    if not nombre:
        st.info("Escribe una afección para ver qué aceites recomienda la literatura y qué recetas hay.")
        return
    poblacion = None if poblacion == "todos" else poblacion
    aceites = leer("aceites_afeccion", nombre, poblacion)
    recetas = leer("recetas_afeccion", nombre, poblacion)
    if aceites.delicada:
        st.warning("Es una afección delicada: el aceite acompaña, no sustituye la atención médica.")

    izquierda, derecha = st.columns([2, 3], gap="large")
    with izquierda:
        if aceites.recetas_amaris:
            with st.container(border=True):
                st.markdown("#### 🌿 Recetas de Amaris")
                st.write(", ".join(aceites.recetas_amaris))
        st.markdown("#### Aceites recomendados")
        filas = [{"Aceite": a.nombre, "Fuentes": a.fuentes, "Tienes (ml)": a.ml_en_inventario or None}
                 for a in aceites.aceites]
        tabla(filas)
        st.caption("Ordenados por cuántas fuentes lo recomiendan.")
    with derecha:
        st.markdown(f"#### Recetas de la literatura ({recetas.total})")
        solo_puedo = st.toggle("Solo las que puedo hacer con lo que tengo")
        visibles = [r for r in recetas.recetas if r.puedes_hacerla or not solo_puedo]
        if recetas.total > len(recetas.recetas):
            st.caption(f"Se muestran las {len(recetas.recetas)} más útiles: primero las de Amaris y las que puedes "
                       "hacer.")
        if not visibles:
            st.info("Ninguna se puede hacer con lo que tienes.")
        for r in visibles:
            icono = "✔️" if r.puedes_hacerla else "○"
            alerta = " · ⚠️" if r.alertas else ""
            with st.expander(f"{icono} {r.nombre}{alerta}"):
                st.caption(" · ".join(d for d in (r.fuente + (f", p. {r.pagina}" if r.pagina else ""),
                                                  r.poblacion, r.forma, r.envase) if d))
                for alerta_texto in r.alertas:
                    st.warning(alerta_texto)
                st.markdown("**Ingredientes:** " + ", ".join(r.ingredientes))
                if r.instrucciones:
                    st.write(r.instrucciones)
                if st.toggle("🧾 Cotizar esta receta", key=f"cotizar_{r.id}"):
                    cotizar_receta_literatura(r.id)


MAXIMO_ACEITES_COTIZAR = 10


def cotizar_receta_literatura(receta_id: str) -> None:
    """Cotiza una receta del recetario con las reglas de Amaris. Las gotas se pueden ajustar: hay recetas en partes,
    con aceites que no están en el catálogo o pensadas para otro tamaño de envase."""
    datos = leer("receta_recetario", receta_id)
    envases = {e["id"]: e["nombre"] for e in leer("envases_cotizar")}
    ids = list(envases)
    defecto = datos["envase_id"] if datos["envase_id"] in envases else "R10Ca"
    envase = st.selectbox("Envase", ids, index=ids.index(defecto) if defecto in ids else 0,
                          format_func=envases.get, key=f"envase_{receta_id}")
    if datos["envase"]:
        st.caption(f"La receta original es para «{datos['envase']}». Si cambias de tamaño, ajusta las gotas.")
    ingredientes = pd.DataFrame(datos["ingredientes"])
    if ingredientes["Partes"].isna().all():
        ingredientes = ingredientes.drop(columns="Partes")
    st.caption("✏️ Puedes cambiar las gotas en la tabla.")
    editado = st.data_editor(
        ingredientes, hide_index=True, width="stretch", key=f"editor_{receta_id}",
        disabled=[c for c in ingredientes.columns if c != "Gotas"],
        column_config={"Gotas": st.column_config.NumberColumn(min_value=0, max_value=500, step=1),
                       "En catálogo": st.column_config.CheckboxColumn()})
    lineas, fuera = [], []
    for fila in editado.to_dict("records"):
        gotas = fila["Gotas"]
        if not fila["En catálogo"]:
            fuera.append(f"{fila['Aceite']} (no está en el catálogo)")
        elif pd.isna(gotas) or gotas <= 0:
            fuera.append(f"{fila['Aceite']} (sin gotas: escríbelas en la tabla)")
        else:
            lineas.append((fila["Aceite"], float(gotas)))
    if fuera:
        st.caption("No se cotizan: " + ", ".join(fuera) + ".")
    if not lineas:
        st.info("Escribe las gotas de al menos un aceite del catálogo para cotizar.")
        return
    if len(lineas) > MAXIMO_ACEITES_COTIZAR:
        st.warning(f"Se cotizan los primeros {MAXIMO_ACEITES_COTIZAR} aceites.")
        lineas = lineas[:MAXIMO_ACEITES_COTIZAR]

    c = leer("cotizar", tuple(lineas), envase)
    if not c.valida:
        for aviso in c.advertencias + [f"No encontré {n}" for n in c.no_encontrados]:
            st.warning(aviso)
        return
    m1, m2, m3 = st.columns(3)
    m1.metric("Costo", pesos(c.costo))
    m2.metric("Precio sugerido", pesos(c.precio_sugerido))
    m3.metric("Dilución", f"{c.porcentaje_dilucion:g} %" if c.porcentaje_dilucion is not None else "—",
              help="Porcentaje de aceite esencial en el envase.")
    for aviso in c.advertencias:
        st.warning(aviso)
    tabla(filas_de_costo(c.desglose, c.ingredientes, c.costo))
    st.caption(EXPLICACION_COSTO)


# ---------- Aceites ----------


def pestana_aceites() -> None:
    f1, _ = st.columns([2, 2])
    nombre = f1.selectbox("Aceite", leer("lista_aceites"), index=None,
                          placeholder="Escribe: lavanda, menta… (primero los que tienes)")
    if not nombre:
        st.info("Escribe un aceite para ver cuánto tienes, su precio, para qué sirve y sus precauciones.")
        return
    stock = leer("stock", nombre)
    precio = leer("precio", nombre)
    usos = leer("usos", nombre)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tienes", f"{stock.ml_total:g} ml" if stock.en_inventario else "no hay",
              f"{stock.gotas_total} gotas" if stock.en_inventario else None, delta_color="off", border=True)
    c2.metric("Precio distribuidor (doTERRA)", pesos(precio.precio_membresia),
              f"frasco de {precio.contenido:g} {precio.unidad}" if precio.contenido else None, delta_color="off",
              border=True, help="Con membresía: lo que te cuesta a ti.")
    c3.metric("Precio público (doTERRA)", pesos(precio.precio_sin_membresia),
              f"{pesos(precio.costo_por_gota)} la gota (distribuidor)" if precio.costo_por_gota else None,
              delta_color="off", border=True, help="Sin membresía: lo que paga cualquier persona.")
    c4.metric("Dilución tópica", usos.dilucion_topica or "sin dato", border=True)
    if not precio.vigente:
        st.error("doTERRA ya no lo vende.")
    if usos.fotosensible:
        st.warning(f"Fotosensible: {usos.fotosensible}")

    with st.container(border=True):
        st.markdown("#### 💲 Precio del aceite (doTERRA)")
        presentaciones = leer("precios_aceite", precio.nombre or nombre)
        tabla(columnas_en_orden(presentaciones, ["Presentación", "Contenido", "Distribuidor", "Público", "PV",
                                                 "Por ml", "Por gota", "Se vende"]))
        st.caption("Distribuidor = con membresía · Público = sin membresía · Lista doTERRA vigente (V22). "
                   "Por ml y por gota a precio distribuidor.")

    izquierda, derecha = st.columns(2, gap="large")
    with izquierda:
        st.markdown("#### 📦 En tu inventario")
        if stock.frascos:
            tabla([{"Caja": f.ubicacion, "Quedan (ml)": f.ml_restantes, "Tamaño (ml)": f.ml_frasco,
                    "Estado": f.estado, "Frasco": f.id} for f in stock.frascos])
        else:
            st.caption("No hay frascos de este aceite.")
        propias = leer("recetas_con_aceite", nombre)
        st.markdown("#### 🌿 Recetas de Amaris que lo usan")
        st.write(", ".join(propias) if propias else "Ninguna.")
    with derecha:
        st.markdown("#### ⚠️ Precauciones")
        if usos.precauciones:
            orden = {"evitar": 0, "precaución": 1}
            tabla([{"Grupo": p.grupo, "Nivel de precaución": p.nivel, "Razón": p.razon, "Fuente": p.fuente}
                   for p in sorted(usos.precauciones, key=lambda p: orden.get(p.nivel, 2))])
        else:
            st.caption("La literatura no registra precauciones.")
        st.markdown("#### 📚 Para qué lo recomienda la literatura")
        if usos.afecciones:
            tabla([{"Afección": a.afeccion, "Fuentes": a.fuentes} for a in usos.afecciones])
        else:
            st.caption("Sin usos registrados.")


# ---------- Página ----------

PESTANAS = [
    ("🏠 Hoy", pestana_hoy),
    ("📋 Pedidos", pestana_pedidos),
    ("📦 Inventario", pestana_inventario),
    ("🛒 Por comprar", pestana_faltantes),
    ("🧪 Recetas", pestana_recetas),
    ("🌿 Aceites", pestana_aceites),
    ("🩺 Afecciones", pestana_afecciones),
    ("💵 Dinero y especie", pestana_dinero),
]


def encabezado() -> None:
    titulo, acciones = st.columns([4, 1], vertical_alignment="center")
    titulo.title("🌿 Amaris Pociones")
    with acciones:
        if st.button("🔄 Actualizar", width="stretch"):
            st.cache_data.clear()
            st.rerun()
        st.caption(f"Datos de las {hora_de_carga():%H:%M} · solo lectura")
    st.markdown(
        f"<small><span style='{ROJO_FUERTE}; padding: 1px 6px; border-radius: 4px'>crítico</span> "
        f"<span style='{ROJO}; padding: 1px 6px; border-radius: 4px'>bajo · ya no se vende · no alcanza</span> "
        f"<span style='{AMARILLO}; padding: 1px 6px; border-radius: 4px'>pendiente</span> "
        "· Para registrar algo usa el bot.</small>",
        unsafe_allow_html=True)


def main() -> None:
    if not pedir_clave():
        return
    encabezado()
    for pestana, (_, dibujar) in zip(st.tabs([nombre for nombre, _ in PESTANAS]), PESTANAS):
        with pestana:
            dibujar()


main()
