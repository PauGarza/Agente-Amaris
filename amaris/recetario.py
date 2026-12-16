"""Modelos y reglas del recetario: afecciones, aceites y recetas con su fuente.

Las recetas de la literatura se transcriben a data/recetario/fuentes/<FUENTE_ID>.json
y se validan con estos modelos. Las cuentas viven en amaris/calculos.py.
"""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from amaris.normalizar import ALIAS, clave

Categoria = Literal["salud", "emociones", "belleza", "hogar", "mascotas", "espiritual", "perfumería"]

Forma = Literal[
    "roll-on", "spray", "difusor", "vial puro", "oral", "cápsula", "baño", "crema",
    "masaje", "compresa", "inhalación", "perfume", "shampoo", "mascarilla", "exfoliante", "bálsamo",
    "polvo", "vela", "otro",
]

Poblacion = Literal["adultos", "niños", "bebés", "embarazo", "lactancia", "mascotas", "todos"]

Via = Literal["tópica", "aromática", "interna"]

UnidadEnvase = Literal["ml", "oz", "taza", "cápsula", "vaso", "cucharada"]

ID_AFECCION = re.compile(r"^[a-z0-9_]+$")


class Afeccion(BaseModel):
    id: str
    nombre: str
    categoria: Categoria
    sistema: str | None = None
    alias: list[str] = []
    delicada: bool = False

    @field_validator("id")
    @classmethod
    def id_en_minusculas(cls, valor: str) -> str:
        if not ID_AFECCION.match(valor):
            raise ValueError(f"id de afección inválido: {valor!r} (solo minúsculas, números y _)")
        return valor


class Ingrediente(BaseModel):
    aceite: str
    gotas: float | None = Field(default=None, gt=0)
    partes: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def una_sola_medida(self):
        if (self.gotas is None) == (self.partes is None):
            raise ValueError(f"{self.aceite}: indica gotas o partes, no ambas ni ninguna")
        return self


class RecetaFuente(BaseModel):
    """Una receta tal como viene en el documento, sin cálculos."""

    num: int = Field(gt=0)
    nombre: str
    pagina: int | None = None
    autora: str | None = None
    forma: Forma
    envase_cantidad: float | None = None
    envase_unidad: UnidadEnvase | None = None
    base: str | None = None
    poblacion: Poblacion = "adultos"
    vias: list[Via] = Field(min_length=1)
    afecciones: list[str] = Field(min_length=1)
    ingredientes: list[Ingrediente] = Field(min_length=1)
    otros_ingredientes: list[str] = []
    instrucciones: str | None = None
    nota: str | None = None

    @model_validator(mode="after")
    def envase_completo(self):
        if (self.envase_cantidad is None) != (self.envase_unidad is None):
            raise ValueError(f"{self.nombre}: envase_cantidad y envase_unidad van juntos")
        return self


class RecetaOmitida(BaseModel):
    """Receta del documento que no se transcribe; se deja registro para no perderla."""

    num: int = Field(gt=0)
    nombre: str
    pagina: int | None = None
    razon: str


class ArchivoFuente(BaseModel):
    fuente_id: str
    recetas: list[RecetaFuente]
    omitidas: list[RecetaOmitida] = []

    @model_validator(mode="after")
    def numeros_unicos(self):
        numeros = [r.num for r in self.recetas] + [r.num for r in self.omitidas]
        repetidos = sorted({n for n in numeros if numeros.count(n) > 1})
        if repetidos:
            raise ValueError(f"{self.fuente_id}: números de receta repetidos {repetidos}")
        return self


class UsoFuente(BaseModel):
    """Una entrada de referencia: qué aceites sugiere el documento para una afección, sin gotas."""

    num: int = Field(gt=0)
    titulo_original: str
    pagina: int | None = None
    afeccion: str
    aceites: list[str] = Field(min_length=1)
    poblacion: Poblacion | None = None
    instrucciones: str | None = None
    nota: str | None = None


class ArchivoUsos(BaseModel):
    fuente_id: str
    usos: list[UsoFuente]

    @model_validator(mode="after")
    def numeros_unicos(self):
        numeros = [u.num for u in self.usos]
        if len(numeros) != len(set(numeros)):
            raise ValueError(f"{self.fuente_id}: números de uso repetidos")
        return self


GrupoRiesgo = Literal["todos", "gatos", "perros", "mascotas", "embarazo", "lactancia", "bebés", "niños", "epilepsia"]

NivelPrecaucion = Literal["evitar", "precaución"]

GRUPOS_POR_POBLACION: dict[str, set[str]] = {
    "mascotas": {"gatos", "perros", "mascotas"},
    "embarazo": {"embarazo"},
    "lactancia": {"lactancia"},
    "bebés": {"bebés", "niños"},
    "niños": {"niños"},
}


class Precaucion(BaseModel):
    """Un aceite que una fuente pide evitar o usar con cuidado en un grupo de riesgo."""

    aceite: str
    grupo: GrupoRiesgo
    nivel: NivelPrecaucion
    razon: str
    pagina: int | None = None


class ArchivoPrecauciones(BaseModel):
    fuente_id: str
    precauciones: list[Precaucion] = Field(min_length=1)


class PrecaucionResuelta(BaseModel):
    aceite_id: str
    aceite: str
    grupo: GrupoRiesgo
    nivel: NivelPrecaucion
    fuente_id: str


def alertas_receta(poblacion: str, aceite_ids: list[str], precauciones: list[PrecaucionResuelta]) -> list[str]:
    """Avisos para una receta cuya población es de riesgo y lleva aceites con precaución para ese grupo."""
    grupos = GRUPOS_POR_POBLACION.get(poblacion, set()) | {"todos"}
    avisos = []
    for p in precauciones:
        if p.grupo in grupos and p.aceite_id in aceite_ids:
            aviso = f"{p.nivel} {p.aceite} en {p.grupo} ({p.fuente_id})"
            if aviso not in avisos:
                avisos.append(aviso)
    return avisos


class AceiteCatalogo(BaseModel):
    id: str
    nombre: str
    nombre_en: str | None = None
    marca: str
    vigente: bool = True
    ya_diluido: bool = False


class ResolutorAceites:
    """Convierte el nombre de un aceite (español, inglés o alias) en el id del catálogo.

    Si un nombre coincide con varios productos, prefiere el vigente, sin diluir (no Touch)
    y cuyo nombre en español coincide exacto (TerraShield antes que TerraShield Spray).
    """

    def __init__(self, aceites: list[AceiteCatalogo]):
        self.aceites = {a.id: a for a in aceites}
        self.por_clave: dict[str, list[AceiteCatalogo]] = {}
        for aceite in aceites:
            for nombre in (aceite.nombre, aceite.nombre_en):
                if nombre:
                    self.por_clave.setdefault(clave(nombre), []).append(aceite)

    def resolver(self, nombre: str) -> AceiteCatalogo | None:
        llave = clave(nombre)
        if llave in ALIAS:
            llave = clave(ALIAS[llave])
        candidatos = self.por_clave.get(llave, [])
        if not candidatos:
            return None
        return sorted(candidatos, key=lambda a: (not a.vigente, a.ya_diluido, clave(a.nombre) != llave, a.id))[0]
