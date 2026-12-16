"""Bot de Telegram con comandos fijos (sin LLM). Solo responde a ALLOWED_CHAT_IDS.

Uso local (polling): uv run python -X utf8 -m amaris.bot
"""
import logging
import re
from dataclasses import dataclass
from datetime import date
from html import escape
from typing import Callable, get_args
from uuid import UUID

from pydantic import BaseModel, ValidationError
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler,
                          TypeHandler, filters)

from amaris.agente import atender, gasto_acumulado, historial_reciente, registrar_en_bitacora
from amaris.config import cargar_config
from amaris.db import conectar_lectura
from amaris.escritura import cancelar_propuesta, conectar_escritura, confirmar_propuesta, guardar_propuesta
from amaris.fechas import hoy, leer_fecha
from amaris.herramientas import (ENVASE_TOUCH, aceites_para_afeccion, alcanza_receta, buscar_aceite, buscar_receta,
                                 consultar_faltantes, consultar_precio, cotizar_mezcla, listar_clientes,
                                 pendientes_de_acomodar, proponer_acomodo, proponer_ajuste, proponer_cambio_envase,
                                 proponer_cliente, proponer_entrada_aceite, proponer_entrada_envase,
                                 proponer_lista_compra, proponer_receta, recetas_para_afeccion, usos_aceite)
from amaris.modelos import (AcomodarEntrada, AfeccionEntrada, Agenda, AjusteEntrada, AlcanzaEntrada,
                            BuscarAceiteEntrada, BuscarRecetaEntrada, CambiarEnvaseEntrada, ClienteEntrada,
                            ConsultarPrecioEntrada, CotizarEntrada, EntradaAceiteEntrada, EntradaEnvaseEntrada,
                            EstadoPedidoEntrada, ListaCompraEntrada, MezclaAccionEntrada, NuevaRecetaEntrada,
                            PedidoDetalle, PedidoEntrada, Poblacion, UsosAceiteEntrada)
from amaris.normalizar import clave
from amaris.pedidos import (agenda, detalle_pedido, proponer_accion_mezcla, proponer_estado_pedido,
                            proponer_mezcla_hecha, proponer_pedido)
from amaris.textos import (texto_aceites_para, texto_agenda, texto_alcance, texto_clientes, texto_cotizacion,
                           texto_detalle_pedido, texto_error_validacion, texto_faltantes, texto_precio,
                           texto_propuesta_accion_mezcla, texto_propuesta_acomodo, texto_propuesta_ajuste,
                           texto_propuesta_cliente, texto_propuesta_entrada, texto_propuesta_entrada_envase,
                           texto_propuesta_envase, texto_propuesta_estado, texto_propuesta_lista_compra,
                           texto_propuesta_mezcla_hecha, texto_propuesta_pedido, texto_propuesta_receta, texto_receta,
                           texto_recetas_para, texto_stock, texto_usos)

LIMITE_TELEGRAM = 4000
POBLACIONES = set(get_args(Poblacion))


@dataclass
class Comando:
    nombre: str
    argumento: str
    ejemplo: str
    descripcion: str
    entrada: type[BaseModel]
    campo: str
    herramienta: Callable
    texto: Callable


COMANDOS = [
    Comando("stock", "aceite", "lavanda", "cuánto tienes de un aceite",
            BuscarAceiteEntrada, "nombre", buscar_aceite, texto_stock),
    Comando("precio", "producto", "digestzen", "precio con y sin membresía y PV",
            ConsultarPrecioEntrada, "producto", consultar_precio, texto_precio),
    Comando("receta", "receta", "mazamitla", "gotas, costo, precio y si te alcanza",
            BuscarRecetaEntrada, "nombre", buscar_receta, texto_receta),
    Comando("usos", "aceite", "lavanda", "para qué se recomienda y sus precauciones",
            UsosAceiteEntrada, "aceite", usos_aceite, texto_usos),
    Comando("para", "afección", "insomnio", "qué aceites se recomiendan y cuáles tienes",
            AfeccionEntrada, "afeccion", aceites_para_afeccion, texto_aceites_para),
    Comando("recetas", "afección", "insomnio", "recetas del recetario (puedes agregar: niños, embarazo…)",
            AfeccionEntrada, "afeccion", recetas_para_afeccion, texto_recetas_para),
]

AYUDA = ("<b>Amaris Pociones</b>\nPuedes escribirme normal (ej. «¿cuánto cuesta un DigestZen?») "
         "o usar comandos:\n\n") + "\n".join(
    f"/{c.nombre} <i>{c.argumento}</i> — {c.descripcion} (ej. /{c.nombre} {c.ejemplo})" for c in COMANDOS
) + ("\n/alcanza <i>receta cantidad</i> — ¿te alcanza para hacer varias? (ej. /alcanza apapacho 3)"
     "\n/vial <i>aceite ml</i> · /touch <i>aceite</i> — un aceite solo: gotas, costo y precio (ej. /vial eucalipto 1)"
     "\n/cotizar <i>aceite gotas, …</i> [en envase] — costo y precio de una mezcla libre "
     "(ej. /cotizar lavanda 20 · /cotizar lavanda 10, menta 5 en vial 5 ml)"
     "\n/entrada <i>qué llegó</i> — registra una compra (ej. /entrada lavanda 15 ml x2 · /entrada R10Ca 24)"
     "\n/acomodar [aceite] — pasa a su caja un aceite que solo está en caja5"
     "\n/ajuste <i>frasco ml</i> — conteo físico (ej. /ajuste F062 3) · /vacio <i>frasco</i> — se acabó"
     "\n/cliente <i>nombre, notas</i> — registra un cliente nuevo · /clientes — la lista"
     "\n/apunta <i>producto</i> — a la lista de compras (ej. /apunta aceite de ricino) · /comprado <i>producto</i> — tacharlo"
     "\n/pedido <i>clienta: mezclas; entrega …</i> — registra un pedido "
     "(ej. /pedido Ana: 2 Dormir, 1 Psoriasis a 150; entrega viernes; por confirmar)"
     "\n/venta <i>clienta: mezclas; efectivo</i> — venta ya entregada: descuenta inventario al confirmar"
     "\n/pedidos — mezclas por hacer, por entregar, por cobrar y por confirmar (con botones)"
     "\n/pedido P001 — detalle de un pedido: entrega o cancela mezclas sueltas"
     "\n/faltantes — aceites y envases que se están acabando"
     "\n/nocomprar <i>envase</i> — ya no lo compras: deja de salir en faltantes (pide confirmación)"
     "\n/sicomprar <i>envase</i> — lo vuelves a comprar (pide confirmación)"
     "\n/ayuda — este mensaje")


def partir(texto: str) -> list[str]:
    """Telegram acepta hasta 4096 caracteres por mensaje: corta entre párrafos."""
    partes, actual = [], ""
    for parrafo in texto.split("\n\n"):
        if actual and len(actual) + len(parrafo) + 2 > LIMITE_TELEGRAM:
            partes.append(actual)
            actual = parrafo
        else:
            actual = f"{actual}\n\n{parrafo}" if actual else parrafo
    partes.append(actual)
    return partes


async def responder(mensaje, texto: str):
    for parte in partir(texto):
        await mensaje.reply_text(parte, parse_mode=ParseMode.HTML)


def consultar(context: ContextTypes.DEFAULT_TYPE, herramienta: Callable, *argumentos):
    """Corre una herramienta de solo lectura con su propia conexión."""
    with conectar_lectura(context.bot_data["database_url"]) as conexion:
        return herramienta(conexion, *argumentos)


async def pedir_confirmacion(mensaje, context: ContextTypes.DEFAULT_TYPE, tipo: str, propuesta: BaseModel,
                             texto: str):
    """Guarda la propuesta como pendiente y la muestra con ✅ Confirmar / ❌ Cancelar."""
    with conectar_escritura(context.bot_data["database_url"]) as conexion:
        propuesta_id = guardar_propuesta(conexion, mensaje.chat.id, tipo, propuesta.model_dump(mode="json"))
    botones = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Confirmar", callback_data=f"confirmar:{propuesta_id}"),
        InlineKeyboardButton("❌ Cancelar", callback_data=f"cancelar:{propuesta_id}"),
    ]])
    await mensaje.reply_text(texto, parse_mode=ParseMode.HTML, reply_markup=botones)


async def mostrar_o_confirmar(mensaje, context: ContextTypes.DEFAULT_TYPE, tipo: str, propuesta: BaseModel,
                              texto: str, confirmable: bool):
    """Si la propuesta se puede aplicar pide ✅/❌; si no (un error, falta un dato), solo muestra el texto."""
    if confirmable:
        await pedir_confirmacion(mensaje, context, tipo, propuesta, texto)
    else:
        await responder(mensaje, texto)


def botones_de_opciones(opciones: list[str], ids: list[str], datos: Callable[[str], str]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(o[:60], callback_data=datos(i))] for o, i in zip(opciones, ids)])


def argumentos(comando: Comando, palabras: list[str]) -> dict:
    datos = {}
    if comando.entrada is AfeccionEntrada and len(palabras) > 1 and palabras[-1].lower() in POBLACIONES:
        datos["poblacion"] = palabras.pop().lower()
    datos[comando.campo] = " ".join(palabras).strip()[:80]
    return datos


def manejador(comando: Comando):
    async def atender(update: Update, context: ContextTypes.DEFAULT_TYPE):
        datos = argumentos(comando, list(context.args))
        if not datos[comando.campo]:
            await update.message.reply_text(f"Dime qué {comando.argumento}, por ejemplo: /{comando.nombre} "
                                            f"{comando.ejemplo}")
            return
        resultado = consultar(context, comando.herramienta, comando.entrada(**datos))
        await responder(update.message, comando.texto(resultado))
    return atender


def parsear_cotizacion(texto: str) -> tuple[list[dict], str | None, list[str]]:
    """«lavanda 10, menta 5 en vial 5 ml» → ([{aceite, gotas}…], envase, partes sin número).

    Acepta «20 lavanda» o «lavanda 20». Lo que no trae exactamente un número se regresa aparte para avisar,
    nunca se descarta en silencio.
    """
    envase = None
    if " en " in f" {texto} ":
        texto, _, envase = f" {texto} ".rpartition(" en ")
        envase = envase.strip() or None
    ingredientes, ignoradas = [], []
    for parte in re.split(r",|;| y | \+ ", texto):
        palabras = parte.split()
        numeros = [p for p in palabras if re.fullmatch(r"\d+([.,]\d+)?", p)]
        if not palabras:
            continue
        if len(numeros) != 1:
            ignoradas.append(parte.strip())
            continue
        nombre = " ".join(p for p in palabras if p != numeros[0])
        nombre = re.sub(r"^(gotas?\s+)?(de\s+)?", "", nombre.strip(), flags=re.IGNORECASE)
        nombre = re.sub(r"\s+gotas?$", "", nombre, flags=re.IGNORECASE).strip()
        if nombre:
            ingredientes.append({"aceite": nombre, "gotas": float(numeros[0].replace(",", "."))})
        else:
            ignoradas.append(parte.strip())
    if not ingredientes and len(ignoradas) == 1 and not re.search(r"\d", ignoradas[0]):
        return [{"aceite": ignoradas[0]}], envase, []
    return ingredientes, envase, ignoradas


def aviso_ignoradas(ignoradas: list[str]) -> str:
    return ("No entendí: " + ", ".join(f"«{escape(i)}»" for i in ignoradas)
            + ". Cada aceite lleva sus gotas, ej. «lavanda 10, menta 5».")


def parsear_alcanza(texto: str) -> dict:
    """«apapacho 3» · «3 apapacho» · «apapacho x3» · «apapacho» (= 1). «Naranja vial 1 ml» no se toma como cantidad."""
    texto = texto.strip()
    if m := re.fullmatch(r"(\d+)\s*x?\s+(.+)", texto, re.IGNORECASE):
        return {"receta": m.group(2).strip(), "cantidad": int(m.group(1))}
    if m := re.fullmatch(r"(.+?)\s+x?\s*(\d+)", texto, re.IGNORECASE):
        if not re.search(r"\b(vial|roll on)$", m.group(1), re.IGNORECASE):
            return {"receta": m.group(1).strip(), "cantidad": int(m.group(2))}
    return {"receta": texto, "cantidad": 1}


async def alcanza(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = parsear_alcanza(" ".join(context.args))
    if not datos["receta"]:
        await update.message.reply_text("Dime la receta y cuántas, por ejemplo: /alcanza apapacho 3")
        return
    resultado = consultar(context, alcanza_receta, AlcanzaEntrada(receta=datos["receta"][:80], cantidad=datos["cantidad"]))
    await responder(update.message, texto_alcance(resultado))


def parsear_presentacion(texto: str, presentacion: str) -> dict:
    """/vial «eucalipto 1» · «lavanda 2 ml» · «menta» (pregunta el tamaño) · /touch «lavanda»."""
    texto = re.sub(r"\s+", " ", texto).strip()
    if presentacion == "touch":
        return {"aceite": texto, "envase": ENVASE_TOUCH}
    envase = "vial"
    if m := re.search(r"\s(\d+)\s*(?:ml)?$", f" {texto}", re.IGNORECASE):
        envase = f"vial {m.group(1)} ml"
        texto = f" {texto}"[:m.start()].strip()
    return {"aceite": texto, "envase": envase}


def entrada_cotizar(ingredientes: list[dict], envase: str | None) -> CotizarEntrada:
    """Un aceite sin gotas es un aceite solo (vial o Touch); si no, es una mezcla."""
    extra = {"envase": envase} if envase else {}
    if len(ingredientes) == 1 and "gotas" not in ingredientes[0]:
        return CotizarEntrada(aceite_solo=ingredientes[0]["aceite"], **extra)
    return CotizarEntrada(ingredientes=ingredientes, **extra)


def parsear_ajuste(texto: str) -> dict | None:
    """«F062 3» · «lavanda 2.5 ml» → {frasco, ml}. None si no trae los ml al final."""
    m = re.fullmatch(r"(.+?)\s+(\d+(?:[.,]\d+)?)\s*(?:ml)?", texto.strip(), re.IGNORECASE)
    if not m:
        return None
    return {"frasco": m.group(1).strip()[:60], "ml": float(m.group(2).replace(",", "."))}


async def mostrar_ajuste(mensaje, context: ContextTypes.DEFAULT_TYPE, propuesta):
    if propuesta.opcion_ids:
        accion = "vacio" if propuesta.vaciar else f"{propuesta.ml_nuevo:g}"
        botones = botones_de_opciones(propuesta.opciones, propuesta.opcion_ids, lambda i: f"ajuste:{i}:{accion}")
        await mensaje.reply_text(texto_propuesta_ajuste(propuesta), parse_mode=ParseMode.HTML, reply_markup=botones)
        return
    await mostrar_o_confirmar(mensaje, context, "ajuste", propuesta, texto_propuesta_ajuste(propuesta),
                              propuesta.valida)


async def ajuste(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = parsear_ajuste(" ".join(context.args))
    if datos is None:
        await update.message.reply_text("Dime el frasco (o el aceite) y cuántos ml le quedan, ej. /ajuste F062 3 "
                                        "o /ajuste lavanda 2.5")
        return
    await mostrar_ajuste(update.message, context, consultar(context, proponer_ajuste, AjusteEntrada(**datos)))


async def vacio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = " ".join(context.args).strip()[:60]
    if not texto:
        await update.message.reply_text("Dime qué frasco se acabó, ej. /vacio F039 o /vacio digestzen")
        return
    propuesta = consultar(context, proponer_ajuste, AjusteEntrada(frasco=texto, ml=0, vaciar=True))
    await mostrar_ajuste(update.message, context, propuesta)


def presentacion_de(nombre: str):
    """/vial y /touch: un aceite solo, sin receta. El código pone las gotas."""
    async def atender(update: Update, context: ContextTypes.DEFAULT_TYPE):
        datos = parsear_presentacion(" ".join(context.args), nombre)
        if not datos["aceite"]:
            ejemplo = "/vial eucalipto 1" if nombre == "vial" else "/touch lavanda"
            await update.message.reply_text(f"Dime el aceite, por ejemplo: {ejemplo}")
            return
        entrada = CotizarEntrada(aceite_solo=datos["aceite"][:60], envase=datos["envase"])
        await responder(update.message, texto_cotizacion(consultar(context, cotizar_mezcla, entrada)))
    return atender


async def cotizar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ingredientes, envase, ignoradas = parsear_cotizacion(" ".join(context.args))
    if ignoradas:
        await update.message.reply_text(aviso_ignoradas(ignoradas), parse_mode=ParseMode.HTML)
        return
    if not ingredientes:
        await update.message.reply_text("Dime aceites y gotas, por ejemplo:\n/cotizar lavanda 20\n"
                                        "/cotizar lavanda 10, menta 5 en vial 5 ml")
        return
    resultado = consultar(context, cotizar_mezcla, entrada_cotizar(ingredientes, envase))
    await responder(update.message, texto_cotizacion(resultado))


def parsear_entrada(texto: str) -> dict:
    """«lavanda 15 ml x2» · «2 lavanda» · «R10Ca 24» · «roll on 10 ml café 24»."""
    resto = texto.strip()
    cantidad = None
    if m := re.search(r"\bx\s*(\d+)\b", resto, re.IGNORECASE):
        cantidad = int(m.group(1))
        resto = (resto[:m.start()] + resto[m.end():]).strip()
    numero = None
    if m := re.search(r"(?:^|\s)(\d+)$", resto):
        numero = int(m.group(1))
        resto = resto[:m.start()].strip()
    elif m := re.match(r"^(\d+)\s+(?!ml\b)", resto, re.IGNORECASE):
        numero = int(m.group(1))
        resto = resto[m.end():].strip()
    ml = None
    sin_ml = resto
    if m := re.search(r"(\d+(?:[.,]\d+)?)\s*ml\b", resto, re.IGNORECASE):
        ml = float(m.group(1).replace(",", "."))
        sin_ml = (resto[:m.start()] + resto[m.end():]).strip()
    return {"aceite": re.sub(r"\s+", " ", sin_ml).strip(" ,"), "ml": ml, "cantidad": cantidad, "numero": numero,
            "envase": resto}


async def entrada(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = parsear_entrada(" ".join(context.args))
    if not datos["aceite"] and not datos["envase"]:
        await update.message.reply_text("Dime qué llegó, por ejemplo:\n/entrada lavanda 15 ml x2\n/entrada R10Ca 24")
        return
    with conectar_lectura(context.bot_data["database_url"]) as conexion:
        propuesta = proponer_entrada_aceite(conexion, EntradaAceiteEntrada(
            aceite=datos["aceite"][:60] or "?", ml_frasco=datos["ml"],
            cantidad=min(datos["cantidad"] or datos["numero"] or 1, 20)))
        propuesta_envase = None
        if not propuesta.encontrado and (datos["numero"] or datos["cantidad"]):
            propuesta_envase = proponer_entrada_envase(conexion, EntradaEnvaseEntrada(
                envase=datos["envase"][:60], piezas=datos["numero"] or datos["cantidad"]))
    if propuesta.encontrado:
        await mostrar_o_confirmar(update.message, context, "entrada", propuesta, texto_propuesta_entrada(propuesta),
                                  propuesta.ml_frasco is not None)
        return
    if propuesta_envase and propuesta_envase.encontrado:
        await pedir_confirmacion(update.message, context, "entrada_envase", propuesta_envase,
                                 texto_propuesta_entrada_envase(propuesta_envase))
        return
    if propuesta_envase and propuesta_envase.opcion_ids:
        botones = botones_de_opciones(propuesta_envase.opciones, propuesta_envase.opcion_ids,
                                      lambda i: f"entrada:{i}:{propuesta_envase.piezas}")
        await update.message.reply_text(f"¿De cuál envase llegaron {propuesta_envase.piezas}?", reply_markup=botones)
        return
    await responder(update.message, texto_propuesta_entrada(propuesta) +
                    "\nSi es un envase, escribe su código y las piezas, ej. /entrada R10Ca 24")


async def cliente(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/cliente Ana López, le gustan los cítricos → nombre antes de la primera coma, notas después."""
    nombre, _, notas = " ".join(context.args).strip().partition(",")
    if len(nombre.strip()) < 2:
        await update.message.reply_text("Dime el nombre, por ejemplo:\n/cliente Ana López, le gustan los cítricos")
        return
    propuesta = consultar(context, proponer_cliente, ClienteEntrada(nombre=nombre.strip()[:80], notas=notas.strip()[:300]))
    await pedir_confirmacion(update.message, context, "cliente", propuesta, texto_propuesta_cliente(propuesta))


def parsear_lista(texto: str) -> dict:
    """«aceite de ricino» · «2 roll on café» · «lavanda x2» → {producto, cantidad}."""
    texto = re.sub(r"\s+", " ", texto).strip()
    cantidad = 1
    if m := re.fullmatch(r"(\d+)\s+(.+)", texto):
        cantidad, texto = int(m.group(1)), m.group(2)
    elif m := re.fullmatch(r"(.+?)\s+x\s*(\d+)", texto, re.IGNORECASE):
        texto, cantidad = m.group(1), int(m.group(2))
    return {"producto": texto[:80], "cantidad": cantidad}


def lista_compra(accion: str):
    """/apunta y /comprado: agregar a la lista de compras o tacharlo. Piden confirmación."""
    async def atender(update: Update, context: ContextTypes.DEFAULT_TYPE):
        datos = parsear_lista(" ".join(context.args))
        if len(datos["producto"]) < 2:
            ejemplo = "/apunta aceite de ricino" if accion == "agregar" else "/comprado ricino"
            await update.message.reply_text(f"Dime qué, por ejemplo: {ejemplo}")
            return
        propuesta = consultar(context, proponer_lista_compra, ListaCompraEntrada(**datos, accion=accion))
        await mostrar_o_confirmar(update.message, context, "lista_compra", propuesta,
                                  texto_propuesta_lista_compra(propuesta), propuesta.valida)
    return atender


async def clientes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await responder(update.message, texto_clientes(consultar(context, listar_clientes)))


async def acomodar_frasco(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = " ".join(context.args).strip()[:60]
    if texto:
        await mostrar_acomodo(update.message, context, consultar(context, proponer_acomodo, AcomodarEntrada(aceite=texto)))
        return
    pendientes = consultar(context, pendientes_de_acomodar)
    if not pendientes:
        await update.message.reply_text("🟢 Todos tus aceites tienen su lugar en las cajas 1 a 4.")
        return
    botones = botones_de_opciones(pendientes, pendientes, lambda n: f"acomodar:{n[:50]}")
    await update.message.reply_text("Estos aceites solo están en caja5. ¿Cuál acomodo?", reply_markup=botones)


async def mostrar_acomodo(mensaje, context, propuesta):
    await mostrar_o_confirmar(mensaje, context, "acomodo", propuesta, texto_propuesta_acomodo(propuesta),
                              bool(propuesta.frasco_id and propuesta.a_posicion))


# ---------- Texto libre (LLM) ----------


async def conversar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mensajes sin «/»: el LLM elige herramientas; los textos y propuestas los arma el código."""
    config = context.bot_data["config"]
    texto = (update.message.text or "").strip()[:1000]
    if not texto:
        return
    if not config.openai_api_key:
        await update.message.reply_text("Por ahora solo entiendo comandos. Escribe /ayuda para verlos.")
        return
    with conectar_lectura(config.database_url) as conexion:
        gastado = gasto_acumulado(conexion)
        historial = historial_reciente(conexion, update.effective_chat.id)
    if gastado >= config.llm_max_usd:
        await update.message.reply_text(f"Se alcanzó el tope de gasto del modelo (US${config.llm_max_usd:.2f}). "
                                        "Los comandos con / siguen funcionando: /ayuda")
        return
    await update.message.chat.send_action(ChatAction.TYPING)
    resultado, error = None, None
    try:
        with conectar_lectura(config.database_url) as conexion:
            resultado = atender(conexion, config, texto, historial)
    except Exception as falla:
        error = f"{type(falla).__name__}: {falla}"
        logging.exception("Falló el agente")
    finally:
        with conectar_escritura(config.database_url) as conexion:
            registrar_en_bitacora(conexion, update.effective_chat.id, texto, config, resultado, error)
    if resultado is None:
        await update.message.reply_text("Algo falló al entender tu mensaje. Intenta de nuevo o usa un comando (/ayuda).")
        return
    for parte in resultado.textos:
        await responder(update.message, parte)
    for nombre, salida, texto_vista in resultado.interactivas:
        if nombre == "ver_pedidos":
            await enviar_agenda(update.message, salida)
        elif nombre == "ver_pedido":
            await enviar_detalle(update.message, salida)
        else:
            await responder(update.message, texto_vista)
    for tipo, propuesta, texto_propuesta in resultado.propuestas:
        await pedir_confirmacion(update.message, context, tipo, propuesta, texto_propuesta)


# ---------- Recetas nuevas ----------


def parsear_nueva_receta(texto: str) -> dict:
    """«Calma: lavanda 10, cedro 5 en R10Ca; precio 180»."""
    nombre, dos_puntos, resto = texto.partition(":")
    if not dos_puntos or len(nombre.strip()) < 2:
        return {"error": "Ponle nombre antes de los dos puntos, ej. /nuevareceta Calma: lavanda 10, cedro 5"}
    mezcla, _, opciones = resto.partition(";")
    precio = None
    if opciones.strip():
        m = re.fullmatch(r"\s*precio\s*\$?\s*(\d+(?:[.,]\d+)?)\s*", opciones, re.IGNORECASE)
        if not m:
            return {"error": f"No entendí «{opciones.strip()}». Después del «;» va: precio 180"}
        precio = float(m.group(1).replace(",", "."))
    ingredientes, envase, ignoradas = parsear_cotizacion(mezcla)
    if ignoradas or any("gotas" not in i for i in ingredientes):
        return {"error": aviso_ignoradas(ignoradas or [i["aceite"] for i in ingredientes])
                + " Un aceite solo en vial o Touch no es receta: cotízalo con /vial o /touch."}
    if not ingredientes:
        return {"error": "Dime aceites y gotas, ej. /nuevareceta Calma: lavanda 10, cedro 5 en R10Ca"}
    datos = {"nombre": nombre.strip()[:60], "ingredientes": ingredientes, "precio_fijo": precio}
    if envase:
        datos["envase"] = envase
    return datos


async def nueva_receta(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = parsear_nueva_receta(" ".join(context.args))
    if "error" in datos:
        await update.message.reply_text(datos["error"], parse_mode=ParseMode.HTML)
        return
    propuesta = consultar(context, proponer_receta, NuevaRecetaEntrada(**datos))
    await mostrar_o_confirmar(update.message, context, "receta", propuesta, texto_propuesta_receta(propuesta),
                              propuesta.valida)


# ---------- Pedidos ----------


def parsear_pedido(texto: str, referencia: date) -> dict:
    """«Ana: 2 Dormir, Psoriasis a 150; entrega 25/11; por confirmar; nota sin lavanda»."""
    cliente, dos_puntos, resto = texto.partition(":")
    if not dos_puntos:
        return {"error": "Separa a la clienta con dos puntos, ej. /pedido Ana: 2 Dormir; entrega viernes"}
    partes = [p.strip() for p in resto.split(";") if p.strip()]
    datos = {"cliente": cliente.strip(), "mezclas": [], "fecha_entrega": None, "por_confirmar": False, "nota": None}
    for parte in partes[1:]:
        minusculas = parte.lower()
        if minusculas.startswith(("entrega", "para")):
            texto_fecha = re.sub(r"^(entrega|para)\s*(el\s+)?", "", parte, flags=re.IGNORECASE).strip()
            fecha = leer_fecha(texto_fecha, referencia)
            if fecha is None:
                return {"error": f"No entendí la fecha «{texto_fecha}». Usa por ejemplo 25/11, 25 nov, viernes o mañana."}
            datos["fecha_entrega"] = fecha
        elif minusculas.replace(" ", "") in ("porconfirmar", "sinconfirmar"):
            datos["por_confirmar"] = True
        elif minusculas.startswith("nota"):
            datos["nota"] = parte[4:].strip(" :")[:300] or None
        else:
            return {"error": f"No entendí «{parte}». Después del «;» van: entrega …, por confirmar o nota …"}
    for item in re.split(r",| y ", partes[0] if partes else ""):
        m = re.fullmatch(r"\s*(?:(\d+)\s*(?:x\s*)?)?(.+?)(?:\s+x\s*(\d+))?(?:\s+(?:a|en)\s+\$?\s*(\d+(?:[.,]\d+)?))?\s*",
                         item, re.IGNORECASE)
        if not m or not m.group(2).strip():
            continue
        cantidad = int(m.group(1) or m.group(3) or 1)
        precio = float(m.group(4).replace(",", ".")) if m.group(4) else None
        datos["mezclas"].append({"receta": m.group(2).strip(), "cantidad": cantidad, "precio_unitario": precio})
    if not datos["mezclas"]:
        return {"error": "Dime qué lleva, ej. /pedido Ana: 2 Dormir, 1 Psoriasis; entrega viernes"}
    return datos


def parsear_venta(texto: str, referencia: date) -> dict:
    """«Ana: 2 Dormir a 150; efectivo; nota …» → como un pedido, entregado hoy, con el método de pago si se dijo."""
    partes = texto.split(";")
    metodo, resto = None, [partes[0]]
    for parte in partes[1:]:
        if clave(parte) in ("efectivo", "transferencia"):
            metodo = clave(parte)
        else:
            resto.append(parte)
    datos = parsear_pedido(";".join(resto), referencia)
    if "error" in datos:
        return datos
    return {**datos, "fecha_entrega": referencia, "por_confirmar": False, "vendido": True, "metodo_pago": metodo}


async def mostrar_pedido(mensaje, context: ContextTypes.DEFAULT_TYPE, tipo: str, datos: dict):
    """/pedido y /venta: arma la propuesta y pide confirmación si no tiene errores."""
    propuesta = consultar(context, proponer_pedido, PedidoEntrada(**datos))
    await mostrar_o_confirmar(mensaje, context, tipo, propuesta, texto_propuesta_pedido(propuesta, hoy()),
                              propuesta.valida)


async def venta(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = " ".join(context.args).strip()
    if not texto:
        await update.message.reply_text("Así se registra una venta ya entregada:\n/venta Ana: 2 Dormir a 150; efectivo\n"
                                        "Se descuenta del inventario al confirmar.")
        return
    datos = parsear_venta(texto, hoy())
    if "error" in datos:
        await update.message.reply_text(datos["error"].replace("/pedido", "/venta"))
        return
    await mostrar_pedido(update.message, context, "venta", datos)


async def pedido(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = " ".join(context.args).strip()
    if not texto:
        await update.message.reply_text(
            "Así se registra un pedido:\n/pedido Ana: 2 Dormir, 1 Psoriasis a 150; entrega viernes\n"
            "Opcional después de «;»: por confirmar · nota …")
        return
    if re.fullmatch(r"[Pp]\d+", texto):
        await ver_pedido(update.message, context, texto.upper())
        return
    datos = parsear_pedido(texto, hoy())
    if "error" in datos:
        await update.message.reply_text(datos["error"])
        return
    await mostrar_pedido(update.message, context, "pedido", datos)


def mensajes_agenda(resultado: Agenda) -> list[tuple[str, InlineKeyboardMarkup | None]]:
    """El texto de la agenda y, aparte, los botones para marcar lo hecho, entregado, cobrado y confirmado."""
    mensajes: list[tuple[str, InlineKeyboardMarkup | None]] = [(texto_agenda(resultado, hoy()), None)]
    if resultado.por_hacer:
        botones = [[InlineKeyboardButton(f"✅ {m.cantidad} {m.receta} · {m.cliente} ({m.pedido_id})"[:60],
                                         callback_data=f"hecha:{m.mezcla_id}")] for m in resultado.por_hacer[:15]]
        mensajes.append(("¿Ya hiciste alguna mezcla?", InlineKeyboardMarkup(botones)))
    filas = []
    for p in resultado.por_entregar[:10]:
        filas.append([InlineKeyboardButton(f"📦 Entregué todo {p.id}"[:60], callback_data=f"estado:{p.id}:entregado"),
                      InlineKeyboardButton(f"🔎 Ver {p.id} · {p.cliente}"[:60], callback_data=f"ver:{p.id}")])
    for p in resultado.por_cobrar[:10]:
        filas.append([InlineKeyboardButton(f"💵 {p.id} efectivo", callback_data=f"estado:{p.id}:pagado:efectivo"),
                      InlineKeyboardButton(f"🏦 {p.id} transferencia", callback_data=f"estado:{p.id}:pagado:transferencia")])
    for p in resultado.por_confirmar[:10]:
        filas.append([InlineKeyboardButton(f"👍 Confirmó {p.id} · {p.cliente}"[:60],
                                           callback_data=f"estado:{p.id}:confirmar"),
                      InlineKeyboardButton(f"🗑️ Cancelar {p.id}", callback_data=f"estado:{p.id}:cancelar")])
    if filas:
        mensajes.append(("Entregas, cobros y confirmaciones:", InlineKeyboardMarkup(filas)))
    return mensajes


async def pedidos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await enviar_agenda(update.message, consultar(context, agenda))


async def enviar_agenda(mensaje, resultado: Agenda):
    for texto, botones in mensajes_agenda(resultado):
        await mensaje.reply_text(texto, parse_mode=ParseMode.HTML, reply_markup=botones)


async def ver_pedido(mensaje, context: ContextTypes.DEFAULT_TYPE, pedido_id: str):
    await enviar_detalle(mensaje, consultar(context, detalle_pedido, pedido_id))


async def enviar_detalle(mensaje, detalle: PedidoDetalle):
    """Detalle del pedido con botones por mezcla (hecha, entregada, cancelar) y del pedido (pago, confirmar,
    entregar todo, cancelar todo)."""
    filas = []
    if detalle.encontrado and detalle.estado != "cancelado":
        for m in detalle.mezclas:
            if m.cancelada or m.entregada:
                continue
            if m.hecha:
                filas.append([InlineKeyboardButton(f"📦 Entregué {m.cantidad} {m.receta}"[:60],
                                                   callback_data=f"mezcla:{m.id}:entregar")])
            else:
                filas.append([InlineKeyboardButton(f"✅ Hice {m.cantidad} {m.receta}"[:60], callback_data=f"hecha:{m.id}"),
                              InlineKeyboardButton(f"🗑️ Cancelar {m.receta}"[:60], callback_data=f"mezcla:{m.id}:cancelar")])
        fila_pedido = []
        if detalle.estado == "por_confirmar":
            fila_pedido.append(InlineKeyboardButton("👍 Confirmó", callback_data=f"estado:{detalle.id}:confirmar"))
        if not detalle.pagado:
            fila_pedido += [InlineKeyboardButton("💵 Efectivo", callback_data=f"estado:{detalle.id}:pagado:efectivo"),
                            InlineKeyboardButton("🏦 Transferencia",
                                                 callback_data=f"estado:{detalle.id}:pagado:transferencia")]
        if fila_pedido:
            filas.append(fila_pedido)
        filas.append([InlineKeyboardButton("🗑️ Cancelar todo el pedido", callback_data=f"estado:{detalle.id}:cancelar")])
    await mensaje.reply_text(texto_detalle_pedido(detalle, hoy()), parse_mode=ParseMode.HTML,
                             reply_markup=InlineKeyboardMarkup(filas) if filas else None)


async def cancelar_o_aplicar(consulta, context: ContextTypes.DEFAULT_TYPE, tipo: str, propuesta, texto: str):
    """Cancelar pide confirmación; entregar, pagar y confirmar se aplican al tocar el botón."""
    if not propuesta.valida:
        await responder(consulta.message, texto)
    elif propuesta.accion == "cancelar":
        await pedir_confirmacion(consulta.message, context, tipo, propuesta, texto)
    else:
        await aplicar_al_tocar(consulta, context, tipo, propuesta)


async def boton_pedido(consulta, context: ContextTypes.DEFAULT_TYPE, accion: str, resto: str):
    """«hecha:<id>» y las cancelaciones piden confirmación; pagos, entregas y confirmaciones se aplican al tocar
    el botón (el botón es la confirmación) y quedan registrados en propuestas."""
    if accion == "ver":
        await ver_pedido(consulta.message, context, resto)
    elif accion == "hecha":
        propuesta = consultar(context, proponer_mezcla_hecha, int(resto))
        await mostrar_o_confirmar(consulta.message, context, "mezcla_hecha", propuesta,
                                  texto_propuesta_mezcla_hecha(propuesta), propuesta.valida)
    elif accion == "mezcla":
        mezcla_id, _, nombre_accion = resto.partition(":")
        propuesta = consultar(context, proponer_accion_mezcla,
                              MezclaAccionEntrada(mezcla_id=int(mezcla_id), accion=nombre_accion))
        await cancelar_o_aplicar(consulta, context, "mezcla_estado", propuesta, texto_propuesta_accion_mezcla(propuesta))
    else:
        pedido_id, _, resto = resto.partition(":")
        nombre_accion, _, metodo = resto.partition(":")
        propuesta = consultar(context, proponer_estado_pedido, EstadoPedidoEntrada(
            pedido_id=pedido_id, accion=nombre_accion, metodo_pago=metodo or None))
        await cancelar_o_aplicar(consulta, context, "pedido_estado", propuesta, texto_propuesta_estado(propuesta))


async def aplicar_al_tocar(consulta, context: ContextTypes.DEFAULT_TYPE, tipo: str, propuesta: BaseModel):
    """Para cambios de estado que el propio botón confirma: se guardan como propuesta y se aplican de inmediato."""
    with conectar_escritura(context.bot_data["database_url"]) as conexion:
        propuesta_id = guardar_propuesta(conexion, consulta.message.chat.id, tipo, propuesta.model_dump(mode="json"))
        resultado = confirmar_propuesta(conexion, propuesta_id, consulta.message.chat.id)
    await consulta.message.reply_text(("✅ " if resultado.aplicada else "ℹ️ ") + escape(resultado.mensaje),
                                      parse_mode=ParseMode.HTML)


async def proponer_envase(mensaje, context: ContextTypes.DEFAULT_TYPE, texto: str, se_compra: bool):
    """Arma la propuesta y pide confirmación con botones. No cambia nada todavía."""
    propuesta = consultar(context, proponer_cambio_envase, CambiarEnvaseEntrada(envase=texto, se_compra=se_compra))
    if propuesta.opcion_ids:
        accion = "si" if se_compra else "no"
        botones = botones_de_opciones(propuesta.opciones, propuesta.opcion_ids, lambda i: f"elegir:{accion}:{i}")
        await mensaje.reply_text("¿Cuál de estos envases?", reply_markup=botones)
        return
    await mostrar_o_confirmar(mensaje, context, "envase_se_compra", propuesta, texto_propuesta_envase(propuesta),
                              propuesta.encontrado and not propuesta.sin_cambio)


def cambio_envase(se_compra: bool):
    """/nocomprar y /sicomprar."""
    async def atender(update: Update, context: ContextTypes.DEFAULT_TYPE):
        texto = " ".join(context.args).strip()[:80]
        if not texto:
            await update.message.reply_text(f"Dime qué envase, por ejemplo: /{'sicomprar' if se_compra else 'nocomprar'} "
                                            "pestañas 12 ml plateado")
            return
        await proponer_envase(update.message, context, texto, se_compra)
    return atender


async def boton(update: Update, context: ContextTypes.DEFAULT_TYPE):
    consulta = update.callback_query
    chat_id = consulta.message.chat.id
    await consulta.answer()
    if chat_id not in context.bot_data["permitidos"]:
        return
    accion, _, resto = (consulta.data or "").partition(":")
    mensaje = consulta.message
    if accion in ("hecha", "estado", "ver", "mezcla"):
        await boton_pedido(consulta, context, accion, resto)
        return
    if accion in ("entrada", "ajuste", "acomodar", "elegir"):
        await consulta.edit_message_reply_markup(reply_markup=None)
    if accion == "entrada":
        envase_id, _, piezas = resto.partition(":")
        propuesta = consultar(context, proponer_entrada_envase, EntradaEnvaseEntrada(envase=envase_id, piezas=int(piezas)))
        await pedir_confirmacion(mensaje, context, "entrada_envase", propuesta, texto_propuesta_entrada_envase(propuesta))
    elif accion == "ajuste":
        frasco_id, _, medida = resto.partition(":")
        vaciar = medida == "vacio"
        propuesta = consultar(context, proponer_ajuste,
                              AjusteEntrada(frasco=frasco_id, ml=0 if vaciar else float(medida), vaciar=vaciar))
        await mostrar_ajuste(mensaje, context, propuesta)
    elif accion == "acomodar":
        await mostrar_acomodo(mensaje, context, consultar(context, proponer_acomodo, AcomodarEntrada(aceite=resto)))
    elif accion == "elegir":
        si_no, _, envase_id = resto.partition(":")
        await proponer_envase(mensaje, context, envase_id, se_compra=si_no == "si")
    elif accion in ("confirmar", "cancelar"):
        with conectar_escritura(context.bot_data["database_url"]) as conexion:
            funcion = confirmar_propuesta if accion == "confirmar" else cancelar_propuesta
            resultado = funcion(conexion, UUID(resto), chat_id)
        icono = "✅" if resultado.aplicada else "ℹ️"
        await consulta.edit_message_text(f"{mensaje.text_html}\n\n{icono} {escape(resultado.mensaje)}",
                                         parse_mode=ParseMode.HTML)


async def ayuda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(AYUDA, parse_mode=ParseMode.HTML)


async def faltantes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await responder(update.message, texto_faltantes(consultar(context, consultar_faltantes)))


async def registrar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat.id if update.effective_chat else None
    permitido = chat in context.bot_data["permitidos"]
    logging.info("Mensaje de chat %s (%s)", chat, "permitido" if permitido else "IGNORADO: no está en ALLOWED_CHAT_IDS")


async def al_fallar(update: object, context: ContextTypes.DEFAULT_TYPE):
    if not (isinstance(update, Update) and update.effective_message):
        logging.error("Error sin mensaje que contestar", exc_info=context.error)
        return
    if isinstance(context.error, ValidationError):
        logging.info("Dato inválido: %s", context.error)
        await update.effective_message.reply_text(texto_error_validacion(context.error), parse_mode=ParseMode.HTML)
        return
    logging.error("Error atendiendo un mensaje", exc_info=context.error)
    await update.effective_message.reply_text("Algo falló al consultar. Intenta de nuevo en un momento.")


def crear_app(webhook: bool = False) -> Application:
    """Arma el bot. Con webhook=True no hace polling: Modal le pasa cada mensaje que manda Telegram."""
    config = cargar_config()
    constructor = (Application.builder().token(config.telegram_token)
                   .connect_timeout(20).read_timeout(30).get_updates_connect_timeout(20).get_updates_read_timeout(40))
    if webhook:
        constructor = constructor.updater(None)
    app = constructor.build()
    app.bot_data["database_url"] = config.database_url
    app.bot_data["config"] = config
    app.bot_data["permitidos"] = config.allowed_chat_ids
    app.add_handler(TypeHandler(Update, registrar), group=-1)
    app.add_error_handler(al_fallar)
    permitidos = filters.Chat(chat_id=config.allowed_chat_ids)
    app.add_handler(CommandHandler(["start", "ayuda"], ayuda, filters=permitidos))
    app.add_handler(CommandHandler("faltantes", faltantes, filters=permitidos))
    for comando in COMANDOS:
        app.add_handler(CommandHandler(comando.nombre, manejador(comando), filters=permitidos))
    app.add_handler(CommandHandler("alcanza", alcanza, filters=permitidos))
    app.add_handler(CommandHandler("cotizar", cotizar, filters=permitidos))
    app.add_handler(CommandHandler("vial", presentacion_de("vial"), filters=permitidos))
    app.add_handler(CommandHandler("touch", presentacion_de("touch"), filters=permitidos))
    app.add_handler(CommandHandler("entrada", entrada, filters=permitidos))
    app.add_handler(CommandHandler("acomodar", acomodar_frasco, filters=permitidos))
    app.add_handler(CommandHandler("ajuste", ajuste, filters=permitidos))
    app.add_handler(CommandHandler("vacio", vacio, filters=permitidos))
    app.add_handler(CommandHandler("cliente", cliente, filters=permitidos))
    app.add_handler(CommandHandler("apunta", lista_compra("agregar"), filters=permitidos))
    app.add_handler(CommandHandler("comprado", lista_compra("comprado"), filters=permitidos))
    app.add_handler(CommandHandler("clientes", clientes, filters=permitidos))
    app.add_handler(CommandHandler("nuevareceta", nueva_receta, filters=permitidos))
    app.add_handler(CommandHandler("pedido", pedido, filters=permitidos))
    app.add_handler(CommandHandler("pedidos", pedidos, filters=permitidos))
    app.add_handler(CommandHandler("venta", venta, filters=permitidos))
    app.add_handler(CommandHandler("nocomprar", cambio_envase(se_compra=False), filters=permitidos))
    app.add_handler(CommandHandler("sicomprar", cambio_envase(se_compra=True), filters=permitidos))
    app.add_handler(CallbackQueryHandler(boton))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & permitidos, conversar))
    return app


def main():
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.info("Arrancando bot (Ctrl+C para detener)")
    crear_app().run_polling(allowed_updates=Update.ALL_TYPES, bootstrap_retries=3)


if __name__ == "__main__":
    main()
