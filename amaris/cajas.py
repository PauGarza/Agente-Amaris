"""Acomodo físico de los frascos (reglas de Pau, 19 nov 2026).

- caja1 a caja4: un frasco por aceite, en orden alfabético por la etiqueta, 25 espacios por caja.
  Un aceite nuevo se mete en su lugar y los de después se recorren; si una caja se pasa de 25,
  su último frasco pasa al primer lugar de la caja siguiente.
- caja5: los repetidos (frascos de un aceite que ya tiene lugar en las cajas 1–4). Sin límite.
"""
from dataclasses import dataclass, field

from amaris.normalizar import clave

CAJAS = ["caja1", "caja2", "caja3", "caja4"]
CAPACIDAD = 25
CAJA_REPETIDOS = "caja5"


@dataclass
class Lugar:
    id: str
    etiqueta: str
    ubicacion: str
    posicion: int


@dataclass
class Cambio:
    id: str
    etiqueta: str
    de_ubicacion: str
    de_posicion: int
    a_ubicacion: str
    a_posicion: int


@dataclass
class Acomodo:
    ubicacion: str
    posicion: int
    anterior: str | None
    siguiente: str | None
    cambios: list[Cambio] = field(default_factory=list)

    @property
    def cambian_de_caja(self) -> list[Cambio]:
        return [c for c in self.cambios if c.de_ubicacion != c.a_ubicacion]


NUEVO = "__nuevo__"


def acomodar(lugares: list[Lugar], etiqueta_nueva: str) -> Acomodo | None:
    """Dónde va un aceite nuevo y qué frascos se recorren. None si las cajas 1–4 ya no tienen espacio.

    Un frasco que está antes de lo que le toca (ej. "Tumeric" al final de caja2) no se usa como referencia,
    para que no jale a los nuevos a un lugar equivocado.
    """
    if len(lugares) >= CAPACIDAD * len(CAJAS):
        return None
    cajas = {c: sorted((l for l in lugares if l.ubicacion == c), key=lambda l: l.posicion) for c in CAJAS}
    orden = [l for c in CAJAS for l in cajas[c]]
    nueva = clave(etiqueta_nueva)
    claves = [clave(l.etiqueta) for l in orden]
    fuera_de_orden = {k for k in range(len(orden) - 1) if claves[k] > claves[k + 1]}
    i = next((k for k in range(len(orden)) if k not in fuera_de_orden and claves[k] > nueva), len(orden))

    if i < len(orden):
        caja = orden[i].ubicacion
        indice = cajas[caja].index(orden[i])
    else:
        caja = next((c for c in reversed(CAJAS) if cajas[c]), CAJAS[0])
        indice = len(cajas[caja])
    cajas[caja].insert(indice, NUEVO)

    k = CAJAS.index(caja)
    while len(cajas[CAJAS[k]]) > CAPACIDAD:
        sobrante = cajas[CAJAS[k]].pop()
        cajas[CAJAS[k + 1]].insert(0, sobrante)
        k += 1

    destino, cambios = None, []
    for c in CAJAS:
        for posicion, lugar in enumerate(cajas[c], start=1):
            if lugar is NUEVO:
                destino = (c, posicion)
            elif (lugar.ubicacion, lugar.posicion) != (c, posicion):
                cambios.append(Cambio(lugar.id, lugar.etiqueta, lugar.ubicacion, lugar.posicion, c, posicion))
    return Acomodo(ubicacion=destino[0], posicion=destino[1],
                   anterior=orden[i - 1].etiqueta if i > 0 else None,
                   siguiente=orden[i].etiqueta if i < len(orden) else None, cambios=cambios)
