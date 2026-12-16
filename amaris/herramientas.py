"""Herramientas de consulta. Ninguna escribe en la base: reciben una conexión de solo lectura."""
import re
import time
from collections import defaultdict
from difflib import get_close_matches

import psycopg

from amaris.cajas import CAJA_REPETIDOS, CAJAS, Acomodo, Lugar, acomodar
from amaris.calculos import (COSTO_ETIQUETA, escalar_gotas, factor_de_tamano, costo_por_gota, costo_receta, envase_bajo, faltan, gotas_desde_ml, gotas_touch,
                             gotas_vial, libres, ml_desde_gotas, ml_relleno, nivel_aceite, piezas_posibles,
                             porcentaje_dilucion, portador_bajo, precio_sugerido, relleno_total, total_pedido)
from amaris.modelos import (AceitePropiedades, AceiteRecomendado, AceitesParaAfeccion, AceiteStock, AcomodarEntrada, AfeccionEntrada,
                            AfeccionComun, AfeccionMencionada, AjusteEntrada, Alcance, AlcanzaEntrada, BuscarAceiteEntrada,
                            BuscarRecetaEntrada, CambiarEnvaseEntrada, ClienteEntrada, ClienteResumen,
                            ConsultarPrecioEntrada, Cotizacion, CotizarEntrada, DesgloseCosto, EntradaAceiteEntrada,
                            EntradaEnvaseEntrada, EscalarRecetaEntrada, Faltante, FrascoNuevo, FrascoRecorrido, FrascoStock,
                            IngredienteConGotas, IngredienteCotizar, IngredienteNuevo, IngredienteReceta, InsumoAlcance,
                            ListaCompraEntrada, NuevaRecetaEntrada, PartidaCosto, Precaucion, PrecioProducto, PropuestaAcomodo,
                            PropuestaAjuste, PropuestaCliente, PropuestaEntradaAceite, PropuestaEntradaEnvase,
                            PropiedadesReceta, PropuestaEnvase, PropuestaListaCompra, PropuestaReceta, RecetaDetalle,
                            RecetaReferencia,
                            RecetasParaAfeccion, SeguridadAceite, SeguridadAceites, SeguridadEntrada, UsosAceite,
                            UsosAceiteEntrada)
from amaris.normalizar import clave
from amaris.recetario import GRUPOS_POR_POBLACION, PrecaucionResuelta, alertas_receta

# ---------- Búsqueda por nombre ----------


def resolver_nombre(nombre: str, claves: dict[str, str]) -> tuple[str | None, list[str]]:
    """Devuelve (id, []) si el nombre coincide, o (None, claves parecidas) si no."""
    buscado = clave(nombre)
    if buscado in claves:
        return claves[buscado], []
    contienen = [k for k in claves if buscado and buscado in k.split()]
    if len({claves[k] for k in contienen}) == 1:
        return claves[contienen[0]], []
    return None, get_close_matches(buscado, list(claves), n=3, cutoff=0.6)


def agregar_claves(claves: dict[str, str], filas, *columnas: str):
    for fila in filas:
        for columna in columnas:
            if fila[columna]:
                claves.setdefault(clave(fila[columna]), fila["id"])


VIGENCIA_CLAVES_S = 600
AFECCIONES_POR_ACEITE = 6
GRUPOS_DE_RIESGO: dict[str, set[str]] = {
    "perros": {"perros", "mascotas"},
    "gatos": {"gatos", "mascotas"},
    "mascotas": {"perros", "gatos", "mascotas"},
    "bebés": {"bebés", "niños"},
    "niños": {"niños"},
    "embarazo": {"embarazo"},
    "lactancia": {"lactancia"},
    "epilepsia": {"epilepsia"},
}
claves_guardadas: dict[bool, tuple[float, dict[str, str]]] = {}


def nombres_conocidos(conexion: psycopg.Connection, solo_aceites: bool = True) -> dict[str, str]:
    """clave normalizada → id del catálogo, con nombres en español, en inglés y alias.

    Se guarda 10 minutos en memoria: es la consulta más grande y el bot nunca cambia el catálogo.
    Regresa una copia para que nadie modifique lo guardado.
    """
    guardado = claves_guardadas.get(solo_aceites)
    if guardado and time.monotonic() - guardado[0] < VIGENCIA_CLAVES_S:
        return dict(guardado[1])
    claves = leer_nombres(conexion, solo_aceites)
    claves_guardadas[solo_aceites] = (time.monotonic(), claves)
    return dict(claves)


def leer_nombres(conexion: psycopg.Connection, solo_aceites: bool) -> dict[str, str]:
    filtro = "where es_aceite" if solo_aceites else ""
    claves: dict[str, str] = {}
    agregar_claves(claves, conexion.execute(f"select id, nombre, nombre_en from catalogo {filtro}"), "nombre", "nombre_en")
    alias = conexion.execute(f"select a.alias, a.catalogo_id as id from alias a join catalogo c on c.id = a.catalogo_id "
                             f"{'where c.es_aceite' if solo_aceites else ''}")
    agregar_claves(claves, alias, "alias")
    return claves


RECETAS_VISIBLES = "select id, nombre from recetas where activa and tipo not in ('vial_aceite', 'touch_aceite')"
NO_ES_PRESENTACION = ("r.nombre not in (select nombre from public.recetas "
                      "where tipo in ('vial_aceite', 'touch_aceite'))")


def claves_de_recetas(conexion: psycopg.Connection) -> dict[str, str]:
    """Recetas de Amaris (mezclas). Los viales y Touch de un aceite solo no son recetas y no salen aquí."""
    claves: dict[str, str] = {}
    agregar_claves(claves, conexion.execute(RECETAS_VISIBLES), "nombre")
    return claves


def nombres_del_recetario(conexion: psycopg.Connection) -> dict[str, str]:
    """Aceites del catálogo más los del recetario que doTERRA no vende (genéricos, otras marcas)."""
    claves = nombres_conocidos(conexion)
    agregar_claves(claves, conexion.execute("select id, nombre, nombre_en from recetario.aceites"), "nombre", "nombre_en")
    return claves


def nombres_de_afecciones(conexion: psycopg.Connection) -> dict[str, str]:
    claves: dict[str, str] = {}
    for fila in conexion.execute("select id, nombre, alias from recetario.afecciones"):
        nombres = [fila["id"].replace("_", " "), fila["nombre"], *(fila["alias"] or "").split("|")]
        for nombre in nombres:
            if nombre.strip():
                claves.setdefault(clave(nombre), fila["id"])
    return claves


def resolver_o_sugerir(conexion: psycopg.Connection, nombre: str, claves: dict[str, str],
                       tabla: str) -> tuple[str | None, list[str]]:
    """(id, []) si el nombre coincide; si no, (None, nombres parecidos de `tabla` para sugerirle a Pau)."""
    encontrado, parecidos = resolver_nombre(nombre, claves)
    if encontrado is not None:
        return encontrado, []
    nombres = []
    for k in parecidos:
        fila = conexion.execute(f"select nombre from {tabla} where id = %s", (claves[k],)).fetchone()
        if fila and fila["nombre"] not in nombres:
            nombres.append(fila["nombre"])
    return None, nombres


def cantidad(numero, unidad: str) -> str:
    numero = float(numero)
    return f"{numero:g} {unidad}" + ("" if numero == 1 else "s")


def ml_en_inventario(conexion: psycopg.Connection, aceite_ids: list[str]) -> dict[str, float]:
    filas = conexion.execute("select aceite_id, sum(ml_restantes) as ml from existencias_frascos "
                             "where aceite_id = any(%s) group by aceite_id", (aceite_ids,))
    return {f["aceite_id"]: float(f["ml"]) for f in filas}


MEZCLAS_PENDIENTES = ("from pedido_mezclas pm join pedidos p on p.id = pm.pedido_id "
                      "where not pm.hecha and not pm.cancelada and p.estado <> 'cancelado'")


def gotas_comprometidas(conexion: psycopg.Connection, sin_pedido: str | None = None) -> dict[str, float]:
    """Gotas por aceite que piden las mezclas aún no hechas (ni canceladas) de pedidos vigentes.
    Con sin_pedido no cuenta ese pedido (para revisar un cambio sin contarlo dos veces)."""
    excluir = "and p.id <> %s" if sin_pedido else ""
    filas = conexion.execute(
        "select ri.aceite_id, sum(ri.gotas * pm.cantidad) as gotas from receta_ingredientes ri "
        f"join (select pm.receta_id, pm.cantidad {MEZCLAS_PENDIENTES} {excluir}) pm on pm.receta_id = ri.receta_id "
        "group by ri.aceite_id", (sin_pedido,) if sin_pedido else None).fetchall()
    return {f["aceite_id"]: float(f["gotas"]) for f in filas}


def envases_comprometidos(conexion: psycopg.Connection) -> dict[str, int]:
    """Piezas de cada envase que se van a usar en las mezclas pendientes."""
    filas = conexion.execute(
        "select r.envase_id, sum(pm.cantidad) as piezas from recetas r "
        f"join (select pm.receta_id, pm.cantidad {MEZCLAS_PENDIENTES}) pm on pm.receta_id = r.id "
        "group by r.envase_id").fetchall()
    return {f["envase_id"]: int(f["piezas"]) for f in filas}


# ---------- Inventario ----------


PALABRAS_GENERICAS = {"aceite", "de", "del"}


def portador_de_texto(texto: str, portadores: list[dict]) -> dict | None:
    """El relleno que nombra Pau («coco», «aceite de ricino», «almendra», «AFC») o None si no es un relleno."""
    palabras = set(clave(texto).split())
    for p in portadores:
        if p["id"].lower() in palabras:
            return p
        propias = set(clave(p["nombre"]).split()) - PALABRAS_GENERICAS
        if any(w in palabras or w.rstrip("s") in palabras for w in propias):
            return p
    return None


def existencias_portadores(conexion: psycopg.Connection) -> list[dict]:
    return conexion.execute("select * from existencias_portadores order by id").fetchall()


def resolver_portador(conexion: psycopg.Connection, texto: str) -> dict | None:
    return portador_de_texto(texto, existencias_portadores(conexion))


def umbral_portador(p: dict) -> float | None:
    return float(p["umbral_ml"]) if p["umbral_ml"] is not None else None


def stock_portador(entrada: BuscarAceiteEntrada, p: dict) -> AceiteStock:
    ml = float(p["ml"])
    umbral = umbral_portador(p)
    nivel = ("crítico" if ml <= 0 else "bajo") if portador_bajo(ml, umbral) else "ok"
    return AceiteStock(encontrado=True, buscado=entrada.nombre, aceite_id=p["id"], nombre=p["nombre"], ml_total=ml,
                       nivel=nivel if p["contado"] else None, en_inventario=p["contado"], es_portador=True,
                       contado=p["contado"], umbral=umbral)


def buscar_aceite(conexion: psycopg.Connection, entrada: BuscarAceiteEntrada) -> AceiteStock:
    portador = resolver_portador(conexion, entrada.nombre)
    if portador:
        return stock_portador(entrada, portador)
    aceite_id, sugerencias = resolver_o_sugerir(conexion, entrada.nombre, nombres_conocidos(conexion), "catalogo")
    if aceite_id is None:
        return AceiteStock(encontrado=False, buscado=entrada.nombre, sugerencias=sugerencias)

    nombre = conexion.execute("select nombre from catalogo where id = %s", (aceite_id,)).fetchone()["nombre"]
    filas = conexion.execute(
        "select id, ml_frasco, estado, ubicacion, ml_restantes from existencias_frascos "
        "where aceite_id = %s order by estado, id", (aceite_id,)).fetchall()
    frascos = [FrascoStock(id=f["id"], ml_frasco=float(f["ml_frasco"]), estado=f["estado"], ubicacion=f["ubicacion"],
                           ml_restantes=float(f["ml_restantes"])) for f in filas]
    ml_total = round(sum(f.ml_restantes for f in frascos), 2)
    return AceiteStock(
        encontrado=True, buscado=entrada.nombre, aceite_id=aceite_id, nombre=nombre,
        frascos=[f for f in frascos if f.ml_restantes > 0], ml_total=ml_total, gotas_total=gotas_desde_ml(ml_total),
        nivel=nivel_aceite(ml_total) if frascos else None, en_inventario=bool(frascos),
    )


def consultar_faltantes(conexion: psycopg.Connection) -> list[Faltante]:
    """Lo que hay que comprar, con lo que costaría reponerlo a precio distribuidor:

    - aceites del inventario con menos de 3 ml libres (lo apartado en pedidos ya no cuenta como disponible),
      avisando si doTERRA ya no lo vende y qué recetas lo usan;
    - envases que se siguen comprando en su umbral o abajo (contando lo apartado);
    - lo que queda pendiente en la WishList.
    """
    faltantes = []
    gotas_apartadas = gotas_comprometidas(conexion)
    aceites = conexion.execute(
        "select ef.aceite_id, ef.aceite, sum(ef.ml_restantes) as ml, c.precio_membresia, c.contenido, c.unidad, "
        "c.vigente from existencias_frascos ef join catalogo c on c.id = ef.aceite_id "
        "group by ef.aceite_id, ef.aceite, c.precio_membresia, c.contenido, c.unidad, c.vigente order by ml").fetchall()
    usados: dict[str, list[str]] = defaultdict(list)
    for f in conexion.execute("select ri.aceite_id, r.nombre from receta_ingredientes ri join recetas r "
                              "on r.id = ri.receta_id where r.activa and r.tipo in ('mezcla', 'difusor') "
                              "order by r.nombre"):
        usados[f["aceite_id"]].append(f["nombre"])
    for a in aceites:
        apartado = ml_desde_gotas(gotas_apartadas.get(a["aceite_id"], 0.0))
        nivel = nivel_aceite(libres(float(a["ml"]), apartado))
        if nivel not in ("bajo", "crítico"):
            continue
        contenido = f"{float(a['contenido']):g} {a['unidad']}" if a["contenido"] else None
        faltantes.append(Faltante(
            tipo="aceite", id=a["aceite_id"], nombre=a["aceite"], cantidad=float(a["ml"]), unidad="ml", nivel=nivel,
            apartado=apartado, costo_reposicion=float(a["precio_membresia"]) if a["precio_membresia"] else None,
            reposicion=f"frasco de {contenido}" if contenido else None, ya_no_se_vende=not a["vigente"],
            en_recetas=usados.get(a["aceite_id"], [])))

    piezas_apartadas = envases_comprometidos(conexion)
    envases = conexion.execute(
        "select ee.id, ee.tipo, ee.ml, ee.color, ee.umbral, ee.cantidad, e.costo_paquete, e.piezas_paquete "
        "from existencias_envases ee join envases e on e.id = ee.id where ee.se_compra "
        "order by ee.cantidad, ee.id").fetchall()
    for e in envases:
        apartado = piezas_apartadas.get(e["id"], 0)
        libres_ = libres(int(e["cantidad"]), apartado)
        if not envase_bajo(libres_, e["umbral"]):
            continue
        faltantes.append(Faltante(
            tipo="envase", id=e["id"], nombre=descripcion_envase(e), cantidad=int(e["cantidad"]), unidad="piezas",
            nivel="crítico" if libres_ == 0 else "bajo", umbral=e["umbral"], apartado=apartado,
            costo_reposicion=float(e["costo_paquete"]) if e["costo_paquete"] else None,
            reposicion=f"paquete de {e['piezas_paquete']}" if e["piezas_paquete"] else None))

    usados_como_relleno = {f["portador_id"] for f in conexion.execute(
        "select distinct portador_id from recetas where activa and portador_id is not null")}
    for p in existencias_portadores(conexion):
        if p["id"] not in usados_como_relleno:
            continue
        reposicion = f"paquete de {float(p['ml_paquete']):g} ml" if p["ml_paquete"] else None
        costo = float(p["costo_paquete"]) if p["costo_paquete"] else None
        if not p["contado"]:
            faltantes.append(Faltante(tipo="portador", id=p["id"], nombre=p["nombre"], cantidad=0, unidad="ml",
                                      sin_conteo=True, reposicion=reposicion))
        elif portador_bajo(float(p["ml"]), umbral_portador(p)):
            faltantes.append(Faltante(
                tipo="portador", id=p["id"], nombre=p["nombre"], cantidad=float(p["ml"]), unidad="ml",
                nivel="crítico" if float(p["ml"]) <= 0 else "bajo", umbral=umbral_portador(p),
                costo_reposicion=costo, reposicion=reposicion))

    ya = {f.id for f in faltantes}
    for w in conexion.execute(
            "select l.id, l.producto, l.aceite_id, l.cantidad, c.precio_membresia, c.vigente from lista_compras l "
            "left join catalogo c on c.id = l.aceite_id where not l.comprado order by l.prioridad nulls last, l.id"):
        if w["aceite_id"] in ya:
            continue
        precio = float(w["precio_membresia"]) * w["cantidad"] if w["precio_membresia"] else None
        faltantes.append(Faltante(tipo="wishlist", id=str(w["id"]), nombre=w["producto"], cantidad=w["cantidad"],
                                  unidad="piezas", costo_reposicion=precio,
                                  ya_no_se_vende=w["vigente"] is False))
    return faltantes


# ---------- Envases ----------

SINONIMOS_ENVASE = {
    "tipo": {"pestanas": "pestañas", "pestana": "pestañas", "roll": "roll on", "rollon": "roll on", "vial": "vial",
             "viales": "vial", "frasco": "frasco", "frascos": "frasco", "bolsa": "bolsa", "bolsas": "bolsa"},
    "color": {"plateado": "plateado", "plateada": "plateado", "plata": "plateado", "cafe": "café", "ambar": "café",
              "transparente": "transparente", "transparent": "transparente", "azul": "azul", "rosa": "rosa",
              "verde": "verde", "negro": "negro", "negra": "negro"},
}
PALABRAS_DE_RELLENO = {"on", "ml", "de", "del", "con", "el", "la", "los", "las", "un", "una", "unos", "unas", "y",
                       "color", "touch"}


def sinonimo_envase(palabra: str, campo: str) -> str | None:
    """La palabra tal cual o en singular («transparentes», «azules», «cafés»)."""
    for forma in (palabra, palabra.removesuffix("es"), palabra.removesuffix("s")):
        if forma in SINONIMOS_ENVASE[campo]:
            return SINONIMOS_ENVASE[campo][forma]
    return None


def descripcion_envase(envase: dict) -> str:
    partes = [envase["tipo"], f"{float(envase['ml']):g} ml" if envase.get("ml") else None, envase.get("color")]
    return " ".join(p for p in partes if p)


def opciones_envase(candidatos: list[dict]) -> dict[str, list[str]]:
    """Para que Pau elija entre varios envases: el texto de cada opción y su código (máximo 8)."""
    primeros = candidatos[:8]
    return {"opciones": [f"{c['id']} ({descripcion_envase(c)})" for c in primeros],
            "opcion_ids": [c["id"] for c in primeros]}


TAMANO_POR_DEFECTO = {"roll on": 10.0}


def resolver_envase(texto: str, envases: list[dict]) -> tuple[dict | None, list[dict]]:
    """Encuentra el envase por su código (P12Pl) o por tipo, ml y color. Devuelve (envase, []) o (None, candidatos).

    Regla de Pau: sin color es café, y un roll on sin tamaño es de 10 ml (R10Ca, también para «Touch»).
    Si el texto trae una palabra que no se entiende (un color que no existe, otro idioma), no se asume café:
    se regresan los candidatos para que Pau elija.
    """
    por_id = {e["id"].lower(): e for e in envases}
    if texto.strip().lower() in por_id:
        return por_id[texto.strip().lower()], []
    palabras = clave(texto).replace("ml", " ml ").split()
    pedido = {"tipo": None, "color": None, "ml": None}
    hay_palabra_desconocida = False
    for palabra in palabras:
        if palabra.isdigit():
            pedido["ml"] = float(palabra)
            continue
        entendida = palabra in PALABRAS_DE_RELLENO
        for campo in ("tipo", "color"):
            valor = sinonimo_envase(palabra, campo)
            if valor:
                pedido[campo] = valor
                entendida = True
        hay_palabra_desconocida = hay_palabra_desconocida or not entendida
    candidatos = []
    for e in envases:
        if pedido["tipo"] and not clave(e["tipo"]).startswith(clave(pedido["tipo"])):
            continue
        if pedido["color"] and clave(e.get("color")) != clave(pedido["color"]):
            continue
        if pedido["ml"] is not None and (not e.get("ml") or float(e["ml"]) != pedido["ml"]):
            continue
        candidatos.append(e)
    if "touch" in palabras and "r10ca" in por_id:
        return por_id["r10ca"], []
    if not any(pedido.values()):
        return None, []
    if len(candidatos) == 1:
        return candidatos[0], []
    opciones = candidatos
    if pedido["ml"] is None and pedido["tipo"] in TAMANO_POR_DEFECTO:
        opciones = [e for e in opciones if e.get("ml") and float(e["ml"]) == TAMANO_POR_DEFECTO[pedido["tipo"]]]
    if pedido["color"] is None and not hay_palabra_desconocida:
        opciones = [e for e in opciones if clave(e.get("color")) == "cafe"]
    if len(opciones) == 1:
        return opciones[0], []
    return None, candidatos


def proponer_cambio_envase(conexion: psycopg.Connection, entrada: CambiarEnvaseEntrada) -> PropuestaEnvase:
    """Arma la propuesta de seguir o dejar de comprar un envase. No escribe nada."""
    envases = conexion.execute("select id, tipo, ml, color, se_compra from envases order by id").fetchall()
    envase, candidatos = resolver_envase(entrada.envase, envases)
    if envase is None:
        return PropuestaEnvase(encontrado=False, buscado=entrada.envase, **opciones_envase(candidatos))
    return PropuestaEnvase(
        encontrado=True, buscado=entrada.envase, envase_id=envase["id"], descripcion=descripcion_envase(envase),
        se_compra_nuevo=entrada.se_compra, sin_cambio=envase["se_compra"] == entrada.se_compra,
    )


# ---------- Lista de compras (WishList) ----------


def pendientes_de_comprar(conexion: psycopg.Connection) -> list[dict]:
    return conexion.execute("select id, producto, aceite_id, cantidad from lista_compras where not comprado "
                            "order by id").fetchall()


def buscar_en_lista(pendientes: list[dict], producto: str, aceite_id: str | None) -> dict | None:
    """El renglón pendiente que corresponde: mismo producto del catálogo, o el texto que lo contiene."""
    buscado = clave(producto)
    for fila in pendientes:
        if aceite_id and fila["aceite_id"] == aceite_id:
            return fila
    for fila in pendientes:
        if buscado and (buscado in clave(fila["producto"]) or clave(fila["producto"]) in buscado):
            return fila
    return None


def proponer_lista_compra(conexion: psycopg.Connection, entrada: ListaCompraEntrada) -> PropuestaListaCompra:
    """Agregar algo a la lista de compras o marcarlo comprado. Acepta productos fuera del catálogo (ej. ricino);
    si está en el catálogo, lo liga y trae su precio distribuidor. No escribe nada."""
    claves = nombres_conocidos(conexion, solo_aceites=False)
    aceite_id, _ = resolver_nombre(entrada.producto, claves)
    producto, precio = entrada.producto.strip(), None
    if aceite_id:
        fila = conexion.execute("select nombre, precio_membresia from catalogo where id = %s", (aceite_id,)).fetchone()
        producto = fila["nombre"]
        precio = total_pedido([(entrada.cantidad, float(fila["precio_membresia"]))]) if fila["precio_membresia"] else None
    else:
        for portador in conexion.execute("select nombre, costo_paquete from portadores where costo_paquete is not null"):
            if clave(portador["nombre"]).removeprefix("aceite ") in clave(producto):
                producto = portador["nombre"]
                precio = total_pedido([(entrada.cantidad, float(portador["costo_paquete"]))])
                break
    base = dict(accion=entrada.accion, buscado=entrada.producto, producto=producto, aceite_id=aceite_id,
                cantidad=entrada.cantidad, precio=precio, nota=entrada.nota)
    pendientes = pendientes_de_comprar(conexion)
    ya = buscar_en_lista(pendientes, entrada.producto, aceite_id) or buscar_en_lista(pendientes, producto, aceite_id)
    if entrada.accion == "agregar" and ya:
        return PropuestaListaCompra(valida=False, errores=[f"«{ya['producto']}» ya está en tu lista de compras."],
                                    **base)
    if entrada.accion == "comprado":
        if not ya:
            return PropuestaListaCompra(valida=False, errores=[f"«{entrada.producto}» no está en tu lista de compras."],
                                        **base)
        return PropuestaListaCompra(valida=True, **{**base, "producto": ya["producto"], "cantidad": ya["cantidad"]},
                                    renglon_id=ya["id"])
    return PropuestaListaCompra(valida=True, **base)


# ---------- Ajustes de inventario ----------


def proponer_ajuste(conexion: psycopg.Connection, entrada: AjusteEntrada) -> PropuestaAjuste:
    """Conteo físico de un frasco: «a F062 le quedan 3 ml», o vacío. No escribe nada.

    Si el frasco vacío tenía lugar en las cajas 1–4 y hay otro del mismo aceite en caja5, propone pasarlo a ese lugar.
    """
    vaciar = entrada.vaciar or entrada.ml == 0
    base = dict(buscado=entrada.frasco, ml_nuevo=0 if vaciar else entrada.ml, vaciar=vaciar)
    portador = None if re.fullmatch(r"[Ff]\d+", entrada.frasco.strip()) else resolver_portador(conexion, entrada.frasco)
    if portador:
        return PropuestaAjuste(valida=True, portador_id=portador["id"], aceite=portador["nombre"],
                               ml_actual=float(portador["ml"]), contado=portador["contado"], **base)
    columnas = "id, aceite_id, aceite, ml_frasco, estado, ubicacion, posicion, ml_restantes"
    if re.fullmatch(r"[Ff]\d+", entrada.frasco.strip()):
        frascos = conexion.execute(f"select {columnas} from existencias_frascos where upper(id) = upper(%s)",
                                   (entrada.frasco.strip(),)).fetchall()
        if not frascos:
            return PropuestaAjuste(valida=False, errores=[f"No existe el frasco {entrada.frasco}."], **base)
    else:
        aceite_id, _ = resolver_nombre(entrada.frasco, nombres_conocidos(conexion))
        if aceite_id is None:
            return PropuestaAjuste(valida=False, errores=[f"No encontré «{entrada.frasco}» en el catálogo."], **base)
        frascos = conexion.execute(f"select {columnas} from existencias_frascos where aceite_id = %s "
                                   "and estado <> 'vacío' order by (estado = 'abierto') desc, id", (aceite_id,)).fetchall()
        if not frascos:
            return PropuestaAjuste(valida=False, errores=["No tienes frascos de ese aceite."], **base)
        if len(frascos) > 1:
            return PropuestaAjuste(
                valida=False, aceite=frascos[0]["aceite"], **base,
                opciones=[f"{f['id']} {float(f['ml_frasco']):g} ml {f['estado']} ({float(f['ml_restantes']):g} ml, "
                          f"{f['ubicacion'] or 'sin lugar'})" for f in frascos[:8]],
                opcion_ids=[f["id"] for f in frascos[:8]])
    f = frascos[0]
    errores = []
    if f["estado"] == "vacío":
        errores.append(f"{f['id']} ya está marcado como vacío.")
    if not vaciar and entrada.ml > float(f["ml_frasco"]):
        errores.append(f"{f['id']} es de {float(f['ml_frasco']):g} ml: no le caben {entrada.ml:g}.")
    reemplazo = None
    if vaciar and f["ubicacion"] in CAJAS:
        reemplazo = conexion.execute(
            "select id from existencias_frascos where aceite_id = %s and ubicacion = %s and estado <> 'vacío' "
            "and id <> %s order by (estado = 'abierto') desc, ml_restantes, id limit 1",
            (f["aceite_id"], CAJA_REPETIDOS, f["id"])).fetchone()
    return PropuestaAjuste(
        valida=not errores, frasco_id=f["id"], aceite=f["aceite"], ubicacion=f["ubicacion"], posicion=f["posicion"],
        estado=f["estado"], ml_frasco=float(f["ml_frasco"]), ml_actual=float(f["ml_restantes"]),
        reemplazo_id=reemplazo["id"] if reemplazo else None, reemplazo_de=CAJA_REPETIDOS if reemplazo else None,
        errores=errores, **base)


# ---------- Entradas de stock ----------


def plan_entrada_aceite(conexion: psycopg.Connection, aceite_id: str, etiqueta: str,
                        cantidad: int) -> tuple[list[FrascoNuevo], Acomodo | None, list[str]]:
    """Dónde va cada frasco nuevo: si el aceite no tiene lugar en las cajas 1–4, el primero va ahí en orden
    alfabético; los demás (repetidos) van a caja5."""
    tiene_lugar = conexion.execute(
        "select 1 from frascos where aceite_id = %s and ubicacion = any(%s) and estado <> 'vacío' limit 1",
        (aceite_id, CAJAS)).fetchone() is not None
    nuevos, advertencias, acomodo = [], [], None
    if not tiene_lugar:
        acomodo = acomodar(lugares_ocupados(conexion), etiqueta)
        if acomodo is None:
            advertencias.append("Las cajas 1 a 4 están llenas: el frasco va a caja5")
        else:
            nuevos.append(FrascoNuevo(ubicacion=acomodo.ubicacion, posicion=acomodo.posicion))
    while len(nuevos) < cantidad:
        nuevos.append(FrascoNuevo(ubicacion=CAJA_REPETIDOS, posicion=None))
    return nuevos, acomodo, advertencias


def lugares_ocupados(conexion: psycopg.Connection) -> list[Lugar]:
    filas = conexion.execute(
        "select f.id, coalesce(f.etiqueta, c.nombre) as etiqueta, f.ubicacion, f.posicion from frascos f "
        "join catalogo c on c.id = f.aceite_id where f.ubicacion = any(%s) and f.posicion is not null",
        (CAJAS,)).fetchall()
    return [Lugar(f["id"], f["etiqueta"], f["ubicacion"], f["posicion"]) for f in filas]


def pendientes_de_acomodar(conexion: psycopg.Connection) -> list[str]:
    """Aceites que solo están en caja5: aún no tienen su lugar en las cajas 1–4."""
    filas = conexion.execute(
        "select distinct c.nombre from frascos f join catalogo c on c.id = f.aceite_id "
        "where f.ubicacion = %s and f.estado <> 'vacío' and not exists ("
        "  select 1 from frascos g where g.aceite_id = f.aceite_id and g.ubicacion = any(%s) and g.estado <> 'vacío')"
        " order by c.nombre", (CAJA_REPETIDOS, CAJAS)).fetchall()
    return [f["nombre"] for f in filas]


def proponer_acomodo(conexion: psycopg.Connection, entrada: AcomodarEntrada) -> PropuestaAcomodo:
    """Propone pasar a su lugar alfabético un aceite que solo está en caja5. No escribe nada."""
    aceite_id, sugerencias = resolver_o_sugerir(conexion, entrada.aceite, nombres_conocidos(conexion), "catalogo")
    if aceite_id is None:
        return PropuestaAcomodo(encontrado=False, buscado=entrada.aceite, sugerencias=sugerencias)
    nombre = conexion.execute("select nombre from catalogo where id = %s", (aceite_id,)).fetchone()["nombre"]
    frascos = conexion.execute(
        "select id, ubicacion, nombre_original from frascos where aceite_id = %s and estado <> 'vacío' "
        "order by (ubicacion = any(%s)) desc, (estado = 'abierto') desc, id", (aceite_id, CAJAS)).fetchall()
    if not frascos:
        return PropuestaAcomodo(encontrado=True, buscado=entrada.aceite, aceite=nombre,
                                advertencias=["No tienes frascos de este aceite"])
    if frascos[0]["ubicacion"] in CAJAS:
        return PropuestaAcomodo(encontrado=True, buscado=entrada.aceite, aceite=nombre, ya_tiene_lugar=True,
                                a_ubicacion=frascos[0]["ubicacion"])
    acomodo = acomodar(lugares_ocupados(conexion), frascos[0]["nombre_original"] or nombre)
    if acomodo is None:
        return PropuestaAcomodo(encontrado=True, buscado=entrada.aceite, aceite=nombre,
                                advertencias=["Las cajas 1 a 4 están llenas"])
    return PropuestaAcomodo(
        encontrado=True, buscado=entrada.aceite, aceite=nombre, frasco_id=frascos[0]["id"],
        a_ubicacion=acomodo.ubicacion, a_posicion=acomodo.posicion, anterior=acomodo.anterior,
        siguiente=acomodo.siguiente, recorridos=[FrascoRecorrido(**vars(c)) for c in acomodo.cambios],
    )


def proponer_entrada_aceite(conexion: psycopg.Connection, entrada: EntradaAceiteEntrada) -> PropuestaEntradaAceite:
    """Arma la entrada de frascos de un aceite (compra). Si es un relleno (coco, ricino), entra en ml a los rellenos,
    no a las cajas. No escribe nada."""
    portador = resolver_portador(conexion, entrada.aceite)
    if portador:
        ml = entrada.ml_frasco or (float(portador["ml_paquete"]) if portador["ml_paquete"] else None)
        advertencias = [] if ml else ["No sé de cuántos ml es: agrégalo, ej. «115 ml»"]
        return PropuestaEntradaAceite(encontrado=True, buscado=entrada.aceite, portador_id=portador["id"],
                                      aceite=portador["nombre"], ml_frasco=ml, advertencias=advertencias,
                                      nuevos=[FrascoNuevo(ubicacion="rellenos", posicion=None)] * entrada.cantidad)
    aceite_id, sugerencias = resolver_o_sugerir(conexion, entrada.aceite, nombres_conocidos(conexion), "catalogo")
    if aceite_id is None:
        return PropuestaEntradaAceite(encontrado=False, buscado=entrada.aceite, sugerencias=sugerencias)
    aceite = conexion.execute("select nombre, contenido, unidad from catalogo where id = %s", (aceite_id,)).fetchone()
    ml = entrada.ml_frasco or (float(aceite["contenido"]) if aceite["contenido"] and aceite["unidad"] == "ml" else None)
    nuevos, acomodo, advertencias = plan_entrada_aceite(conexion, aceite_id, aceite["nombre"], entrada.cantidad)
    if ml is None:
        advertencias.append("No sé de cuántos ml es el frasco: agrégalo, ej. «15 ml»")
    return PropuestaEntradaAceite(
        encontrado=True, buscado=entrada.aceite, aceite_id=aceite_id, aceite=aceite["nombre"], ml_frasco=ml,
        nuevos=nuevos, anterior=acomodo.anterior if acomodo else None, siguiente=acomodo.siguiente if acomodo else None,
        recorridos=[FrascoRecorrido(**vars(c)) for c in acomodo.cambios] if acomodo else [],
        advertencias=advertencias,
    )


def proponer_entrada_envase(conexion: psycopg.Connection, entrada: EntradaEnvaseEntrada) -> PropuestaEntradaEnvase:
    """Arma la entrada de piezas de un envase (compra). No escribe nada."""
    envases = conexion.execute("select id, tipo, ml, color from envases order by id").fetchall()
    envase, candidatos = resolver_envase(entrada.envase, envases)
    if envase is None:
        return PropuestaEntradaEnvase(encontrado=False, buscado=entrada.envase, piezas=entrada.piezas,
                                      **opciones_envase(candidatos))
    actual = conexion.execute("select cantidad from existencias_envases where id = %s", (envase["id"],)).fetchone()
    return PropuestaEntradaEnvase(encontrado=True, buscado=entrada.envase, envase_id=envase["id"],
                                  descripcion=descripcion_envase(envase), piezas=entrada.piezas,
                                  cantidad_actual=int(actual["cantidad"]) if actual else 0)


# ---------- Clientes ----------


def proponer_cliente(conexion: psycopg.Connection, entrada: ClienteEntrada) -> PropuestaCliente:
    """Cliente nuevo; avisa si ya hay alguno con nombre parecido. No escribe nada."""
    nombres = [f["nombre"] for f in conexion.execute("select nombre from clientes")]
    buscado = clave(entrada.nombre)
    parecidos = [n for n in nombres if clave(n) == buscado or buscado in clave(n) or clave(n) in buscado]
    por_claves = {clave(n): n for n in nombres}
    parecidos += [por_claves[k] for k in get_close_matches(buscado, list(por_claves), n=3, cutoff=0.75)
                  if por_claves[k] not in parecidos]
    return PropuestaCliente(nombre=entrada.nombre.strip(), notas=(entrada.notas or "").strip() or None,
                            parecidos=parecidos)


def listar_clientes(conexion: psycopg.Connection) -> list[ClienteResumen]:
    """Clientes con sus compras: las ventas históricas del Excel más los pedidos y ventas del bot (sin cancelados),
    la última fecha y cuánto deben de pedidos confirmados sin pagar."""
    filas = conexion.execute(
        "select c.id, c.nombre, c.activo, c.notas, "
        "(select count(*) from ventas v where v.cliente_id = c.id) as ventas_excel, "
        "(select max(v.fecha) from ventas v where v.cliente_id = c.id) as ultima_venta, "
        "(select count(*) from pedidos p where p.cliente_id = c.id and p.estado <> 'cancelado') as pedidos, "
        "(select max(coalesce(p.fecha_entrega, (p.creado_en at time zone 'America/Mexico_City')::date)) from pedidos p "
        " where p.cliente_id = c.id and p.estado <> 'cancelado') as ultimo_pedido, "
        "(select coalesce(sum(pm.cantidad * pm.precio_unitario), 0) from pedidos p "
        " join pedido_mezclas pm on pm.pedido_id = p.id where p.cliente_id = c.id and p.estado = 'confirmado' "
        " and not p.pagado and not pm.cancelada) as por_cobrar "
        "from clientes c order by c.activo desc, c.nombre").fetchall()
    resumenes = []
    for f in filas:
        fechas = [d for d in (f["ultima_venta"], f["ultimo_pedido"]) if d]
        resumenes.append(ClienteResumen(
            id=f["id"], nombre=f["nombre"], activo=f["activo"], notas=f["notas"],
            compras=f["ventas_excel"] + f["pedidos"], ventas_excel=f["ventas_excel"], pedidos=f["pedidos"],
            ultima_compra=max(fechas).strftime("%d/%m/%Y") if fechas else None, por_cobrar=float(f["por_cobrar"])))
    return resumenes


# ---------- Precio ----------


def consultar_precio(conexion: psycopg.Connection, entrada: ConsultarPrecioEntrada) -> PrecioProducto:
    """Precio distribuidor (con membresía), precio público (sin membresía) y PV de cualquier producto del catálogo."""
    producto_id, sugerencias = resolver_o_sugerir(conexion, entrada.producto,
                                                  nombres_conocidos(conexion, solo_aceites=False), "catalogo")
    if producto_id is None:
        return PrecioProducto(encontrado=False, buscado=entrada.producto, sugerencias=sugerencias)

    p = conexion.execute("select * from catalogo where id = %s", (producto_id,)).fetchone()
    buscado = clave(entrada.producto)
    otras = sorted({f["nombre"] for f in conexion.execute("select nombre from catalogo where id <> %s", (producto_id,))
                    if buscado and f" {buscado} " in f" {clave(f['nombre'])} "})
    contenido = float(p["contenido"]) if p["contenido"] is not None else None
    por_gota = costo_por_gota(float(p["precio_membresia"] or 0), contenido) if p["es_aceite"] and p["unidad"] == "ml" \
        else None
    return PrecioProducto(
        encontrado=True, buscado=entrada.producto, id=p["id"], nombre=p["nombre"], contenido=contenido,
        unidad=p["unidad"], precio_membresia=p["precio_membresia"], precio_sin_membresia=p["precio_sin_membresia"],
        pv=p["pv"], vigente=p["vigente"], costo_por_gota=round(por_gota, 2) if por_gota else None,
        otras_presentaciones=otras[:5],
    )


# ---------- Recetas de Amaris ----------


SIN_COSTO = "No se pudo calcular el costo: falta el precio de algún aceite o del envase"


def costo_ingrediente(gotas: float, precio, contenido) -> float | None:
    """Lo que cuestan esas gotas de un aceite. None si falta su precio o su contenido."""
    por_gota = costo_por_gota(float(precio or 0), float(contenido or 0))
    return gotas * por_gota if por_gota is not None else None


def desglose_de_receta(conexion: psycopg.Connection, receta_id: str) -> DesgloseCosto:
    """Cuánto cuesta cada parte de una pieza con los precios de hoy: cada aceite (gotas × precio por gota), el relleno,
    el envase y las estampas. El total es None si falta el precio de algún aceite o del envase."""
    r = conexion.execute(
        "select r.diluir, e.tipo, e.ml, e.color, e.costo_paquete, e.piezas_paquete, p.nombre as portador, "
        "p.costo_paquete as portador_costo, p.ml_paquete "
        "from recetas r join envases e on e.id = r.envase_id left join portadores p on p.id = r.portador_id "
        "where r.id = %s", (receta_id,)).fetchone()
    filas = conexion.execute(
        "select c.nombre, ri.gotas, c.precio_membresia, c.contenido, c.vigente from receta_ingredientes ri join catalogo c "
        "on c.id = ri.aceite_id where ri.receta_id = %s order by ri.gotas desc, c.nombre", (receta_id,)).fetchall()
    portador = None
    if r["diluir"] and r["portador"]:
        portador = {"nombre": r["portador"], "costo_paquete": r["portador_costo"], "ml_paquete": r["ml_paquete"]}
    return armar_desglose(filas, r, portador)


def armar_desglose(aceites: list[dict], envase: dict, portador: dict | None) -> DesgloseCosto:
    """Partidas de costo de una pieza y su total (None si falta el precio de algún aceite o del envase).

    aceites: nombre, gotas, precio_membresia, contenido, vigente.
    envase: tipo, ml, color, costo_paquete, piezas_paquete.
    portador: nombre, costo_paquete, ml_paquete; None si no lleva relleno.
    """
    partidas = []
    for f in aceites:
        gotas = float(f["gotas"])
        por_gota = costo_por_gota(float(f["precio_membresia"] or 0), float(f["contenido"] or 0))
        partidas.append(PartidaCosto(concepto=f["nombre"], tipo="aceite", cantidad=gotas, unidad="gotas",
                                     precio_unitario=por_gota,
                                     costo=costo_ingrediente(gotas, f["precio_membresia"], f["contenido"]),
                                     ya_no_se_vende=not f["vigente"]))
    total_gotas = sum(float(f["gotas"]) for f in aceites)
    ml_envase = float(envase["ml"]) if envase["ml"] else None

    costo_ml_portador = None
    if portador:
        if portador["costo_paquete"] and portador["ml_paquete"]:
            costo_ml_portador = float(portador["costo_paquete"]) / float(portador["ml_paquete"])
        ml = ml_relleno(ml_envase, total_gotas)
        partidas.append(PartidaCosto(concepto=f"Relleno: {portador['nombre']}", tipo="relleno", cantidad=round(ml, 2),
                                     unidad="ml", precio_unitario=costo_ml_portador,
                                     costo=ml * costo_ml_portador if costo_ml_portador is not None else None))

    costo_envase = None
    if envase["costo_paquete"] and envase["piezas_paquete"]:
        costo_envase = float(envase["costo_paquete"]) / envase["piezas_paquete"]
    partidas.append(PartidaCosto(concepto=descripcion_envase(envase), tipo="envase", cantidad=1, unidad="pieza",
                                 precio_unitario=costo_envase, costo=costo_envase))
    partidas.append(PartidaCosto(concepto="Estampas y empaque", tipo="etiqueta", cantidad=1, unidad="pieza",
                                 precio_unitario=COSTO_ETIQUETA, costo=COSTO_ETIQUETA))

    costos_aceites = [p.costo for p in partidas if p.tipo == "aceite"]
    if None in costos_aceites or costo_envase is None:
        return DesgloseCosto(partidas=partidas)
    total = costo_receta(costos_aceites, costo_envase, ml_envase, total_gotas, costo_ml_portador)
    return DesgloseCosto(partidas=partidas, total=total)


def costo_de_receta(conexion: psycopg.Connection, receta_id: str) -> float | None:
    """Costo de una pieza con los precios de hoy. None si falta el precio de algún aceite o del envase."""
    return desglose_de_receta(conexion, receta_id).total


def aviso_precio_fijo(precio_fijo: float | None, costo: float | None) -> list[str]:
    if precio_fijo is not None and costo is not None and precio_fijo < costo:
        return [f"El precio fijo (${precio_fijo:,.0f}) queda debajo del costo (${costo:,.2f})"]
    return []


def buscar_receta(conexion: psycopg.Connection, entrada: BuscarRecetaEntrada) -> RecetaDetalle:
    """Receta de Amaris con sus gotas, costo, precio y si alcanza el inventario para hacer una."""
    receta_id, sugerencias = resolver_o_sugerir(conexion, entrada.nombre, claves_de_recetas(conexion), "recetas")
    if receta_id is None:
        return RecetaDetalle(encontrada=False, buscado=entrada.nombre, sugerencias=sugerencias)

    r = conexion.execute("select r.id, r.nombre, r.diluir, r.escalable, r.precio_fijo, p.nombre as portador "
                         "from recetas r left join portadores p on p.id = r.portador_id where r.id = %s",
                         (receta_id,)).fetchone()
    filas = conexion.execute(
        "select ri.aceite_id, ri.gotas, c.nombre from receta_ingredientes ri join catalogo c on c.id = ri.aceite_id "
        "where ri.receta_id = %s order by ri.gotas desc, c.nombre", (receta_id,)).fetchall()
    inventario = ml_en_inventario(conexion, [f["aceite_id"] for f in filas])
    alcance = revisar_alcance(conexion, receta_id, 1)
    alcanza = {i.nombre: i.alcanza for i in alcance.insumos}
    ingredientes = [IngredienteReceta(aceite=f["nombre"], gotas=float(f["gotas"]),
                                      ml_en_inventario=round(inventario.get(f["aceite_id"], 0.0), 2),
                                      alcanza=alcanza[f["nombre"]]) for f in filas]

    desglose = desglose_de_receta(conexion, receta_id)
    costo = desglose.total
    precio_fijo = float(r["precio_fijo"]) if r["precio_fijo"] is not None else None
    advertencias = [texto_no_alcanza(i) for i in alcance.insumos if i.unidad == "gotas" and not i.alcanza]
    if costo is None:
        advertencias.append(SIN_COSTO)
    advertencias += aviso_precio_fijo(precio_fijo, costo)
    advertencias += [texto_no_alcanza(i) for i in alcance.insumos if i.unidad == "piezas" and not i.alcanza]
    return RecetaDetalle(
        encontrada=True, buscado=entrada.nombre, id=r["id"], nombre=r["nombre"], envase=alcance.envase,
        portador=r["portador"] if r["diluir"] else None, diluir=r["diluir"], escalable=r["escalable"],
        ingredientes=ingredientes, total_gotas=sum(i.gotas for i in ingredientes), costo=costo,
        precio_sugerido=precio_sugerido(costo) if costo is not None else None, precio_fijo=precio_fijo,
        desglose=desglose.partidas, alcanza_para_una=alcance.alcanza, maximo=alcance.maximo, advertencias=advertencias,
    )


# ---------- ¿Me alcanza? ----------


def texto_no_alcanza(insumo: InsumoAlcance) -> str:
    apartadas = f" ({insumo.apartadas:g} apartadas en pedidos)" if insumo.apartadas else ""
    return (f"No alcanza {insumo.nombre}: necesitas {insumo.necesitas:g} {insumo.unidad} y tienes "
            f"{insumo.tienes:g}{apartadas}")


def revisar_alcance(conexion: psycopg.Connection, receta_id: str, cantidad: int) -> Alcance:
    """Si alcanzan aceites y envases para `cantidad` piezas de una receta, sin tocar lo apartado en pedidos."""
    r = conexion.execute(
        "select r.nombre, r.diluir, r.envase_id, r.portador_id, e.tipo, e.ml, e.color, p.nombre as portador from recetas r "
        "join envases e on e.id = r.envase_id left join portadores p on p.id = r.portador_id where r.id = %s",
        (receta_id,)).fetchone()
    filas = conexion.execute(
        "select ri.aceite_id, ri.gotas, c.nombre from receta_ingredientes ri join catalogo c on c.id = ri.aceite_id "
        "where ri.receta_id = %s order by ri.gotas desc, c.nombre", (receta_id,)).fetchall()
    inventario = ml_en_inventario(conexion, [f["aceite_id"] for f in filas])
    gotas_apartadas = gotas_comprometidas(conexion)

    insumos, limites = [], []
    for f in filas:
        por_pieza = float(f["gotas"])
        tienes = gotas_desde_ml(inventario.get(f["aceite_id"], 0.0))
        apartadas = gotas_apartadas.get(f["aceite_id"], 0.0)
        libres_ = libres(tienes, apartadas)
        necesitas = por_pieza * cantidad
        insumos.append(InsumoAlcance(nombre=f["nombre"], unidad="gotas", necesitas=necesitas, tienes=tienes,
                                     apartadas=apartadas, alcanza=libres_ >= necesitas,
                                     faltan=faltan(necesitas, libres_)))
        limites.append((libres_, por_pieza))

    fila_envase = conexion.execute("select cantidad from existencias_envases where id = %s",
                                   (r["envase_id"],)).fetchone()
    piezas = int(fila_envase["cantidad"]) if fila_envase else 0
    piezas_apartadas = envases_comprometidos(conexion).get(r["envase_id"], 0)
    piezas_libres = libres(piezas, piezas_apartadas)
    envase = descripcion_envase(r)
    insumos.append(InsumoAlcance(nombre=f"{envase} ({r['envase_id']})", unidad="piezas", necesitas=cantidad,
                                 tienes=piezas, apartadas=piezas_apartadas, alcanza=piezas_libres >= cantidad,
                                 faltan=faltan(cantidad, piezas_libres)))
    limites.append((piezas_libres, 1))

    relleno, sin_contar = 0.0, False
    if r["diluir"] and r["portador_id"]:
        ml_envase = float(r["ml"]) if r["ml"] else None
        total_gotas = sum(float(f["gotas"]) for f in filas)
        relleno = relleno_total(ml_envase, total_gotas, cantidad)
        existencia = next((p for p in existencias_portadores(conexion) if p["id"] == r["portador_id"]), None)
        if existencia and existencia["contado"] and relleno:
            tienes = float(existencia["ml"])
            insumos.append(InsumoAlcance(nombre=existencia["nombre"], unidad="ml", necesitas=relleno, tienes=tienes,
                                         alcanza=tienes >= relleno, faltan=faltan(relleno, tienes)))
            limites.append((tienes, ml_relleno(ml_envase, total_gotas)))
        else:
            sin_contar = bool(relleno)
    return Alcance(encontrada=True, buscado=r["nombre"], receta=r["nombre"], cantidad=cantidad, envase=envase,
                   insumos=insumos, portador=r["portador"] if relleno else None, relleno_ml=relleno,
                   portador_sin_contar=sin_contar, alcanza=all(i.alcanza for i in insumos),
                   maximo=piezas_posibles(limites))


def alcanza_receta(conexion: psycopg.Connection, entrada: AlcanzaEntrada) -> Alcance:
    """¿Me alcanza para N piezas de una receta guardada? Aceites y envases, contando lo apartado en pedidos."""
    receta_id, sugerencias = resolver_o_sugerir(conexion, entrada.receta, claves_de_recetas(conexion), "recetas")
    if receta_id is None:
        return Alcance(encontrada=False, buscado=entrada.receta, sugerencias=sugerencias)
    alcance = revisar_alcance(conexion, receta_id, entrada.cantidad)
    return alcance.model_copy(update={"buscado": entrada.receta})


# ---------- Cotizar una mezcla libre ----------

PORTADOR_POR_TIPO = {"roll on": "AFC", "pestañas": "RICINO"}
TIPOS_PRESENTACION = {"vial": "vial_aceite", "touch": "touch_aceite"}
ENVASE_TOUCH = "R10Ca"


def leer_presentacion(texto: str) -> dict | None:
    """Un aceite solo como lo escribe Pau → {aceite, envase} para cotizarlo; None si no parece vial ni Touch.

    «eucalipto de 1 ml» · «lavanda vial 2 ml» · «vial de menta» · «touch de lavanda» · «lavanda touch».
    Sin ml queda «vial» a secas: el tamaño no se adivina, se le pregunta a Pau con las opciones que hay.
    """
    t = clave(texto)
    if m := re.fullmatch(r"(?:touch|roll on) (?:de )?(.+)", t) or re.fullmatch(r"(.+?) (?:en )?touch", t):
        return {"aceite": m.group(1), "envase": ENVASE_TOUCH}
    if m := re.fullmatch(r"(?:vial|vialito) (?:de )?(?:(\d+) ?ml (?:de )?)?(.+)", t):
        return {"aceite": m.group(2), "envase": f"vial {m.group(1)} ml" if m.group(1) else "vial"}
    if m := re.fullmatch(r"(.+?) (?:en )?(?:vial|vialito)(?: (?:de )?(\d+) ?ml)?", t):
        return {"aceite": m.group(1), "envase": f"vial {m.group(2)} ml" if m.group(2) else "vial"}
    if m := re.fullmatch(r"(.+?) (?:de )?(\d+) ?ml", t):
        return {"aceite": m.group(1), "envase": f"vial {m.group(2)} ml"}
    return None


def receta_de_presentacion(conexion: psycopg.Connection, aceite_id: str, envase_id: str) -> dict | None:
    """La receta interna (vial o Touch) de un aceite en un envase, con su precio fijo si lo tiene."""
    return conexion.execute(
        "select r.id, r.nombre, r.precio_fijo from recetas r join receta_ingredientes ri on ri.receta_id = r.id "
        "where r.activa and r.tipo = any(%s) and r.envase_id = %s and ri.aceite_id = %s "
        "and (select count(*) from receta_ingredientes x where x.receta_id = r.id) = 1 order by r.id limit 1",
        (list(TIPOS_PRESENTACION.values()), envase_id, aceite_id)).fetchone()


def cotizar_mezcla(conexion: psycopg.Connection, entrada: CotizarEntrada) -> Cotizacion:
    """Costo y precio sugerido de una mezcla que no está guardada como receta, con las mismas reglas que las recetas.

    Un aceite solo sin gotas es una presentación: en vial va lleno y puro (ml × 16); en roll on es un Touch
    (gotas según la dilución del aceite) con relleno de coco. Si esa presentación tiene precio fijo, se avisa.
    """
    envases = conexion.execute("select id, tipo, ml, color, costo_paquete, piezas_paquete from envases").fetchall()
    texto_envase = entrada.envase
    if entrada.aceite_solo:
        if entrada.presentacion == "touch":
            texto_envase = ENVASE_TOUCH
        elif entrada.presentacion == "vial":
            tamano = re.search(r"\d+", clave(texto_envase)) if texto_envase != ENVASE_TOUCH else None
            texto_envase = f"vial {tamano.group()} ml" if tamano else "vial"
    envase, candidatos = resolver_envase(texto_envase, envases)
    if envase is None:
        return Cotizacion(valida=False, envase_opciones=opciones_envase(candidatos)["opciones"],
                          advertencias=[f"No encontré el envase «{entrada.envase}»"])

    claves = nombres_conocidos(conexion)
    pedidos_ = [IngredienteCotizar(aceite=entrada.aceite_solo)] if entrada.aceite_solo else entrada.ingredientes
    ids, no_encontrados = [], []
    for ing in pedidos_:
        aceite_id, _ = resolver_nombre(ing.aceite, claves)
        if aceite_id is None:
            no_encontrados.append(ing.aceite)
        ids.append(aceite_id)
    if no_encontrados:
        return Cotizacion(valida=False, envase=descripcion_envase(envase), no_encontrados=no_encontrados)

    catalogo = {f["id"]: f for f in conexion.execute(
        "select id, nombre, precio_membresia, contenido, gotas_touch, vigente from catalogo where id = any(%s)",
        (ids,))}
    ml_envase = float(envase["ml"]) if envase["ml"] else None
    presentacion = None
    gotas_de = [ing.gotas for ing in pedidos_]
    if entrada.aceite_solo:
        if envase["tipo"] == "vial" and ml_envase:
            presentacion, gotas_de = "vial", [gotas_vial(ml_envase)]
        elif envase["tipo"] == "roll on" and ml_envase:
            presentacion, gotas_de = "touch", [gotas_touch(catalogo[ids[0]]["gotas_touch"], ml_envase)]
        else:
            return Cotizacion(valida=False, envase=descripcion_envase(envase),
                              advertencias=["Dime cuántas gotas lleva; sin gotas solo se arma un vial o un Touch."])

    inventario = ml_en_inventario(conexion, ids)
    ingredientes, advertencias = [], []
    for gotas, aceite_id in zip(gotas_de, ids):
        aceite = catalogo[aceite_id]
        ml = round(inventario.get(aceite_id, 0.0), 2)
        alcanza = gotas_desde_ml(ml) >= gotas
        ingredientes.append(IngredienteReceta(aceite=aceite["nombre"], gotas=gotas, ml_en_inventario=ml,
                                              alcanza=alcanza))
        if not alcanza:
            advertencias.append(f"No alcanza {aceite['nombre']}: necesitas {gotas:g} gotas y tienes "
                                f"{gotas_desde_ml(ml)}")

    total_gotas = sum(i.gotas for i in ingredientes)
    porcentaje = porcentaje_dilucion(total_gotas, ml_envase)
    if porcentaje is not None and porcentaje > 100:
        advertencias.append(f"No cabe: {total_gotas:g} gotas son {ml_desde_gotas(total_gotas):g} ml y el envase es de "
                            f"{ml_envase:g} ml")

    relleno = None
    portador_id = PORTADOR_POR_TIPO.get(envase["tipo"])
    if portador_id:
        relleno = conexion.execute("select nombre, costo_paquete, ml_paquete from portadores where id = %s",
                                   (portador_id,)).fetchone()
    portador = relleno["nombre"] if relleno else None

    aceites = [{"nombre": catalogo[a]["nombre"], "gotas": g, "precio_membresia": catalogo[a]["precio_membresia"],
                "contenido": catalogo[a]["contenido"], "vigente": catalogo[a]["vigente"]} for g, a in zip(gotas_de, ids)]
    desglose = armar_desglose(aceites, envase, relleno)
    costo = desglose.total
    sugerido = precio_sugerido(costo) if costo is not None else None
    if costo is None:
        advertencias.append(SIN_COSTO)

    interna = receta_de_presentacion(conexion, ids[0], envase["id"]) if presentacion else None
    precio_fijo = float(interna["precio_fijo"]) if interna and interna["precio_fijo"] is not None else None
    advertencias += aviso_precio_fijo(precio_fijo, costo)
    return Cotizacion(
        valida=True, presentacion=presentacion, precio_fijo=precio_fijo, receta_id=interna["id"] if interna else None,
        envase=f"{descripcion_envase(envase)} ({envase['id']})", envase_id=envase["id"],
        portador_id=portador_id if portador else None, aceite_ids=ids, portador=portador,
        ingredientes=ingredientes, total_gotas=total_gotas, porcentaje_dilucion=porcentaje, costo=costo,
        precio_sugerido=sugerido, desglose=desglose.partidas, alcanza=all(i.alcanza for i in ingredientes), advertencias=advertencias,
    )


# ---------- Recetas nuevas ----------


def proponer_receta(conexion: psycopg.Connection, entrada: NuevaRecetaEntrada) -> PropuestaReceta:
    """Receta nueva con las mismas cuentas que /cotizar. No escribe nada."""
    errores = []
    existente = conexion.execute("select nombre from recetas where lower(nombre) = lower(%s)",
                                 (entrada.nombre.strip(),)).fetchone()
    if existente:
        errores.append(f"Ya existe una receta llamada «{existente['nombre']}» (mírala con /receta).")
    c = cotizar_mezcla(conexion, CotizarEntrada(ingredientes=[i.model_dump() for i in entrada.ingredientes],
                                                envase=entrada.envase))
    if not c.valida:
        if c.no_encontrados:
            errores.append("No encontré en el catálogo: " + ", ".join(c.no_encontrados))
        errores += c.advertencias if not c.no_encontrados else []
        if c.envase_opciones:
            errores.append("¿En qué envase? " + ", ".join(c.envase_opciones))
        return PropuestaReceta(valida=False, nombre=entrada.nombre.strip(), errores=errores)
    repetidos = {a for a in c.aceite_ids if c.aceite_ids.count(a) > 1}
    if repetidos:
        errores.append("Un aceite aparece dos veces; junta sus gotas en un solo renglón.")
    if c.porcentaje_dilucion is not None and c.porcentaje_dilucion > 100:
        errores.append(next(a for a in c.advertencias if a.startswith("No cabe")))
    advertencias = [a for a in c.advertencias if not a.startswith("No cabe")]
    advertencias += aviso_precio_fijo(entrada.precio_fijo, c.costo)
    return PropuestaReceta(
        valida=not errores, nombre=entrada.nombre.strip(), envase_id=c.envase_id, envase=c.envase,
        portador_id=c.portador_id, diluir=c.portador_id is not None,
        ingredientes=[IngredienteNuevo(aceite_id=i, aceite=ing.aceite, gotas=ing.gotas)
                      for i, ing in zip(c.aceite_ids, c.ingredientes)],
        total_gotas=c.total_gotas, porcentaje_dilucion=c.porcentaje_dilucion, costo=c.costo,
        precio_sugerido=c.precio_sugerido, precio_fijo=entrada.precio_fijo, errores=errores,
        advertencias=advertencias,
    )


def proponer_receta_escalada(conexion: psycopg.Connection, entrada: EscalarRecetaEntrada) -> PropuestaReceta:
    """Una receta guardada en otro tamaño: el código multiplica las gotas (por el factor que dijo Pau, o por
    ml del envase nuevo ÷ ml del original) y la arma como receta nueva. No escribe nada."""
    receta_id, sugerencias = resolver_o_sugerir(conexion, entrada.receta, claves_de_recetas(conexion), "recetas")
    if receta_id is None:
        sugerencia = f" ¿Quisiste decir: {', '.join(sugerencias)}?" if sugerencias else ""
        return PropuestaReceta(valida=False, nombre=entrada.nombre or entrada.receta,
                               errores=[f"No encontré la receta «{entrada.receta}».{sugerencia}"])
    r = conexion.execute("select r.nombre, r.envase_id, e.tipo, e.ml, e.color from recetas r "
                         "join envases e on e.id = r.envase_id where r.id = %s", (receta_id,)).fetchone()
    filas = conexion.execute(
        "select c.nombre, ri.gotas from receta_ingredientes ri join catalogo c on c.id = ri.aceite_id "
        "where ri.receta_id = %s order by ri.gotas desc, c.nombre", (receta_id,)).fetchall()
    envases = conexion.execute("select * from envases").fetchall()
    avisos = []
    ml_pedidos = None
    if entrada.envase:
        envase, _ = resolver_envase(entrada.envase, envases)
        if envase is None and (tamano := re.search(r"(\d+(?:[.,]\d+)?)\s*ml", entrada.envase, re.IGNORECASE)):
            ml_pedidos = float(tamano.group(1).replace(",", "."))
    else:
        envase = None
        if entrada.factor and r["ml"]:
            ml_pedidos = float(r["ml"]) * entrada.factor
    if envase is None and ml_pedidos:
        envase, _ = resolver_envase(f"{r['tipo']} {ml_pedidos:g} ml {r['color'] or ''}".strip(), envases)
        if envase is not None:
            avisos.append(f"Va en {descripcion_envase(envase)} ({envase['id']}), el mismo tipo que la original.")
    if envase is None and entrada.envase:
        return PropuestaReceta(valida=False, nombre=entrada.nombre or r["nombre"],
                               errores=[f"No encontré el envase «{entrada.envase}». Dime el tipo y los ml, "
                                        "ej. «vial 5 ml» o «roll on 10 ml»."])
    if envase is None:
        envase = next(e for e in envases if e["id"] == r["envase_id"])
    factor = entrada.factor
    if factor is None:
        if not envase["ml"] or not r["ml"]:
            return PropuestaReceta(valida=False, nombre=entrada.nombre or r["nombre"],
                                   errores=["No sé los ml de los envases; dime por cuánto multiplico las gotas (ej. × 5)."])
        factor = factor_de_tamano(float(r["ml"]), float(envase["ml"]))
    ml_nuevo = float(envase["ml"]) if envase["ml"] else None
    nombre = entrada.nombre or (f"{r['nombre']} {ml_nuevo:g} ml" if ml_nuevo else f"{r['nombre']} x{factor:g}")
    gotas = escalar_gotas([float(f["gotas"]) for f in filas], factor)
    propuesta = proponer_receta(conexion, NuevaRecetaEntrada(
        nombre=nombre, envase=envase["id"],
        ingredientes=[IngredienteConGotas(aceite=f["nombre"], gotas=g) for f, g in zip(filas, gotas)]))
    avisos.insert(0, f"Es {r['nombre']} con las gotas × {factor:g}.")
    return propuesta.model_copy(update={"advertencias": [*avisos, *propuesta.advertencias]})


# ---------- Recetario de referencia ----------


def usos_aceite(conexion: psycopg.Connection, entrada: UsosAceiteEntrada) -> UsosAceite:
    """Para qué lo recomienda la literatura, sus precauciones y cómo se diluye."""
    claves = nombres_del_recetario(conexion)
    aceite_id, parecidos = resolver_nombre(entrada.aceite, claves)
    if aceite_id is None:
        sugerencias = [n for n in (nombre_de_aceite(conexion, claves[k]) for k in parecidos) if n]
        return UsosAceite(encontrado=False, buscado=entrada.aceite, sugerencias=list(dict.fromkeys(sugerencias)))

    catalogo = conexion.execute("select dilucion_topica, fotosensible from catalogo where id = %s",
                                (aceite_id,)).fetchone()
    return UsosAceite(
        encontrado=True, buscado=entrada.aceite, id=aceite_id, nombre=nombre_de_aceite(conexion, aceite_id),
        afecciones=afecciones_de_aceite(conexion, aceite_id, 12),
        precauciones=precauciones_de_aceite(conexion, aceite_id),
        dilucion_topica=catalogo["dilucion_topica"] if catalogo else None,
        fotosensible=catalogo["fotosensible"] if catalogo else None,
        ml_en_inventario=round(ml_en_inventario(conexion, [aceite_id]).get(aceite_id, 0.0), 2),
    )


def afecciones_de_aceite(conexion: psycopg.Connection, aceite_id: str, limite: int) -> list[AfeccionMencionada]:
    """Para qué lo recomienda la literatura (usos sueltos y recetas), de la más citada a la menos."""
    filas = conexion.execute(
        "with refs as ("
        "  select afeccion_id, fuente_id from recetario.aceite_usos where aceite_id = %(id)s and afeccion_id is not null"
        "  union all"
        "  select ra.afeccion_id, r.fuente_id from recetario.receta_ingredientes ri"
        "  join recetario.recetas r on r.id = ri.receta_id"
        "  join recetario.receta_afecciones ra on ra.receta_id = r.id where ri.aceite_id = %(id)s)"
        " select a.nombre, a.delicada, count(distinct refs.fuente_id) as fuentes, count(*) as menciones"
        " from refs join recetario.afecciones a on a.id = refs.afeccion_id"
        " group by a.id order by fuentes desc, menciones desc, a.nombre limit %(limite)s",
        {"id": aceite_id, "limite": limite}).fetchall()
    return [AfeccionMencionada(afeccion=a["nombre"], fuentes=a["fuentes"], delicada=a["delicada"]) for a in filas]


def precauciones_de_aceite(conexion: psycopg.Connection, aceite_id: str,
                           grupos: set[str] | None = None) -> list[Precaucion]:
    """Una por grupo y nivel; con grupos, solo las de esos grupos más las que aplican a todos."""
    filas = conexion.execute(
        "select distinct on (grupo, nivel) grupo, nivel, razon, fuente_id from recetario.precauciones "
        "where aceite_id = %s order by grupo, nivel, fuente_id", (aceite_id,)).fetchall()
    return [Precaucion(grupo=p["grupo"], nivel=p["nivel"], razon=p["razon"], fuente=p["fuente_id"]) for p in filas
            if grupos is None or p["grupo"] in grupos | {"todos"}]


def seguridad_aceites(conexion: psycopg.Connection, entrada: SeguridadEntrada) -> SeguridadAceites:
    """Advertencias por aceite (para un grupo o todas) y si es fotosensible. Sin aceites: los que hay que cuidar
    en el grupo, de «evitar» a «precaución», o los fotosensibles si el grupo es «sol»."""
    grupos = GRUPOS_DE_RIESGO.get(entrada.grupo) if entrada.grupo else None
    if entrada.aceites:
        claves = nombres_del_recetario(conexion)
        ids, no_encontrados = [], []
        for nombre in entrada.aceites:
            aceite_id, _ = resolver_nombre(nombre, claves)
            if aceite_id is None:
                no_encontrados.append(nombre)
            elif aceite_id not in ids:
                ids.append(aceite_id)
    elif entrada.grupo == "sol":
        ids = [f["id"] for f in conexion.execute(
            "select id from catalogo where fotosensible is not null and vigente order by nombre")]
        no_encontrados = []
    else:
        ids = [f["aceite_id"] for f in conexion.execute(
            "select p.aceite_id from recetario.precauciones p join recetario.aceites a on a.id = p.aceite_id "
            "where p.grupo = any(%s) group by p.aceite_id, a.nombre "
            "order by bool_or(p.nivel = 'evitar') desc, a.nombre", (list(grupos),))]
        no_encontrados = []

    inventario = ml_en_inventario(conexion, ids)
    aceites = []
    for aceite_id in ids:
        catalogo = conexion.execute("select fotosensible, dilucion_topica from catalogo where id = %s",
                                    (aceite_id,)).fetchone()
        advertencias = [] if entrada.grupo == "sol" else precauciones_de_aceite(conexion, aceite_id, grupos)
        if not entrada.aceites and entrada.grupo != "sol":
            advertencias = [a for a in advertencias if a.grupo != "todos"]
        aceites.append(SeguridadAceite(
            aceite=nombre_de_aceite(conexion, aceite_id), advertencias=advertencias,
            fotosensible=catalogo["fotosensible"] if catalogo else None,
            dilucion_topica=catalogo["dilucion_topica"] if catalogo else None,
            ml_en_inventario=round(inventario.get(aceite_id, 0.0), 2)))
    return SeguridadAceites(grupo=entrada.grupo, lista_del_grupo=not entrada.aceites, aceites=aceites,
                            no_encontrados=no_encontrados)


def propiedades_receta(conexion: psycopg.Connection, entrada: BuscarRecetaEntrada) -> PropiedadesReceta:
    """Qué aporta cada aceite de una receta de Amaris según la literatura (sus afecciones más citadas)
    y cuáles de esas afecciones comparten dos o más aceites de la mezcla."""
    receta_id, sugerencias = resolver_o_sugerir(conexion, entrada.nombre, claves_de_recetas(conexion), "recetas")
    if receta_id is None:
        return PropiedadesReceta(encontrada=False, buscado=entrada.nombre, sugerencias=sugerencias)

    nombre = conexion.execute("select nombre from recetas where id = %s", (receta_id,)).fetchone()["nombre"]
    filas = conexion.execute(
        "select ri.aceite_id, ri.gotas, c.nombre, c.fotosensible from receta_ingredientes ri "
        "join catalogo c on c.id = ri.aceite_id where ri.receta_id = %s order by ri.gotas desc, c.nombre",
        (receta_id,)).fetchall()
    aceites = []
    por_afeccion: dict[str, list[str]] = defaultdict(list)
    delicadas = set()
    for f in filas:
        afecciones = afecciones_de_aceite(conexion, f["aceite_id"], AFECCIONES_POR_ACEITE)
        for a in afecciones:
            por_afeccion[a.afeccion].append(f["nombre"])
            if a.delicada:
                delicadas.add(a.afeccion)
        aceites.append(AceitePropiedades(
            aceite=f["nombre"], gotas=float(f["gotas"]), afecciones=afecciones,
            precauciones=precauciones_de_aceite(conexion, f["aceite_id"]), fotosensible=f["fotosensible"]))
    comunes = sorted(((a, nombres) for a, nombres in por_afeccion.items() if len(nombres) >= 2),
                     key=lambda par: (-len(par[1]), par[0]))
    return PropiedadesReceta(
        encontrada=True, buscado=entrada.nombre, nombre=nombre, aceites=aceites,
        comunes=[AfeccionComun(afeccion=a, aceites=nombres, delicada=a in delicadas) for a, nombres in comunes],
        delicada=bool(delicadas))


def nombre_de_aceite(conexion: psycopg.Connection, aceite_id: str) -> str | None:
    fila = conexion.execute("select nombre from catalogo where id = %(i)s union all "
                            "select nombre from recetario.aceites where id = %(i)s limit 1", {"i": aceite_id}).fetchone()
    return fila["nombre"] if fila else None


def singular_y_plural(texto: str) -> list[str]:
    """«verruga» → también «verrugas»; «dolores» → también «dolor» (las afecciones están en uno u otro)."""
    texto = texto.strip()
    variantes = [texto, f"{texto}s", f"{texto}es"]
    if texto.endswith("es"):
        variantes.append(texto[:-2])
    if texto.endswith("s"):
        variantes.append(texto[:-1])
    return variantes


def resolver_afeccion(conexion: psycopg.Connection, texto: str) -> tuple[dict | None, list[str]]:
    claves = nombres_de_afecciones(conexion)
    afeccion_id = next((claves[clave(v)] for v in singular_y_plural(texto) if clave(v) in claves), None)
    sugerencias = []
    if afeccion_id is None:
        afeccion_id, sugerencias = resolver_o_sugerir(conexion, texto, claves, "recetario.afecciones")
    if afeccion_id is None:
        return None, sugerencias
    fila = conexion.execute("select id, nombre, delicada from recetario.afecciones where id = %s",
                            (afeccion_id,)).fetchone()
    return fila, []


def aceites_para_afeccion(conexion: psycopg.Connection, entrada: AfeccionEntrada) -> AceitesParaAfeccion:
    """Aceites que más fuentes recomiendan para una afección, marcando cuáles tiene Pau."""
    afeccion, sugerencias = resolver_afeccion(conexion, entrada.afeccion)
    if afeccion is None:
        return AceitesParaAfeccion(encontrada=False, buscado=entrada.afeccion, sugerencias=sugerencias)

    filas = conexion.execute(
        "with refs as ("
        "  select aceite_id, fuente_id, false as es_receta from recetario.aceite_usos where afeccion_id = %(a)s"
        "  union all"
        "  select ri.aceite_id, r.fuente_id, true from recetario.receta_ingredientes ri"
        "  join recetario.recetas r on r.id = ri.receta_id"
        "  join recetario.receta_afecciones ra on ra.receta_id = r.id where ra.afeccion_id = %(a)s)"
        " select ac.id, ac.nombre, count(distinct refs.fuente_id) as fuentes, count(*) filter (where es_receta) as recetas"
        " from refs join recetario.aceites ac on ac.id = refs.aceite_id"
        " group by ac.id order by fuentes desc, recetas desc, ac.nombre limit %(n)s",
        {"a": afeccion["id"], "n": max(entrada.limite, 10)}).fetchall()
    inventario = ml_en_inventario(conexion, [f["id"] for f in filas])
    grupos = GRUPOS_POR_POBLACION.get(entrada.poblacion) if entrada.poblacion else None
    propias = conexion.execute(
        "select r.nombre from recetario.recetas r join recetario.receta_afecciones ra on ra.receta_id = r.id "
        f"where ra.afeccion_id = %s and r.fuente_id = 'AMARIS' and {NO_ES_PRESENTACION} order by r.nombre", (afeccion["id"],)).fetchall()
    return AceitesParaAfeccion(
        encontrada=True, buscado=entrada.afeccion, afeccion=afeccion["nombre"], delicada=afeccion["delicada"],
        poblacion=entrada.poblacion,
        aceites=[AceiteRecomendado(id=f["id"], nombre=f["nombre"], fuentes=f["fuentes"], recetas=f["recetas"],
                                   ml_en_inventario=round(inventario.get(f["id"], 0.0), 2),
                                   advertencias=precauciones_de_aceite(conexion, f["id"], grupos) if grupos else [])
                 for f in filas],
        recetas_amaris=[p["nombre"] for p in propias],
    )


def recetas_para_afeccion(conexion: psycopg.Connection, entrada: AfeccionEntrada) -> RecetasParaAfeccion:
    """Recetas del recetario para una afección: primero las de Amaris, luego las que Pau puede hacer con lo que tiene."""
    afeccion, sugerencias = resolver_afeccion(conexion, entrada.afeccion)
    if afeccion is None:
        return RecetasParaAfeccion(encontrada=False, buscado=entrada.afeccion, sugerencias=sugerencias)

    filtro = "and r.poblacion = %(p)s" if entrada.poblacion else ""
    recetas = conexion.execute(
        "select r.id, r.nombre, r.fuente_id, f.titulo, r.pagina, r.poblacion, r.forma, r.envase, r.instrucciones"
        " from recetario.recetas r join recetario.receta_afecciones ra on ra.receta_id = r.id"
        " join recetario.fuentes f on f.id = r.fuente_id"
        f" where ra.afeccion_id = %(a)s and {NO_ES_PRESENTACION} {filtro}", {"a": afeccion["id"], "p": entrada.poblacion}).fetchall()
    ids = [r["id"] for r in recetas]
    ingredientes: dict[str, list[dict]] = {i: [] for i in ids}
    for f in conexion.execute(
            "select ri.receta_id, ri.aceite_id, ac.nombre, ri.gotas, ri.partes from recetario.receta_ingredientes ri"
            " join recetario.aceites ac on ac.id = ri.aceite_id where ri.receta_id = any(%s)", (ids,)):
        ingredientes[f["receta_id"]].append(f)
    aceite_ids = sorted({i["aceite_id"] for lista in ingredientes.values() for i in lista})
    inventario = ml_en_inventario(conexion, aceite_ids)
    precauciones = [PrecaucionResuelta(aceite_id=p["aceite_id"], aceite=p["nombre"], grupo=p["grupo"], nivel=p["nivel"],
                                       fuente_id=p["fuente_id"])
                    for p in conexion.execute(
                        "select p.aceite_id, ac.nombre, p.grupo, p.nivel, p.fuente_id from recetario.precauciones p"
                        " join recetario.aceites ac on ac.id = p.aceite_id where p.aceite_id = any(%s)", (aceite_ids,))]

    resultado = []
    for r in recetas:
        lista = ingredientes[r["id"]]
        puede = bool(lista) and all(inventario.get(i["aceite_id"], 0) > 0 for i in lista)
        textos = [f"{i['nombre']} {cantidad(i['gotas'], 'gota')}" if i["gotas"] is not None
                  else f"{i['nombre']} {cantidad(i['partes'], 'parte')}" if i["partes"] is not None else i["nombre"]
                  for i in lista]
        receta = RecetaReferencia(
            id=r["id"], nombre=r["nombre"], fuente=r["titulo"], pagina=r["pagina"], poblacion=r["poblacion"],
            forma=r["forma"], envase=r["envase"], ingredientes=textos, instrucciones=r["instrucciones"],
            puedes_hacerla=puede,
            alertas=alertas_receta(r["poblacion"] or "adultos", [i["aceite_id"] for i in lista], precauciones),
        )
        orden = (r["fuente_id"] != "AMARIS", not puede, bool(receta.alertas), len(lista) < 2, r["nombre"])
        resultado.append((orden, receta))
    resultado.sort(key=lambda par: par[0])
    return RecetasParaAfeccion(encontrada=True, buscado=entrada.afeccion, afeccion=afeccion["nombre"],
                               delicada=afeccion["delicada"], total=len(resultado),
                               recetas=[receta for _, receta in resultado[:entrada.limite]])
