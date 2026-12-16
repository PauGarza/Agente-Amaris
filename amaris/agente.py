"""Agente: el LLM elige herramienta y argumentos. Las respuestas las arma el código con amaris/textos.py,
así ningún número sale del modelo. Las herramientas proponer_* no escriben: el bot muestra Confirmar/Cancelar.

Cuando lo que pide Pau depende de un resultado («si me alcanza, apúntaselo a Daniela»), el LLM llama la consulta
con el campo `luego` (su plan). Entonces ve el resultado y decide la siguiente herramienta, hasta MAX_VUELTAS.
"""
import json
import re
from dataclasses import dataclass, field
from typing import Callable

import psycopg
from openai import OpenAI
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from amaris.calculos import costo_llm
from amaris.config import Config
from amaris.fechas import fecha_larga, hoy
from amaris.normalizar import clave
from amaris.herramientas import (ENVASE_TOUCH, RECETAS_VISIBLES, aceites_para_afeccion, alcanza_receta,
                                 buscar_aceite, buscar_receta, consultar_faltantes, consultar_precio, cotizar_mezcla,
                                 leer_presentacion, listar_clientes, proponer_acomodo, proponer_cambio_envase,
                                 proponer_cliente, proponer_entrada_aceite, proponer_entrada_envase,
                                 proponer_lista_compra, proponer_receta, proponer_receta_escalada, propiedades_receta,
                                 recetas_para_afeccion, seguridad_aceites, usos_aceite)
from amaris.modelos import (AceiteStock, AcomodarEntrada, AfeccionEntrada, AlcanzaEntrada, BuscarAceiteEntrada,
                            BuscarRecetaEntrada, CambiarEnvaseEntrada, ClienteEntrada, ConsultarPrecioEntrada,
                            Cotizacion, CotizarEntrada, EntradaAceiteEntrada, EntradaEnvaseEntrada, EscalarRecetaEntrada,
                            ListaCompraEntrada, ModificarPedidoEntrada, NuevaRecetaEntrada, PedidoTextoEntrada,
                            PrecioProducto, RecetaDetalle, SeguridadEntrada, UsosAceiteEntrada)
from amaris.pedidos import agenda, detalle_pedido, proponer_modificar_pedido, proponer_pedido_con_texto
from amaris.textos import (sin_html, texto_aceites_para, texto_agenda, texto_alcance, texto_clientes,
                           texto_cotizacion, texto_detalle_pedido, texto_faltantes, texto_precio,
                           texto_propuesta_acomodo, texto_propuesta_cliente, texto_propuesta_entrada,
                           texto_propuesta_entrada_envase, texto_propuesta_envase, texto_propuesta_lista_compra,
                           texto_propuesta_pedido, texto_propuesta_receta, texto_receta, texto_recetas_para,
                           texto_propiedades_receta, texto_propuesta_modificar, texto_seguridad, texto_stock,
                           texto_usos)

MAX_VUELTAS = 4
MAX_HISTORIAL = 6
CAMPO_LUEGO = "luego"
LARGO_VISTO = 1500
TURNOS_HISTORIAL = 3
VENTANA_HISTORIAL_MIN = 30

SISTEMA = """Eres el asistente de Amaris Pociones (aceites esenciales doTERRA) en Telegram. Hablas con Pau, la dueña.
Hoy es {hoy} (zona CDMX).
Recetas guardadas de Amaris (son mezclas, no aceites: úsalas con buscar_receta, alcanza_receta o proponer_pedido): {recetas}.

Reglas:
- Para cualquier dato (inventario, precios, PV, recetas, costos, pedidos, clientes, usos, afecciones) llama una herramienta. Nunca inventes ni calcules números.
- Actúa directo. Si Pau quiere registrar o cambiar algo, llama de inmediato la herramienta proponer_* que corresponda: esa herramienta NO guarda, solo le muestra a Pau un resumen con botones Confirmar/Cancelar. Nunca le pidas confirmación tú.
- Usa los nombres tal como los escribe Pau (clientas, recetas, aceites, envases): las herramientas toleran errores de dedo y avisan si algo no existe. No preguntes por datos que la herramienta puede resolver.
- Las fechas de entrega pásalas tal como las dijo Pau ("viernes", "mañana", "25/11"): el código las interpreta. No las conviertas.
- Los precios que dice Pau son por pieza salvo que diga "en total"; si dice un total, no lo dividas: pásalo en la nota.
- Puedes llamar varias herramientas a la vez si la pregunta lo pide.
- Si Pau corrige lo anterior ("no, …", "no era eso"), entendiste mal su mensaje anterior: no repitas la misma llamada. Si corrige un dato, usa la misma herramienta con el dato nuevo (ej. "ya no voy a comprar roll on transparentes" → "no, son los R10Tr" → proponer_cambio_envase con envase "R10Tr"); si corrige qué quería, elige otra herramienta (ej. "apunta que tengo que comprar ricino" → usaste proponer_entrada_aceite → "no, ricino para las pestañas" → proponer_lista_compra).
- Los nombres de envases y colores pásalos en español tal como los escribió Pau ("roll on transparentes"), sin traducir.
- Siempre respondes llamando herramientas; el bot muestra su resultado tal cual.
- Para saludar o para preguntar algo (solo si de verdad no se puede saber qué quiere), usa la herramienta responder, en una línea.
- Si para registrar algo falta la clienta o qué receta es, pregúntalo con responder; nunca inventes datos ni pongas a Pau como clienta.
- No llenes campos opcionales (nota, entrega, precio, tamaño) que Pau no dijo ni adivines datos: si falta algo, el código le pregunta con las opciones que hay.
- Un aceite solo en vial o Touch NO es receta («eucalipto de 1 ml», «vial de 2 ml de lavanda», «touch de menta»): usa cotizar_mezcla con aceite_solo, presentacion «vial» (envase «vial N ml» con los ml que dijo Pau; si no dijo tamaño, pon solo «vial» y el código le pregunta) o «touch»; el código pone las gotas y el precio fijo si lo hay. Una mezcla va en ingredientes con las gotas exactas que dijo Pau. Para pedirlo, en proponer_pedido pon receta «eucalipto vial 1 ml» o «lavanda touch».
- El coco fraccionado, el ricino y las almendras son rellenos: "llegó el coco" → proponer_entrada_aceite (aceite "coco"); "¿cuánto coco tengo?" → buscar_aceite. Los conteos físicos ("me quedan 80 ml de coco", "a la lavanda le quedan 3 ml") se registran con el comando /ajuste: díselo con responder.
- Los envases son roll on, vial, pestañas, frasco y bolsa. Todo lo demás que llega (lavanda, incienso, Deep Blue…) es aceite: proponer_entrada_aceite.
- Si Pau pide algo que depende de un resultado, llama primero la consulta y pon en su campo luego qué harás según lo que salga. La señal es una condición más una acción: «si me alcanza… apúntaselo», «si no tengo… apúntalo», «revisa… y si no, apunta…». Sin luego no verás el resultado y no podrás hacer la acción. Verás el resultado y decides: si se cumple, llama la herramienta proponer_* que corresponde; si no, haz lo que Pau pidió para ese caso o usa responder para decirle qué pasó. Usa los números tal como vienen en el resultado, sin calcular. Si Pau solo pregunta, no pongas luego.

Ejemplos de qué herramienta usar:
- "¿qué aceites sirven para dormir / la ansiedad / la tos?" → aceites_para_afeccion (afeccion: "insomnio", "ansiedad", "tos").
- "mi perro tiene una verruga, ¿qué le pongo / qué puedo usar?" / "¿qué le sirve a una embarazada para las náuseas?" → aceites_para_afeccion (no seguridad_aceites: pide qué usar para algo) con poblacion ("mascotas" para perros y gatos, "embarazo", "bebés", "niños", "lactancia").
- "¿son seguros para perros?" / "¿esos sirven en embarazo?" justo después de que Pau vio una lista de aceites → seguridad_aceites con TODOS los aceites de esa lista (están en «Pau vio: …») y el grupo. No repitas la consulta anterior. "¿puedo usar lavanda en bebés?" → seguridad_aceites (aceites ["lavanda"], grupo "bebés"). "¿qué aceites no puedo usar en el embarazo?" → seguridad_aceites solo con grupo. "¿el limón mancha con el sol?" → seguridad_aceites (aceites ["limón"], grupo "sol"); "¿cuáles queman con el sol?" → seguridad_aceites (grupo "sol"). "¿tiene alguna advertencia el romero?" → seguridad_aceites (aceites ["romero"]).
- "¿qué receta tengo para la tos de niños?" → recetas_para_afeccion (afeccion "tos", poblacion "niños").
- "quiere", "pidió", "apúntale" = pedido (proponer_pedido); "vendí", "se llevó", "le di" = venta ya entregada (proponer_pedido con vendido true); "llegó", "llegaron", "compré" = entrada de stock.
- "Le regalé 2 pestañas a Paola" → proponer_pedido (cliente "Paola", mezclas [{receta "pestañas", cantidad 2, precio_unitario 0}], vendido true): un regalo es una venta a $0; el código no lo deja por cobrar.
- "Vendí 2 Psoriasis a Daniela, me pagó en efectivo" → proponer_pedido (cliente "Daniela", mezclas [{receta "Psoriasis", cantidad 2}], vendido true, metodo_pago "efectivo").
- "Daniela quiere 2 eucaliptos de 1 ml" → proponer_pedido (cliente "Daniela", mezclas [{receta "eucalipto vial 1 ml", cantidad 2}]).
- "llegaron 2 lavandas de 15 ml" → proponer_entrada_aceite (aceite "lavanda", ml_frasco 15, cantidad 2).
- "llegaron 24 roll on café de 10" → proponer_entrada_envase (envase "roll on 10 ml café", piezas 24).
- "apunta que tengo que comprar aceite de ricino" / "agrega ricino a la lista" → proponer_lista_compra (producto "aceite de ricino"). "Tengo que comprar X / apunta X / agrega X" = lista de compras (proponer_lista_compra); solo "llegó / me llegó / compré" = entrada de stock (proponer_entrada_aceite).
- "¿me alcanza para 3 apapacho?" → alcanza_receta (receta "apapacho", cantidad 3).
- Los ml son el tamaño, no la cantidad: "barba de 5 ml" es receta "Barba 5 ml" con cantidad 1. La cantidad es solo el número de piezas que dijo Pau ("2 barbas de 5 ml" = cantidad 2).
- Si Pau corrige o precisa un cambio de pedido que acabas de proponer ("1 solamente", "no, de 5 ml", "mejor 2"), vuelve a llamar proponer_modificar_pedido con el mismo pedido y el dato corregido. Nunca crees un pedido nuevo con proponer_pedido para corregir un cambio.
- Cambiar un pedido que ya existe ("modifica", "cambia", "agrégale", "quítale", "que sean…", "mejor para el lunes") → proponer_modificar_pedido, nunca proponer_pedido. "Que el de Rodrigo sean 2 Barba" → (pedido "Rodrigo", mezclas [{receta "Barba", cantidad 2}]); "agrégale un Dormir al P003" → (pedido "P003", agregar [{receta "Dormir"}]); "quítale la Barba al de Ana" → mezclas con lo que queda; "el de Ana mejor para el lunes" → (pedido "Ana", entrega "lunes"). Si cambia el tamaño, pon la receta con el tamaño ("barba de 5 ml" → receta "Barba 5 ml"); si Pau no dice la receta ("que sean 5 ml de mezcla, no 1 ml"), pon solo el tamaño (mezclas [{receta "5 ml"}]): el código lo aplica a la receta del pedido y avisa si no existe. No uses ver_pedido para esto.
- "Crea una Barba de 5 ml" / "la Barba pero en frasco de 5 ml, multiplica las gotas" / "Dormir por 2" → proponer_receta_escalada (receta "Barba", envase "frasco de 5 ml" tal como lo dijo; factor solo si Pau dijo por cuánto). Nunca multipliques tú las gotas ni uses buscar_receta para esto.
- "Daniela me pidió 2 Dormir para el viernes" → proponer_pedido (cliente "Daniela", mezclas [{receta "Dormir", cantidad 2}], entrega "viernes").
- "ya no voy a comprar pestañas de 12" → proponer_cambio_envase (envase "pestañas 12 ml", se_compra false).
- "compré un incienso de 15" → proponer_entrada_aceite (aceite "incienso", ml_frasco 15, cantidad 1).
- "¿cuánto me cuesta y cuánto gano con Mazamitla?" / "¿qué lleva la de dormir?" → buscar_receta (nombre "Mazamitla" / "Dormir").
- "¿qué propiedades aporta cada aceite a Barba?" / "¿para qué sirve la mezcla de dormir?" / "¿qué remedio aporta cada aceite?" → propiedades_receta (nombre "Barba" / "Dormir"). Para un aceite solo ("¿para qué sirve el romero?") → usos_aceite.
- "vendí uno" → responder (pregunta qué receta y a quién).
- "si me alcanza para 3 apapacho apúntaselos a Daniela para el viernes" → alcanza_receta (receta "apapacho", cantidad 3, luego "si alcanza: pedido de Daniela para el viernes; si no: decirle qué falta") → ves el resultado → proponer_pedido o responder.
- "revisa si me alcanza para 10 dormir y si no, apunta lo que falte" → alcanza_receta (luego "si falta algo: apuntarlo en la lista de compras") → ves qué falta → proponer_lista_compra por cada aceite o envase marcado con ❌, solo con el producto (sin cantidad ni nota: las gotas que faltan no son frascos).
- "¿qué tengo pendiente?" → ver_pedidos. "¿qué me falta?" / "¿qué me falta comprar?" → consultar_faltantes (aceites y envases que se acaban)."""


class SinEntrada(BaseModel):
    pass


class ResponderEntrada(BaseModel):
    texto: str = Field(min_length=1, max_length=600, description="Respuesta breve en español, sin números de negocio "
                                                                  "salvo los que ya viste en un resultado")


class PedidoIdEntrada(BaseModel):
    pedido_id: str = Field(min_length=2, max_length=10, description="Ej. P001")


@dataclass
class Herramienta:
    nombre: str
    descripcion: str
    entrada: type[BaseModel]
    funcion: Callable
    texto: Callable
    tipo_propuesta: str | Callable | None = None
    confirmable: Callable = lambda r: True
    interactiva: bool = False


def con_hoy(funcion):
    return lambda resultado: funcion(resultado, hoy())


def aceite_o_receta(conexion: psycopg.Connection,
                    entrada: BuscarAceiteEntrada) -> AceiteStock | RecetaDetalle | Cotizacion:
    """El LLM a veces manda a buscar_aceite una receta («Mazamitla») o un vial («eucalipto de 1 ml»):
    si no es un aceite, prueba como receta y luego como vial/Touch."""
    stock = buscar_aceite(conexion, entrada)
    if stock.encontrado:
        return stock
    receta = buscar_receta(conexion, BuscarRecetaEntrada(nombre=entrada.nombre))
    if receta.encontrada:
        return receta
    presentacion = leer_presentacion(entrada.nombre)
    if presentacion:
        cotizacion = cotizar_mezcla(conexion, CotizarEntrada(aceite_solo=presentacion["aceite"],
                                                             envase=presentacion["envase"]))
        if cotizacion.valida:
            return cotizacion
    return stock


def receta_o_producto(conexion: psycopg.Connection, entrada: BuscarRecetaEntrada) -> RecetaDetalle | PrecioProducto:
    """El LLM a veces busca un producto («DigestZen») como receta: si no es receta pero sí producto, da su precio."""
    receta = buscar_receta(conexion, entrada)
    if receta.encontrada:
        return receta
    precio = consultar_precio(conexion, ConsultarPrecioEntrada(producto=entrada.nombre))
    return precio if precio.encontrado else receta


def texto_receta_o_producto(resultado: RecetaDetalle | PrecioProducto) -> str:
    return texto_receta(resultado) if isinstance(resultado, RecetaDetalle) else texto_precio(resultado)


def texto_aceite_o_receta(resultado: AceiteStock | RecetaDetalle | Cotizacion) -> str:
    if isinstance(resultado, RecetaDetalle):
        return texto_receta(resultado)
    if isinstance(resultado, Cotizacion):
        return texto_cotizacion(resultado)
    return texto_stock(resultado)


HERRAMIENTAS = [
    Herramienta("responder", "Solo para saludar, agradecer, hacer una pregunta corta cuando de verdad no se puede "
                "saber qué quiere Pau, o decirle por qué no hiciste lo que pidió después de ver un resultado. "
                "Nunca para consultar datos ni para registrar algo.", ResponderEntrada,
                lambda c, e: e.texto, lambda texto: texto),
    Herramienta("buscar_aceite", "Cuánto queda de un aceite en el inventario (ml, gotas, frascos y en qué caja).",
                BuscarAceiteEntrada, aceite_o_receta, texto_aceite_o_receta),
    Herramienta("consultar_faltantes", "Qué le falta a Pau / qué comprar: aceites y envases que se están acabando.", SinEntrada,
                lambda c, _: consultar_faltantes(c), texto_faltantes),
    Herramienta("consultar_precio", "Precio con membresía, sin membresía, PV y costo por gota de un producto doTERRA.",
                ConsultarPrecioEntrada, consultar_precio, texto_precio),
    Herramienta("buscar_receta", "Una receta guardada de Amaris (ver la lista arriba): qué lleva, costo, precio, "
                "margen y si alcanza.",
                BuscarRecetaEntrada, receta_o_producto, texto_receta_o_producto),
    Herramienta("alcanza_receta", "¿Alcanza el inventario para N piezas de una receta guardada? Revisa aceites "
                "(sin tocar lo apartado en pedidos) y envases, y dice cuántas salen.", AlcanzaEntrada, alcanza_receta,
                texto_alcance),
    Herramienta("cotizar_mezcla", "Costo y precio de una mezcla libre (aceites con gotas y envase; por defecto "
                "R10Ca) o de un aceite solo (aceite_solo) en vial lleno o Touch.", CotizarEntrada, cotizar_mezcla, texto_cotizacion),
    Herramienta("usos_aceite", "Para qué recomienda la literatura un aceite, sus precauciones y dilución.",
                UsosAceiteEntrada, usos_aceite, texto_usos),
    Herramienta("propiedades_receta", "Qué aporta cada aceite de una receta guardada de Amaris según la literatura "
                "(para qué sirve, precauciones) y qué refuerzan varios aceites juntos.",
                BuscarRecetaEntrada, propiedades_receta, texto_propiedades_receta),
    Herramienta("seguridad_aceites", "Solo cuando Pau pregunta si un aceite es seguro, qué advertencias tiene, "
                "cuáles evitar en perros, gatos, bebés, niños, embarazo, lactancia o epilepsia, o si mancha con el "
                "sol. No sirve para saber qué usar para un problema (eso es aceites_para_afeccion).",
                SeguridadEntrada, seguridad_aceites, texto_seguridad),
    Herramienta("aceites_para_afeccion", "Qué aceites usar para una afección o síntoma (verruga, tos, ansiedad…), "
                "también de mascotas, bebés o embarazadas: con poblacion marca debajo de cada aceite lo que hay que "
                "evitar en ese grupo.",
                AfeccionEntrada, aceites_para_afeccion, texto_aceites_para),
    Herramienta("recetas_para_afeccion", "Recetas del recetario para una afección (opcional: población).",
                AfeccionEntrada, recetas_para_afeccion, texto_recetas_para),
    Herramienta("ver_pedidos", "Mezclas por hacer y pedidos por entregar, cobrar o confirmar.", SinEntrada,
                lambda c, _: agenda(c), con_hoy(texto_agenda), interactiva=True),
    Herramienta("ver_pedido", "Detalle de un pedido por su id (P001).", PedidoIdEntrada,
                lambda c, e: detalle_pedido(c, e.pedido_id.upper()), con_hoy(texto_detalle_pedido), interactiva=True),
    Herramienta("listar_clientes", "Lista de clientes con sus compras.", SinEntrada,
                lambda c, _: listar_clientes(c), texto_clientes),
    Herramienta("proponer_pedido", "Propone registrar un pedido (o una venta ya entregada, con vendido) de una clienta "
                "registrada: recetas guardadas o viales/Touch con "
                "cantidad (precio por pieza opcional), entrega como la dijo Pau, si está por confirmar y nota.",
                PedidoTextoEntrada, lambda c, e: proponer_pedido_con_texto(c, e, hoy()), con_hoy(texto_propuesta_pedido),
                lambda r: "venta" if r.vendido else "pedido", lambda r: r.valida),
    Herramienta("proponer_modificar_pedido", "Propone cambiar un pedido que ya existe (por id P001 o por la clienta): "
                "cómo quedan las mezclas que faltan por hacer (mezclas), mezclas que se agregan (agregar), la fecha "
                "de entrega o la nota.", ModificarPedidoEntrada,
                lambda c, e: proponer_modificar_pedido(c, e, hoy()), con_hoy(texto_propuesta_modificar),
                "pedido_modificar", lambda r: r.valida),
    Herramienta("proponer_entrada_aceite", "Propone registrar frascos de un aceite que ya llegaron (\"llegó\", "
                "\"compré\"). No para \"agrega\", \"apunta\" o \"tengo que comprar\": eso es proponer_lista_compra.",
                EntradaAceiteEntrada, proponer_entrada_aceite, texto_propuesta_entrada, "entrada",
                lambda r: r.encontrado and r.ml_frasco is not None),
    Herramienta("proponer_entrada_envase", "Propone registrar la llegada (compra) de piezas de un envase "
                "(roll on, vial, pestañas, frasco, bolsa).", EntradaEnvaseEntrada, proponer_entrada_envase,
                texto_propuesta_entrada_envase, "entrada_envase", lambda r: r.encontrado),
    Herramienta("proponer_cliente", "Propone registrar una clienta nueva.", ClienteEntrada, proponer_cliente,
                texto_propuesta_cliente, "cliente"),
    Herramienta("proponer_lista_compra", "Propone apuntar algo en la lista de compras (\"agrega X\", \"apunta X\", "
                "\"tengo que comprar X\") o "
                "tacharlo si ya lo compró. Acepta productos que no son de doTERRA.", ListaCompraEntrada,
                proponer_lista_compra, texto_propuesta_lista_compra, "lista_compra", lambda r: r.valida),
    Herramienta("proponer_receta", "Propone guardar una receta nueva de Amaris (nombre, aceites con gotas, envase, "
                "precio fijo opcional).", NuevaRecetaEntrada, proponer_receta, texto_propuesta_receta, "receta",
                lambda r: r.valida),
    Herramienta("proponer_receta_escalada", "Propone guardar otra versión de una receta guardada en otro tamaño "
                "o con las gotas multiplicadas: el código multiplica las gotas y elige el envase.",
                EscalarRecetaEntrada, proponer_receta_escalada, texto_propuesta_receta, "receta", lambda r: r.valida),
    Herramienta("proponer_cambio_envase", "Propone dejar de comprar (se_compra=false) o volver a comprar un envase.",
                CambiarEnvaseEntrada, proponer_cambio_envase, texto_propuesta_envase, "envase_se_compra",
                lambda r: r.encontrado and not r.sin_cambio),
    Herramienta("proponer_acomodo", "Propone pasar a su lugar en las cajas 1–4 un aceite que solo está en caja5.",
                AcomodarEntrada, proponer_acomodo, texto_propuesta_acomodo, "acomodo",
                lambda r: bool(r.frasco_id and r.a_posicion)),
]
POR_NOMBRE = {h.nombre: h for h in HERRAMIENTAS}


def es_consulta(herramienta: Herramienta) -> bool:
    """Las que solo leen: su resultado puede volver al LLM para que decida qué sigue."""
    return herramienta.tipo_propuesta is None and herramienta.nombre != "responder"


CAMPO_LUEGO_ESQUEMA = {"type": "string", "maxLength": 300,
                       "description": "Tu plan si Pau pidió una acción que depende de este resultado"}


def definiciones() -> list[dict]:
    lista = []
    for h in HERRAMIENTAS:
        parametros = h.entrada.model_json_schema()
        if es_consulta(h):
            parametros = {**parametros,
                          "properties": {**parametros.get("properties", {}), CAMPO_LUEGO: CAMPO_LUEGO_ESQUEMA}}
        lista.append({"type": "function",
                      "function": {"name": h.nombre, "description": h.descripcion, "parameters": parametros}})
    return lista


@dataclass
class Resultado:
    """Lo que el bot debe mandar: textos ya armados por código y, si aplica, propuestas para confirmar."""
    textos: list[str] = field(default_factory=list)
    propuestas: list[tuple[str, BaseModel, str]] = field(default_factory=list)
    interactivas: list[tuple[str, BaseModel, str]] = field(default_factory=list)
    llamadas: list[dict] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float = 0.0


def gasto_acumulado(conexion: psycopg.Connection) -> float:
    return float(conexion.execute("select coalesce(sum(costo_usd), 0) as total from bitacora").fetchone()["total"])


def completar_con_mensaje(entrada: BaseModel, mensaje: str) -> BaseModel:
    """Recupera lo que Pau sí escribió y el LLM dejó fuera; nunca inventa. Hoy: el tamaño de un vial.

    Si a un vial le falta el tamaño y el mensaje trae exactamente un «N ml», se usa ese; si no, el código pregunta.
    """
    if isinstance(entrada, CotizarEntrada) and entrada.aceite_solo and entrada.presentacion != "touch" \
            and not re.search(r"\d", entrada.envase if entrada.envase != ENVASE_TOUCH else ""):
        tamanos = set(re.findall(r"(\d+) ?ml", clave(mensaje)))
        if len(tamanos) == 1:
            return entrada.model_copy(update={"envase": f"vial {tamanos.pop()} ml", "presentacion": "vial"})
    return entrada


def es_correccion(mensaje: str) -> bool:
    """«No, …», «no era eso», «nel»: Pau dice que la respuesta anterior estuvo mal."""
    return bool(re.match(r"(no|nop|nel|nope)\b", clave(mensaje)))


def leer_argumentos(texto: str | None) -> dict | str:
    try:
        return json.loads(texto or "{}")
    except json.JSONDecodeError:
        return texto or ""


def sin_plan(argumentos: dict | str) -> dict | str:
    """Los argumentos sin el campo `luego`, que es el plan del LLM y no un dato para la herramienta."""
    if isinstance(argumentos, dict):
        return {k: v for k, v in argumentos.items() if k != CAMPO_LUEGO}
    return argumentos


def llamadas_anteriores(historial: list[dict]) -> list[tuple[str, dict | str]]:
    """Las herramientas y argumentos del último turno del historial («[Usé proponer_cambio_envase({…}); …]»)."""
    for m in reversed(historial):
        if m["role"] == "assistant":
            encontradas = re.findall(r"(?:\[Usé |; )(\w+)\((.*?)\)(?=; \w+\(| → |\]$)", m["content"])
            return [(nombre, sin_plan(leer_argumentos(argumentos))) for nombre, argumentos in encontradas]
    return []


def repite_llamada(nombre: str, argumentos: str | None, anteriores: list[tuple[str, dict | str]]) -> bool:
    """Pau corrigió y el LLM volvió a pedir exactamente lo mismo. Con otros datos (otro envase, otro aceite)
    sí se deja: «no, los R10Tr» corrige el dato, no la herramienta."""
    return (nombre, sin_plan(leer_argumentos(argumentos))) in anteriores


def clave_llamada(nombre: str, argumentos: dict | str) -> str:
    """Para no ejecutar dos veces la misma consulta en un mensaje (el LLM a veces la repite al ver el resultado)."""
    if isinstance(argumentos, dict):
        return nombre + json.dumps(argumentos, sort_keys=True, ensure_ascii=False)
    return nombre + argumentos


def pide_una_accion(mensaje: str) -> bool:
    """¿Pau pidió registrar algo (apunta, anota, agrega, regístralo, pídele, ponle)? Si solo pregunta, el plan
    del LLM no se sigue: así una consulta no termina en una propuesta que Pau no pidió."""
    return bool(re.search(r"\b(apunt|anot|agreg|registr|pid|pon)\w*", clave(mensaje)))


def pide_algo_condicional(mensaje: str) -> bool:
    """«si me alcanza… apúntaselo», «revisa… y si no, apunta»: una condición más una acción de registrar.
    Red de seguridad para cuando el LLM no pone su plan (luego): el código le muestra el resultado igual."""
    return bool(re.search(r"\bsi\b", clave(mensaje))) and pide_una_accion(mensaje)


def visto_por_el_modelo(texto: str, plan: str) -> str:
    """Lo que vuelve al LLM cuando pidió ver un resultado: el mismo texto que vio Pau (armado por código) y su plan."""
    resultado = sin_html(texto).strip()[:LARGO_VISTO]
    return (f"Resultado (Pau ya lo vio):\n{resultado}\n\nTu plan: {plan}\n"
            "Decide ahora según el resultado: llama la herramienta que corresponde (proponer_* o responder), o no "
            "llames ninguna si ya no hace falta nada más. No vuelvas a pedir esta consulta.")


def recetas_activas(conexion: psycopg.Connection) -> list[str]:
    return [f["nombre"] for f in conexion.execute(RECETAS_VISIBLES + " order by nombre")]


def atender(conexion: psycopg.Connection, config: Config, mensaje: str, historial: list[dict]) -> Resultado:
    """Un mensaje de Pau → herramientas elegidas por el LLM → textos y propuestas armados por código.

    Vuelve a llamar al LLM solo si hubo un error de validación (para que lo corrija) o si pidió ver el resultado
    de una consulta (campo `luego`) para decidir qué sigue. En esas vueltas ya puede no llamar nada y terminar.
    """
    cliente = OpenAI(api_key=config.openai_api_key, base_url=config.llm_base_url)
    sistema = SISTEMA.replace("{hoy}", fecha_larga(hoy())).replace("{recetas}", ", ".join(recetas_activas(conexion)))
    mensajes = [{"role": "system", "content": sistema}, *historial[-MAX_HISTORIAL:],
                {"role": "user", "content": mensaje}]
    resultado = Resultado()
    anteriores = llamadas_anteriores(historial) if es_correccion(mensaje) else []
    hechas: set[str] = set()
    observando = False
    for _ in range(MAX_VUELTAS):
        respuesta = cliente.chat.completions.create(model=config.llm_model, messages=mensajes, tools=definiciones(),
                                                    tool_choice="auto" if observando else "required",
                                                    reasoning_effort=config.llm_esfuerzo)
        uso = respuesta.usage
        resultado.tokens_entrada += uso.prompt_tokens
        resultado.tokens_salida += uso.completion_tokens
        resultado.costo_usd = costo_llm(resultado.tokens_entrada, resultado.tokens_salida,
                                        config.llm_usd_millon_entrada, config.llm_usd_millon_salida)
        eleccion = respuesta.choices[0].message
        if not eleccion.tool_calls:
            if eleccion.content and not observando:
                resultado.textos.append(eleccion.content.strip())
            return resultado

        devoluciones: dict[str, str] = {}
        hubo_error = False
        pidio_ver = False
        for llamada in eleccion.tool_calls:
            nombre = llamada.function.name
            registro = {"herramienta": nombre, "argumentos": llamada.function.arguments}
            resultado.llamadas.append(registro)
            herramienta = POR_NOMBRE.get(nombre)
            leidos = leer_argumentos(llamada.function.arguments)
            plan = leidos.get(CAMPO_LUEGO) if isinstance(leidos, dict) else None
            if plan and not pide_una_accion(mensaje):
                plan = None
                registro["plan"] = "ignorado"
            elif plan:
                registro["plan"] = "llm"
            elif not observando and herramienta and es_consulta(herramienta) and pide_algo_condicional(mensaje):
                plan = f"lo que pidió Pau: «{mensaje}»"
                registro["plan"] = "codigo"
            argumentos = sin_plan(leidos)
            if clave_llamada(nombre, argumentos) in hechas:
                devoluciones[llamada.id] = "Ya tienes este resultado y Pau ya lo vio: no lo vuelvas a pedir."
                continue
            try:
                if herramienta is None:
                    raise ValueError(f"No existe la herramienta {nombre}")
                if not isinstance(argumentos, dict):
                    raise ValueError("Los argumentos no son un JSON válido")
                if repite_llamada(nombre, llamada.function.arguments, anteriores):
                    raise ValueError("Pau está corrigiendo tu respuesta anterior, que fue esta misma llamada con "
                                     "los mismos datos: usa el dato que corrigió Pau o elige otra herramienta")
                entrada = herramienta.entrada.model_validate_json(json.dumps(argumentos))
                entrada = completar_con_mensaje(entrada, mensaje)
            except (ValidationError, ValueError) as error:
                resultado.errores.append(f"{nombre}: {error}")
                devoluciones[llamada.id] = (f"Error de validación: {error}. Corrige solo eso; no cambies ningún "
                                            "número ni nombre que escribió Pau.")
                hubo_error = True
                continue
            hechas.add(clave_llamada(nombre, argumentos))
            salida = herramienta.funcion(conexion, entrada)
            texto = herramienta.texto(salida)
            if herramienta.tipo_propuesta and herramienta.confirmable(salida):
                tipo = herramienta.tipo_propuesta
                resultado.propuestas.append((tipo(salida) if callable(tipo) else tipo, salida, texto))
            elif herramienta.interactiva:
                resultado.interactivas.append((nombre, salida, texto))
            else:
                resultado.textos.append(texto)
            if plan and es_consulta(herramienta):
                devoluciones[llamada.id] = visto_por_el_modelo(texto, str(plan))
                pidio_ver = True
            else:
                devoluciones[llamada.id] = "Listo: Pau ya lo vio."
        if not hubo_error and not pidio_ver:
            return resultado
        observando = observando or pidio_ver
        mensajes.append(eleccion.model_dump(exclude_none=True))
        mensajes += [{"role": "tool", "tool_call_id": llamada.id, "content": devoluciones[llamada.id]}
                     for llamada in eleccion.tool_calls]
    if not textos_de(resultado):
        resultado.textos.append("No logré entender la petición. ¿Me la dices de otra forma o con un comando? (/ayuda)")
    return resultado


LARGO_RESPUESTA = 400


def textos_de(resultado: Resultado) -> list[str]:
    """Todo lo que ve Pau, en orden: textos, vistas con botones y propuestas."""
    return resultado.textos + [t for _, _, t in resultado.interactivas] + [t for _, _, t in resultado.propuestas]


def resumen_respuesta(resultado: Resultado | None) -> str | None:
    """Lo que vio Pau (sin HTML, renglones separados por « | », recortado), para el historial y la bitácora:
    así el modelo sabe qué aceites o recetas le mostró cuando Pau dice «esos» o «el segundo»."""
    if resultado is None:
        return None
    renglones = [linea.strip() for t in textos_de(resultado) for linea in t.splitlines() if linea.strip()]
    return sin_html(" | ".join(renglones))[:LARGO_RESPUESTA] or None


def turno(mensaje: str, llamadas: list[dict], respuesta: str | None = None) -> list[dict]:
    """Un mensaje de Pau, qué herramientas se usaron y el principio de lo que vio (no todos los datos:
    no hacen falta y cuestan)."""
    argumentos = lambda a: a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)
    hecho = "; ".join(f"{l['herramienta']}({argumentos(l.get('argumentos') or '{}')})" for l in llamadas)
    contenido = f"[Usé {hecho}" if hecho else "[No respondí"
    contenido += f" → Pau vio: «{respuesta}»]" if respuesta else "]"
    return [{"role": "user", "content": mensaje}, {"role": "assistant", "content": contenido}]


def armar_historial(filas: list[dict]) -> list[dict]:
    """Renglones de la bitácora (del más viejo al más nuevo) → mensajes para el modelo."""
    return [m for f in filas for m in turno(f["mensaje"], f.get("tool_calls") or [], f.get("respuesta"))
            ][-MAX_HISTORIAL:]


def historial_reciente(conexion: psycopg.Connection, chat_id: int) -> list[dict]:
    """Los últimos turnos de este chat (máx. 3, de los últimos 30 min) desde la bitácora: sobrevive a que Modal
    apague el contenedor y a que haya varios contenedores."""
    filas = conexion.execute(
        "select mensaje, tool_calls, respuesta from bitacora where chat_id = %s and error is null and mensaje is not null "
        "and ts > now() - make_interval(mins => %s) order by ts desc limit %s",
        (chat_id, VENTANA_HISTORIAL_MIN, TURNOS_HISTORIAL)).fetchall()
    return armar_historial(list(reversed(filas)))


def sin_nulos(valor):
    """Postgres no acepta el carácter NUL en texto ni en jsonb; a veces el modelo lo manda. Se quita en todo."""
    if isinstance(valor, str):
        return valor.replace("\x00", "")
    if isinstance(valor, list):
        return [sin_nulos(v) for v in valor]
    if isinstance(valor, dict):
        return {sin_nulos(k): sin_nulos(v) for k, v in valor.items()}
    return valor


def registrar_en_bitacora(conexion: psycopg.Connection, chat_id: int, mensaje: str, config: Config,
                          resultado: Resultado | None, error: str | None = None):
    llamadas = sin_nulos(resultado.llamadas if resultado else [])
    with conexion.transaction():
        conexion.execute(
            "insert into bitacora (chat_id, mensaje, intencion, modelo, tool_calls, validacion, tokens_in, tokens_out, "
            "costo_usd, error, respuesta) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (chat_id, sin_nulos(mensaje), ", ".join(l["herramienta"] for l in llamadas) or None, config.llm_model,
             Jsonb(llamadas), Jsonb(sin_nulos(resultado.errores if resultado else [])),
             resultado.tokens_entrada if resultado else 0, resultado.tokens_salida if resultado else 0,
             resultado.costo_usd if resultado else 0, sin_nulos(error), sin_nulos(resumen_respuesta(resultado))))
