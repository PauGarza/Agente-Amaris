"""Entradas y salidas de las herramientas."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class BuscarAceiteEntrada(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)


class FrascoStock(BaseModel):
    id: str
    ml_frasco: float
    estado: str
    ubicacion: str | None
    ml_restantes: float


class AceiteStock(BaseModel):
    encontrado: bool
    buscado: str
    aceite_id: str | None = None
    nombre: str | None = None
    frascos: list[FrascoStock] = []
    ml_total: float = 0
    gotas_total: int = 0
    nivel: Literal["ok", "bajo", "crítico"] | None = None
    en_inventario: bool = False
    es_portador: bool = False
    contado: bool = True
    umbral: float | None = None
    sugerencias: list[str] = []


class Faltante(BaseModel):
    tipo: Literal["aceite", "envase", "portador", "wishlist"]
    id: str
    nombre: str
    cantidad: float
    unidad: Literal["ml", "piezas"]
    nivel: Literal["bajo", "crítico"] | None = None
    umbral: float | None = None
    apartado: float = 0
    costo_reposicion: float | None = None
    reposicion: str | None = None
    ya_no_se_vende: bool = False
    en_recetas: list[str] = []
    sin_conteo: bool = False


# ---------- Escritura con confirmación ----------

class ListaCompraEntrada(BaseModel):
    producto: str = Field(min_length=2, max_length=80, description="Lo que Pau tiene que comprar, como lo dijo")
    cantidad: int = Field(default=1, ge=1, le=50, description="Frascos o piezas, solo si Pau dijo cuántos. "
                                                                "Nunca gotas ni ml: si no lo dijo, no lo pongas")
    accion: Literal["agregar", "comprado"] = Field(default="agregar",
                                                  description="comprado si Pau dice que ya lo compró")
    nota: str | None = Field(default=None, max_length=200)


class PropuestaListaCompra(BaseModel):
    """Agregar algo a la lista de compras o marcarlo comprado. No cambia nada por sí sola."""
    valida: bool
    accion: Literal["agregar", "comprado"]
    buscado: str
    producto: str
    aceite_id: str | None = None
    cantidad: int = 1
    precio: float | None = None
    nota: str | None = None
    renglon_id: int | None = None
    errores: list[str] = []

class AjusteEntrada(BaseModel):
    frasco: str = Field(min_length=1, max_length=60, description="Id del frasco (F062) o nombre del aceite")
    ml: float = Field(ge=0, le=1000, description="ml que quedan según Pau")
    vaciar: bool = False


class PropuestaAjuste(BaseModel):
    """Conteo de un frasco (o frasco vacío) antes de confirmar. No cambia nada por sí sola."""
    valida: bool
    buscado: str
    frasco_id: str | None = None
    portador_id: str | None = None
    contado: bool = True
    aceite: str | None = None
    ubicacion: str | None = None
    posicion: int | None = None
    estado: str | None = None
    ml_frasco: float | None = None
    ml_actual: float = 0
    ml_nuevo: float = 0
    vaciar: bool = False
    reemplazo_id: str | None = None
    reemplazo_de: str | None = None
    opciones: list[str] = []
    opcion_ids: list[str] = []
    errores: list[str] = []

class CambiarEnvaseEntrada(BaseModel):
    envase: str = Field(min_length=1, max_length=80)
    se_compra: bool


class PropuestaEnvase(BaseModel):
    """Lo que se le muestra a Pau antes de confirmar. No cambia nada por sí sola."""
    encontrado: bool
    buscado: str
    envase_id: str | None = None
    descripcion: str | None = None
    se_compra_nuevo: bool | None = None
    sin_cambio: bool = False
    opciones: list[str] = []
    opcion_ids: list[str] = []


class EntradaAceiteEntrada(BaseModel):
    aceite: str = Field(min_length=1, max_length=60)
    ml_frasco: float | None = Field(default=None, gt=0, le=1000)
    cantidad: int = Field(default=1, ge=1, le=20)


class FrascoNuevo(BaseModel):
    ubicacion: str
    posicion: int | None


class FrascoRecorrido(BaseModel):
    id: str
    etiqueta: str
    de_ubicacion: str
    de_posicion: int
    a_ubicacion: str
    a_posicion: int


class PropuestaEntradaAceite(BaseModel):
    """Lo que se le muestra a Pau antes de confirmar una entrada de aceite (o de relleno). No cambia nada por sí sola."""
    encontrado: bool
    buscado: str
    portador_id: str | None = None
    aceite_id: str | None = None
    aceite: str | None = None
    ml_frasco: float | None = None
    nuevos: list[FrascoNuevo] = []
    anterior: str | None = None
    siguiente: str | None = None
    recorridos: list[FrascoRecorrido] = []
    advertencias: list[str] = []
    sugerencias: list[str] = []


class AcomodarEntrada(BaseModel):
    aceite: str = Field(min_length=1, max_length=60)


class PropuestaAcomodo(BaseModel):
    """Pasar a las cajas 1–4 un aceite que solo está en caja5. No cambia nada por sí sola."""
    encontrado: bool
    buscado: str
    aceite: str | None = None
    frasco_id: str | None = None
    a_ubicacion: str | None = None
    a_posicion: int | None = None
    anterior: str | None = None
    siguiente: str | None = None
    recorridos: list[FrascoRecorrido] = []
    ya_tiene_lugar: bool = False
    advertencias: list[str] = []
    sugerencias: list[str] = []


class EntradaEnvaseEntrada(BaseModel):
    envase: str = Field(min_length=1, max_length=60)
    piezas: int = Field(ge=1, le=10000)


class PropuestaEntradaEnvase(BaseModel):
    encontrado: bool
    buscado: str
    envase_id: str | None = None
    descripcion: str | None = None
    piezas: int = 0
    cantidad_actual: int = 0
    opciones: list[str] = []
    opcion_ids: list[str] = []


class ClienteEntrada(BaseModel):
    nombre: str = Field(min_length=2, max_length=80)
    notas: str | None = Field(default=None, max_length=300)


class PropuestaCliente(BaseModel):
    """Cliente nuevo antes de confirmar. No cambia nada por sí sola."""
    nombre: str
    notas: str | None = None
    parecidos: list[str] = []


class ClienteResumen(BaseModel):
    id: str
    nombre: str
    activo: bool
    notas: str | None
    compras: int
    ultima_compra: str | None
    ventas_excel: int = 0
    pedidos: int = 0
    por_cobrar: float = 0


# ---------- Pedidos ----------

class MezclaPedidoEntrada(BaseModel):
    receta: str = Field(min_length=1, max_length=80)
    cantidad: int = Field(default=1, ge=1, le=1000)
    precio_unitario: float | None = Field(default=None, ge=0, description="Precio de cada pieza, no el total")


MetodoPago = Literal["efectivo", "transferencia"]


class PedidoEntrada(BaseModel):
    cliente: str = Field(min_length=1, max_length=80)
    mezclas: list[MezclaPedidoEntrada] = Field(min_length=1, max_length=10)
    fecha_entrega: date | None = None
    por_confirmar: bool = False
    nota: str | None = Field(default=None, max_length=300)
    vendido: bool = False
    metodo_pago: MetodoPago | None = None


class PedidoTextoEntrada(BaseModel):
    """Lo que manda el LLM: la fecha va como la dijo Pau y la interpreta amaris/fechas.py."""
    cliente: str = Field(min_length=1, max_length=80)
    mezclas: list[MezclaPedidoEntrada] = Field(min_length=1, max_length=10)
    entrega: str | None = Field(default=None, max_length=40,
                                description="Fecha de entrega tal como la dijo Pau: «viernes», «mañana», «25/11»")
    por_confirmar: bool = False
    nota: str | None = Field(default=None, max_length=300)
    vendido: bool = Field(default=False, description="true si Pau ya lo vendió y entregó («vendí», «se llevó»): "
                                                     "al confirmar se descuenta el inventario")
    metodo_pago: MetodoPago | None = Field(default=None, description="Solo si Pau dijo cómo le pagaron")

    @field_validator("entrega")
    @classmethod
    def sin_fecha_es_none(cls, valor: str | None) -> str | None:
        if valor is None or valor.strip().lower() in ("", "null", "none", "sin fecha", "ninguna"):
            return None
        return valor.strip()


# ---------- ¿Me alcanza? ----------

class AlcanzaEntrada(BaseModel):
    receta: str = Field(min_length=1, max_length=80)
    cantidad: int = Field(default=1, ge=1, le=1000)


class InsumoAlcance(BaseModel):
    nombre: str
    unidad: Literal["gotas", "piezas", "ml"]
    necesitas: float
    tienes: float
    apartadas: float = 0
    alcanza: bool
    faltan: float = 0


class Alcance(BaseModel):
    encontrada: bool
    buscado: str
    receta: str | None = None
    cantidad: int = 0
    envase: str | None = None
    insumos: list[InsumoAlcance] = []
    portador: str | None = None
    relleno_ml: float = 0
    portador_sin_contar: bool = False
    alcanza: bool = False
    maximo: int = 0
    sugerencias: list[str] = []


class PresentacionNueva(BaseModel):
    """Vial o Touch de un aceite que aún no tiene su receta interna: se crea al confirmar el pedido."""
    tipo: Literal["vial_aceite", "touch_aceite"]
    aceite_id: str
    aceite: str
    gotas: float
    envase_id: str
    portador_id: str | None = None


class MezclaPropuesta(BaseModel):
    receta_id: str | None
    nueva: PresentacionNueva | None = None
    receta: str
    cantidad: int
    precio_unitario: float
    precio_origen: Literal["fijo", "sugerido", "pedido"]
    subtotal: float


class Consumo(BaseModel):
    nombre: str
    cantidad: float
    unidad: Literal["ml", "piezas"]


class PropuestaPedido(BaseModel):
    """Pedido (o venta ya entregada, si vendido) antes de confirmar. No cambia nada por sí solo."""
    valida: bool
    vendido: bool = False
    metodo_pago: MetodoPago | None = None
    consumo: list[Consumo] = []
    cliente_id: str | None = None
    cliente: str | None = None
    cliente_nuevo: bool = False
    clientes_parecidos: list[str] = []
    mezclas: list[MezclaPropuesta] = []
    total: float = 0
    fecha_entrega: date | None = None
    por_confirmar: bool = False
    nota: str | None = None
    errores: list[str] = []
    advertencias: list[str] = []


class TomaFrasco(BaseModel):
    frasco_id: str
    aceite: str
    ml: float
    abrir: bool
    ubicacion: str | None


class PropuestaMezclaHecha(BaseModel):
    """Lo que se descontará del inventario al marcar una mezcla como hecha."""
    valida: bool
    mezcla_id: int
    pedido_id: str | None = None
    cliente: str | None = None
    receta: str | None = None
    cantidad: int = 0
    tomas: list[TomaFrasco] = []
    envase_id: str | None = None
    envase_piezas: int = 0
    portador_id: str | None = None
    portador: str | None = None
    relleno_ml: float = 0
    portador_contado: bool = False
    errores: list[str] = []
    advertencias: list[str] = []


AccionPedido = Literal["confirmar", "pagado", "entregado", "cancelar"]
AccionMezcla = Literal["entregar", "cancelar"]


class ModificarPedidoEntrada(BaseModel):
    pedido: str = Field(min_length=1, max_length=80, description="Id del pedido (P001) o nombre de la clienta")
    mezclas: list[MezclaPedidoEntrada] | None = Field(
        default=None, max_length=10,
        description="Cómo deben quedar las mezclas que faltan por hacer (reemplaza a las de ahora). Omítelo si no cambian.")
    agregar: list[MezclaPedidoEntrada] = Field(default=[], max_length=10,
                                               description="Mezclas que se agregan a las que ya tiene")
    entrega: str | None = Field(default=None, max_length=40, description="Nueva fecha de entrega, tal como la dijo Pau")
    nota: str | None = Field(default=None, max_length=300, description="Nota nueva")

    @model_validator(mode="after")
    def algo_cambia(self):
        if self.mezclas is None and not self.agregar and not self.entrega and self.nota is None:
            raise ValueError("Di qué cambia: mezclas, agregar, entrega o nota")
        return self


class PropuestaModificarPedido(BaseModel):
    """Cambio a un pedido antes de confirmar. Las mezclas ya hechas no cambian. No cambia nada por sí solo."""
    valida: bool
    pedido_id: str | None = None
    cliente: str | None = None
    antes: list[str] = []
    hechas: list[str] = []
    quitar_ids: list[int] = []
    nuevas: list[MezclaPropuesta] = []
    fecha_antes: date | None = None
    fecha_entrega: date | None = None
    cambia_fecha: bool = False
    nota: str | None = None
    cambia_nota: bool = False
    total_antes: float = 0
    total: float = 0
    errores: list[str] = []
    advertencias: list[str] = []


class EstadoPedidoEntrada(BaseModel):
    pedido_id: str
    accion: AccionPedido
    metodo_pago: MetodoPago | None = None


class PropuestaEstadoPedido(BaseModel):
    valida: bool
    pedido_id: str
    cliente: str | None = None
    accion: AccionPedido
    metodo_pago: MetodoPago | None = None
    errores: list[str] = []


class MezclaAccionEntrada(BaseModel):
    mezcla_id: int
    accion: AccionMezcla


class PropuestaMezclaAccion(BaseModel):
    valida: bool
    mezcla_id: int
    accion: AccionMezcla
    pedido_id: str | None = None
    cliente: str | None = None
    receta: str | None = None
    cantidad: int = 0
    errores: list[str] = []


class MezclaDetalle(BaseModel):
    id: int
    receta: str
    cantidad: int
    precio_unitario: float
    subtotal: float
    hecha: bool
    entregada: bool
    cancelada: bool


class PedidoDetalle(BaseModel):
    encontrado: bool
    id: str
    cliente: str | None = None
    fecha_entrega: date | None = None
    estado: str | None = None
    pagado: bool = False
    metodo_pago: str | None = None
    entregado: bool = False
    total: float = 0
    nota: str | None = None
    mezclas: list[MezclaDetalle] = []


class MezclaPendiente(BaseModel):
    mezcla_id: int
    pedido_id: str
    cliente: str
    receta: str
    cantidad: int
    fecha_entrega: date | None


class PedidoResumen(BaseModel):
    id: str
    cliente: str
    fecha_entrega: date | None
    estado: str
    pagado: bool
    metodo_pago: str | None
    entregado: bool
    total: float
    mezclas: int
    mezclas_hechas: int
    mezclas_entregadas: int = 0


class Agenda(BaseModel):
    por_hacer: list[MezclaPendiente] = []
    por_confirmar: list[PedidoResumen] = []
    por_entregar: list[PedidoResumen] = []
    por_cobrar: list[PedidoResumen] = []


class ResultadoConfirmacion(BaseModel):
    aplicada: bool
    mensaje: str


# ---------- Precio ----------

class ConsultarPrecioEntrada(BaseModel):
    producto: str = Field(min_length=1, max_length=80)


class PrecioProducto(BaseModel):
    encontrado: bool
    buscado: str
    id: str | None = None
    nombre: str | None = None
    contenido: float | None = None
    unidad: str | None = None
    precio_membresia: float | None = None
    precio_sin_membresia: float | None = None
    pv: float | None = None
    vigente: bool = True
    costo_por_gota: float | None = None
    otras_presentaciones: list[str] = []
    sugerencias: list[str] = []


# ---------- Recetas de Amaris ----------

class BuscarRecetaEntrada(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)


class IngredienteReceta(BaseModel):
    aceite: str
    gotas: float
    ml_en_inventario: float
    alcanza: bool


class PartidaCosto(BaseModel):
    concepto: str
    tipo: Literal["aceite", "relleno", "envase", "etiqueta"]
    cantidad: float
    unidad: str
    precio_unitario: float | None
    costo: float | None
    ya_no_se_vende: bool = False


class DesgloseCosto(BaseModel):
    partidas: list[PartidaCosto] = []
    total: float | None = None


class RecetaDetalle(BaseModel):
    encontrada: bool
    buscado: str
    id: str | None = None
    nombre: str | None = None
    envase: str | None = None
    portador: str | None = None
    diluir: bool | None = None
    escalable: bool = False
    ingredientes: list[IngredienteReceta] = []
    total_gotas: float = 0
    costo: float | None = None
    precio_sugerido: float | None = None
    precio_fijo: float | None = None
    desglose: list[PartidaCosto] = []
    alcanza_para_una: bool = False
    maximo: int = 0
    advertencias: list[str] = []
    sugerencias: list[str] = []


# ---------- Cotizar una mezcla libre ----------

class IngredienteCotizar(BaseModel):
    aceite: str = Field(min_length=1, max_length=60)
    gotas: float | None = Field(default=None, gt=0, le=500, description="Las gotas exactas que dijo Pau")


class IngredienteConGotas(BaseModel):
    aceite: str = Field(min_length=1, max_length=60)
    gotas: float = Field(gt=0, le=500)


class CotizarEntrada(BaseModel):
    """Una mezcla (ingredientes con gotas) o un aceite solo en vial o Touch (aceite_solo, sin gotas)."""
    ingredientes: list[IngredienteCotizar] = Field(default=[], max_length=10,
                                                   description="Mezcla: cada aceite con las gotas que dijo Pau")
    aceite_solo: str | None = Field(default=None, max_length=60,
                                    description="Un solo aceite en vial (lleno, puro) o Touch: el código pone las gotas")
    presentacion: Literal["vial", "touch"] | None = Field(default=None, description="Con aceite_solo: vial o touch")
    envase: str = Field(default="R10Ca", min_length=1, max_length=60,
                        description="Código o descripción: «R10Ca» (roll on 10 ml café), «vial 2 ml»")

    @model_validator(mode="after")
    def mezcla_o_aceite_solo(self):
        if bool(self.ingredientes) == bool(self.aceite_solo):
            raise ValueError("pon ingredientes con sus gotas (mezcla) o aceite_solo (vial o Touch), uno de los dos")
        if self.ingredientes and any(i.gotas is None for i in self.ingredientes):
            raise ValueError("en una mezcla cada aceite lleva las gotas que escribió Pau")
        return self


class Cotizacion(BaseModel):
    valida: bool
    presentacion: Literal["vial", "touch"] | None = None
    precio_fijo: float | None = None
    receta_id: str | None = None
    envase: str | None = None
    envase_id: str | None = None
    portador_id: str | None = None
    aceite_ids: list[str] = []
    envase_opciones: list[str] = []
    portador: str | None = None
    ingredientes: list[IngredienteReceta] = []
    no_encontrados: list[str] = []
    total_gotas: float = 0
    porcentaje_dilucion: float | None = None
    costo: float | None = None
    precio_sugerido: float | None = None
    desglose: list[PartidaCosto] = []
    alcanza: bool = False
    advertencias: list[str] = []


class NuevaRecetaEntrada(BaseModel):
    nombre: str = Field(min_length=2, max_length=60)
    ingredientes: list[IngredienteConGotas] = Field(min_length=1, max_length=10)
    envase: str = Field(default="R10Ca", min_length=1, max_length=60)
    precio_fijo: float | None = Field(default=None, ge=0)


class EscalarRecetaEntrada(BaseModel):
    receta: str = Field(min_length=1, max_length=80, description="La receta guardada que se toma de base")
    envase: str | None = Field(default=None, max_length=60,
                               description="El envase nuevo tal como lo dijo Pau: «vial 5 ml», «roll on 10 ml»")
    factor: float | None = Field(default=None, gt=0, le=50,
                                 description="Por cuánto multiplicar las gotas, solo si Pau lo dijo («× 5»)")
    nombre: str | None = Field(default=None, min_length=2, max_length=60,
                               description="Nombre de la receta nueva, solo si Pau lo dijo")

    @model_validator(mode="after")
    def envase_o_factor(self):
        if self.envase is None and self.factor is None:
            raise ValueError("Di el envase nuevo o por cuánto multiplicar")
        return self


class IngredienteNuevo(BaseModel):
    aceite_id: str
    aceite: str
    gotas: float


class PropuestaReceta(BaseModel):
    """Receta nueva antes de confirmar. No cambia nada por sí sola."""
    valida: bool
    nombre: str
    envase_id: str | None = None
    envase: str | None = None
    portador_id: str | None = None
    diluir: bool = True
    ingredientes: list[IngredienteNuevo] = []
    total_gotas: float = 0
    porcentaje_dilucion: float | None = None
    costo: float | None = None
    precio_sugerido: float | None = None
    precio_fijo: float | None = None
    errores: list[str] = []
    advertencias: list[str] = []


# ---------- Recetario de referencia ----------

class UsosAceiteEntrada(BaseModel):
    aceite: str = Field(min_length=1, max_length=80)


class AfeccionMencionada(BaseModel):
    afeccion: str
    fuentes: int
    delicada: bool


class Precaucion(BaseModel):
    grupo: str
    nivel: str
    razon: str | None
    fuente: str


class UsosAceite(BaseModel):
    encontrado: bool
    buscado: str
    id: str | None = None
    nombre: str | None = None
    afecciones: list[AfeccionMencionada] = []
    precauciones: list[Precaucion] = []
    dilucion_topica: str | None = None
    fotosensible: str | None = None
    ml_en_inventario: float = 0
    sugerencias: list[str] = []


GrupoSeguridad = Literal["perros", "gatos", "mascotas", "bebés", "niños", "embarazo", "lactancia", "epilepsia", "sol"]


class SeguridadEntrada(BaseModel):
    aceites: list[str] = Field(default=[], max_length=12,
                               description="Los aceites por los que pregunta Pau. Si dice «esos» o «¿son seguros?» "
                                           "después de una lista, copia aquí todos los aceites de esa lista. Vacío "
                                           "solo si pide la lista general del grupo («¿qué aceites no puedo usar en…?»).")
    grupo: GrupoSeguridad | None = Field(default=None,
                                         description="Para quién: perros, gatos, mascotas, bebés, niños, embarazo, "
                                                     "lactancia, epilepsia; «sol» si pregunta si mancha o quema con el sol")

    @model_validator(mode="after")
    def aceites_o_grupo(self):
        if not self.aceites and not self.grupo:
            raise ValueError("Pon los aceites, el grupo o ambos")
        return self


class SeguridadAceite(BaseModel):
    aceite: str
    advertencias: list[Precaucion] = []
    fotosensible: str | None = None
    dilucion_topica: str | None = None
    ml_en_inventario: float = 0


class SeguridadAceites(BaseModel):
    """Advertencias de aceites según las fuentes del recetario. Sin advertencia no quiere decir que sea seguro."""
    grupo: GrupoSeguridad | None = None
    lista_del_grupo: bool = False
    aceites: list[SeguridadAceite] = []
    no_encontrados: list[str] = []


class AceitePropiedades(BaseModel):
    aceite: str
    gotas: float
    afecciones: list[AfeccionMencionada] = []
    precauciones: list[Precaucion] = []
    fotosensible: str | None = None


class AfeccionComun(BaseModel):
    afeccion: str
    aceites: list[str]
    delicada: bool


class PropiedadesReceta(BaseModel):
    """Qué aporta cada aceite de una receta de Amaris según el recetario de referencia."""
    encontrada: bool
    buscado: str
    nombre: str | None = None
    aceites: list[AceitePropiedades] = []
    comunes: list[AfeccionComun] = []
    delicada: bool = False
    sugerencias: list[str] = []


Poblacion = Literal["adultos", "niños", "bebés", "embarazo", "lactancia", "mascotas"]


class AfeccionEntrada(BaseModel):
    afeccion: str = Field(min_length=1, max_length=80)
    poblacion: Poblacion | None = None
    limite: int = Field(default=5, ge=1, le=15)


class AceiteRecomendado(BaseModel):
    id: str
    nombre: str
    fuentes: int
    recetas: int
    ml_en_inventario: float
    advertencias: list[Precaucion] = []


class AceitesParaAfeccion(BaseModel):
    encontrada: bool
    buscado: str
    afeccion: str | None = None
    poblacion: str | None = None
    delicada: bool = False
    aceites: list[AceiteRecomendado] = []
    recetas_amaris: list[str] = []
    sugerencias: list[str] = []


class RecetaReferencia(BaseModel):
    id: str
    nombre: str
    fuente: str
    pagina: str | None
    poblacion: str | None
    forma: str | None
    envase: str | None
    ingredientes: list[str]
    instrucciones: str | None
    puedes_hacerla: bool
    alertas: list[str]


class RecetasParaAfeccion(BaseModel):
    encontrada: bool
    buscado: str
    afeccion: str | None = None
    delicada: bool = False
    total: int = 0
    recetas: list[RecetaReferencia] = []
    sugerencias: list[str] = []
