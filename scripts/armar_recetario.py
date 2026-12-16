"""Arma el recetario relacionado: fuentes, afecciones, aceites y recetas.

Entradas:
- data/limpio/inventario_limpio.xlsx        catálogo doTERRA y recetas de Amaris (de limpiar_excel.py)
- data/literatura_clasificacion.csv         fuentes (una por documento, más AMARIS)
- data/recetario/afecciones.csv             catálogo de afecciones con alias
- data/recetario/aceites_externos.csv       aceites que no son doTERRA (Young Living, genéricos)
- data/recetario/amaris_recetas.csv         afecciones e instrucciones de las recetas de Amaris
- data/recetario/fuentes/<FUENTE_ID>.json   recetas transcritas de cada documento
- data/recetario/usos/<FUENTE_ID>.json      referencias sin gotas (qué aceite sirve para qué)
- data/recetario/precauciones/<FUENTE_ID>.json  aceites a evitar en mascotas, embarazo, bebés

Salidas:
- data/limpio/recetario.xlsx
- data/limpio/reporte_recetario.md

Uso: py -X utf8 scripts/armar_recetario.py
"""

import csv
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import openpyxl
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from amaris.calculos import (  # noqa: E402
    POBLACIONES_SIN_AJUSTE, ajustar_gotas, gotas_objetivo_roll_on, ml_de_envase, porcentaje_dilucion,
)
from amaris.normalizar import clave  # noqa: E402
from amaris.recetario import (  # noqa: E402
    AceiteCatalogo, Afeccion, ArchivoFuente, ArchivoPrecauciones, ArchivoUsos, PrecaucionResuelta, ResolutorAceites,
    alertas_receta,
)

INVENTARIO = RAIZ / "data/limpio/inventario_limpio.xlsx"
FUENTES = RAIZ / "data/literatura_clasificacion.csv"
CARPETA = RAIZ / "data/recetario"
SALIDA = RAIZ / "data/limpio/recetario.xlsx"
REPORTE = RAIZ / "data/limpio/reporte_recetario.md"

FUENTE_AMARIS = "AMARIS"


def leer_csv(ruta: Path) -> list[dict]:
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        return [{k: (v.strip() if v else "") for k, v in fila.items()} for fila in csv.DictReader(archivo)]


def leer_hoja(libro, nombre: str) -> list[dict]:
    filas = list(libro[nombre].iter_rows(values_only=True))
    encabezados = filas[0]
    return [dict(zip(encabezados, fila)) for fila in filas[1:] if any(v is not None for v in fila)]


def separar(texto: str) -> list[str]:
    return [parte.strip() for parte in texto.split("|") if parte.strip()]


def cargar_afecciones() -> dict[str, Afeccion]:
    afecciones = {}
    dueno_alias = {}
    for fila in leer_csv(CARPETA / "afecciones.csv"):
        afeccion = Afeccion(
            id=fila["id"], nombre=fila["nombre"], categoria=fila["categoria"],
            sistema=fila["sistema"] or None, alias=separar(fila["alias"]),
            delicada=fila.get("delicada") == "sí",
        )
        if afeccion.id in afecciones:
            raise ValueError(f"Afección repetida: {afeccion.id}")
        for alias in [afeccion.nombre, *afeccion.alias]:
            llave = clave(alias)
            otro = dueno_alias.setdefault(llave, afeccion.id)
            if otro != afeccion.id:
                raise ValueError(f"El alias {alias!r} está en {otro} y en {afeccion.id}")
        afecciones[afeccion.id] = afeccion
    return afecciones


def cargar_aceites(libro) -> list[AceiteCatalogo]:
    aceites = []
    for fila in leer_hoja(libro, "catalogo"):
        es_perla = str(fila["nombre"] or "").startswith("Perlas")
        if not fila["es_aceite"] and not es_perla:
            continue
        aceites.append(AceiteCatalogo(
            id=str(fila["id"]), nombre=fila["nombre"], nombre_en=fila["nombre_en"],
            marca=fila["marca"] or "doTERRA", vigente=bool(fila["vigente"]), ya_diluido=bool(fila["ya_diluido"]),
        ))
    for fila in leer_csv(CARPETA / "aceites_externos.csv"):
        aceites.append(AceiteCatalogo(
            id=fila["id"], nombre=fila["nombre"], nombre_en=fila["nombre_en"] or None, marca=fila["marca"],
        ))
    return aceites


def forma_amaris(receta: dict) -> str:
    if receta["tipo"] == "difusor":
        return "difusor"
    envase = receta["envase_id"] or ""
    if envase.startswith("R"):
        return "roll-on"
    if envase.startswith("V"):
        return "vial puro"
    return "otro"


def recetas_amaris(libro, afecciones: dict, pendientes: list) -> tuple[list, list, list]:
    envases = {e["id"]: e for e in leer_hoja(libro, "envases")}
    extras = {f["receta_id"]: f for f in leer_csv(CARPETA / "amaris_recetas.csv")}
    ingredientes_por_receta = defaultdict(list)
    for ing in leer_hoja(libro, "receta_ingredientes"):
        ingredientes_por_receta[ing["receta_id"]].append(ing)

    recetas, ingredientes, relaciones = [], [], []
    for receta in leer_hoja(libro, "recetas"):
        if not receta["activa"]:
            continue
        extra = extras.get(receta["id"], {})
        envase = envases.get(receta["envase_id"], {})
        ml = envase.get("ml")
        propias = ingredientes_por_receta[receta["id"]]
        total = sum(i["gotas"] for i in propias)
        recetas.append({
            "id": receta["id"], "fuente_id": FUENTE_AMARIS, "nombre": receta["nombre"], "pagina": None,
            "autora": "Pau", "forma": forma_amaris(receta), "envase_id": receta["envase_id"],
            "envase": f"{envase.get('tipo', '')} {ml} ml".strip() if ml else receta["envase_id"],
            "envase_ml": ml, "base": receta["portador_id"] or ("puro" if not receta["diluir"] else None),
            "poblacion": "adultos", "vias": "tópica" if forma_amaris(receta) != "difusor" else "aromática",
            "total_gotas": total, "pct_aceite_esencial": porcentaje_dilucion(total, ml),
            "otros_ingredientes": None, "instrucciones": extra.get("instrucciones") or None,
            "nota": receta["nota"],
        })
        for ing in propias:
            ingredientes.append({
                "receta_id": receta["id"], "aceite_id": str(ing["aceite_id"]), "aceite": ing["aceite"],
                "nombre_original": ing["nombre_original"], "gotas": ing["gotas"], "partes": None,
            })
        if receta["tipo"] == "vial_aceite":
            continue
        ids = separar(extra.get("afecciones", ""))
        if not ids:
            pendientes.append(("Afección", f"{receta['id']} {receta['nombre']}", "Receta de Amaris sin afección asignada"))
        for afeccion_id in ids:
            if afeccion_id not in afecciones:
                raise ValueError(f"amaris_recetas.csv: {receta['id']} usa la afección desconocida {afeccion_id!r}")
            relaciones.append({"receta_id": receta["id"], "afeccion_id": afeccion_id, "estado": extra.get("estado") or "propuesta"})
    return recetas, ingredientes, relaciones


def recetas_literatura(resolutor: ResolutorAceites, afecciones: dict, fuentes: dict, pendientes: list, omitidas: list):
    recetas, ingredientes, relaciones = [], [], []
    for ruta in sorted((CARPETA / "fuentes").glob("*.json")):
        archivo = ArchivoFuente.model_validate(json.loads(ruta.read_text(encoding="utf-8")))
        if archivo.fuente_id != ruta.stem:
            raise ValueError(f"{ruta.name}: fuente_id {archivo.fuente_id!r} no coincide con el nombre del archivo")
        if archivo.fuente_id not in fuentes:
            raise ValueError(f"{ruta.name}: la fuente {archivo.fuente_id!r} no está en {FUENTES.name}")
        for omitida in archivo.omitidas:
            omitidas.append({"fuente_id": archivo.fuente_id, **omitida.model_dump()})
        for receta in archivo.recetas:
            receta_id = f"{archivo.fuente_id}-{receta.num:03d}"
            ml = ml_de_envase(receta.envase_cantidad, receta.envase_unidad)
            gotas = [i.gotas for i in receta.ingredientes if i.gotas is not None]
            total = sum(gotas) if gotas else None
            ajustadas = [None] * len(receta.ingredientes)
            objetivo = gotas_objetivo_roll_on(ml)
            if (receta.forma == "roll-on" and receta.poblacion not in POBLACIONES_SIN_AJUSTE and objetivo
                    and len(gotas) == len(receta.ingredientes) and total != objetivo):
                ajustadas = ajustar_gotas(gotas, objetivo)
            recetas.append({
                "id": receta_id, "fuente_id": archivo.fuente_id, "nombre": receta.nombre, "pagina": receta.pagina,
                "autora": receta.autora, "forma": receta.forma, "envase_id": None,
                "envase": f"{receta.envase_cantidad:g} {receta.envase_unidad}" if receta.envase_unidad else None,
                "envase_ml": ml, "base": receta.base, "poblacion": receta.poblacion, "vias": ", ".join(receta.vias),
                "total_gotas": total,
                "pct_aceite_esencial": porcentaje_dilucion(total, ml) if total and receta.base != "miel" else None,
                "total_gotas_ajustado": sum(ajustadas) if ajustadas[0] is not None else None,
                "otros_ingredientes": "; ".join(receta.otros_ingredientes) or None,
                "instrucciones": receta.instrucciones, "nota": receta.nota,
            })
            for ing, ajustada in zip(receta.ingredientes, ajustadas):
                aceite = resolutor.resolver(ing.aceite)
                if aceite is None:
                    pendientes.append(("Aceite", f"{receta_id} {ing.aceite}", "No está en el catálogo ni en aceites_externos.csv"))
                ingredientes.append({
                    "receta_id": receta_id, "aceite_id": aceite.id if aceite else None,
                    "aceite": aceite.nombre if aceite else None, "nombre_original": ing.aceite,
                    "gotas": ing.gotas, "gotas_ajustadas": ajustada, "partes": ing.partes,
                })
            for afeccion_id in receta.afecciones:
                if afeccion_id not in afecciones:
                    raise ValueError(f"{ruta.name} receta {receta.num}: afección desconocida {afeccion_id!r}")
                relaciones.append({"receta_id": receta_id, "afeccion_id": afeccion_id, "estado": "de la fuente"})
    return recetas, ingredientes, relaciones


def usos_referencia(resolutor: ResolutorAceites, afecciones: dict, fuentes: dict, pendientes: list) -> list[dict]:
    filas = []
    for ruta in sorted((CARPETA / "usos").glob("*.json")):
        archivo = ArchivoUsos.model_validate(json.loads(ruta.read_text(encoding="utf-8")))
        if archivo.fuente_id != ruta.stem or archivo.fuente_id not in fuentes:
            raise ValueError(f"{ruta.name}: fuente_id {archivo.fuente_id!r} no coincide o no está en {FUENTES.name}")
        for uso in archivo.usos:
            if uso.afeccion not in afecciones:
                raise ValueError(f"{ruta.name} uso {uso.num}: afección desconocida {uso.afeccion!r}")
            for nombre in uso.aceites:
                aceite = resolutor.resolver(nombre)
                if aceite is None:
                    pendientes.append(("Aceite", f"{archivo.fuente_id} uso {uso.num} {nombre}", "No está en el catálogo ni en aceites_externos.csv"))
                filas.append({
                    "fuente_id": archivo.fuente_id, "num": uso.num, "pagina": uso.pagina,
                    "titulo_original": uso.titulo_original, "afeccion_id": uso.afeccion,
                    "afeccion": afecciones[uso.afeccion].nombre,
                    "aceite_id": aceite.id if aceite else None, "aceite": aceite.nombre if aceite else None,
                    "nombre_original": nombre, "poblacion": uso.poblacion, "instrucciones": uso.instrucciones, "nota": uso.nota,
                })
    return filas


def cargar_precauciones(resolutor: ResolutorAceites, fuentes: dict, pendientes: list) -> list[dict]:
    filas = []
    for ruta in sorted((CARPETA / "precauciones").glob("*.json")):
        archivo = ArchivoPrecauciones.model_validate(json.loads(ruta.read_text(encoding="utf-8")))
        if archivo.fuente_id != ruta.stem or archivo.fuente_id not in fuentes:
            raise ValueError(f"{ruta.name}: fuente_id {archivo.fuente_id!r} no coincide o no está en {FUENTES.name}")
        for p in archivo.precauciones:
            aceite = resolutor.resolver(p.aceite)
            if aceite is None:
                pendientes.append(("Aceite", f"{archivo.fuente_id} precaución {p.aceite}", "No está en el catálogo ni en aceites_externos.csv"))
            filas.append({
                "fuente_id": archivo.fuente_id, "pagina": p.pagina, "aceite_id": aceite.id if aceite else None,
                "aceite": aceite.nombre if aceite else None, "nombre_original": p.aceite, "grupo": p.grupo,
                "nivel": p.nivel, "razon": p.razon,
            })
    return filas


def agregar_alertas(recetas: list[dict], ingredientes: list[dict], usos: list[dict], precauciones: list[dict], afecciones: dict):
    resueltas = [PrecaucionResuelta(**{k: p[k] for k in ("aceite_id", "aceite", "grupo", "nivel", "fuente_id")})
                 for p in precauciones if p["aceite_id"]]
    aceites_de = defaultdict(list)
    for ing in ingredientes:
        if ing["aceite_id"]:
            aceites_de[ing["receta_id"]].append(ing["aceite_id"])
    for receta in recetas:
        avisos = alertas_receta(receta["poblacion"], aceites_de[receta["id"]], resueltas)
        receta["alertas"] = "; ".join(avisos) or None
    for uso in usos:
        poblacion = uso["poblacion"] or ("mascotas" if afecciones[uso["afeccion_id"]].categoria == "mascotas" else "adultos")
        avisos = alertas_receta(poblacion, [uso["aceite_id"]], resueltas) if uso["aceite_id"] else []
        uso["alertas"] = "; ".join(avisos) or None


def aceite_afeccion(recetas, ingredientes, relaciones, usos, afecciones, aceites_por_id) -> list[dict]:
    fuente_de = {r["id"]: r["fuente_id"] for r in recetas}
    afecciones_de = defaultdict(set)
    for rel in relaciones:
        afecciones_de[rel["receta_id"]].add(rel["afeccion_id"])
    conteo = defaultdict(lambda: {"recetas": set(), "usos": set(), "fuentes": set()})
    for ing in ingredientes:
        if not ing["aceite_id"]:
            continue
        for afeccion_id in afecciones_de[ing["receta_id"]]:
            par = conteo[(ing["aceite_id"], afeccion_id)]
            par["recetas"].add(ing["receta_id"])
            par["fuentes"].add(fuente_de[ing["receta_id"]])
    for uso in usos:
        if not uso["aceite_id"]:
            continue
        par = conteo[(uso["aceite_id"], uso["afeccion_id"])]
        par["usos"].add(f"{uso['fuente_id']}#{uso['num']}")
        par["fuentes"].add(uso["fuente_id"])
    filas = []
    for (aceite_id, afeccion_id), datos in conteo.items():
        filas.append({
            "aceite_id": aceite_id, "aceite": aceites_por_id[aceite_id].nombre,
            "afeccion_id": afeccion_id, "afeccion": afecciones[afeccion_id].nombre,
            "delicada": afecciones[afeccion_id].delicada,
            "num_recetas": len(datos["recetas"]), "num_usos_referencia": len(datos["usos"]),
            "num_fuentes": len(datos["fuentes"]),
            "fuentes": ", ".join(sorted(datos["fuentes"])), "recetas": ", ".join(sorted(datos["recetas"])),
        })
    return sorted(filas, key=lambda f: (f["afeccion"], -f["num_fuentes"], -f["num_recetas"], f["aceite"]))


def tabla_aceites(ingredientes, usos, precauciones, aceites_por_id) -> list[dict]:
    recetas_por_aceite = defaultdict(set)
    for ing in ingredientes:
        if ing["aceite_id"]:
            recetas_por_aceite[ing["aceite_id"]].add(ing["receta_id"])
    afecciones_por_aceite = defaultdict(set)
    for uso in usos:
        if uso["aceite_id"]:
            afecciones_por_aceite[uso["aceite_id"]].add(uso["afeccion_id"])
    filas = []
    con_precaucion = {p["aceite_id"] for p in precauciones if p["aceite_id"]}
    for aceite_id in set(recetas_por_aceite) | set(afecciones_por_aceite) | con_precaucion:
        aceite = aceites_por_id[aceite_id]
        filas.append({
            "id": aceite.id, "nombre": aceite.nombre, "nombre_en": aceite.nombre_en, "marca": aceite.marca,
            "vigente": aceite.vigente, "num_recetas": len(recetas_por_aceite[aceite_id]),
            "num_afecciones_referencia": len(afecciones_por_aceite[aceite_id]),
        })
    return sorted(filas, key=lambda f: (-f["num_recetas"], f["nombre"]))


COLUMNAS = {
    "fuentes": ["id", "titulo", "autor_fuente", "marca", "tipo_documento", "prioridad_extraccion", "archivo", "num_recetas"],
    "afecciones": ["id", "nombre", "categoria", "sistema", "delicada", "alias", "num_recetas", "num_usos_referencia"],
    "aceites": ["id", "nombre", "nombre_en", "marca", "vigente", "num_recetas", "num_afecciones_referencia"],
    "recetas": [
        "id", "fuente_id", "nombre", "pagina", "autora", "forma", "envase_id", "envase", "envase_ml", "base",
        "poblacion", "vias", "total_gotas", "pct_aceite_esencial", "total_gotas_ajustado", "alertas", "otros_ingredientes", "instrucciones", "nota",
    ],
    "receta_ingredientes": ["receta_id", "aceite_id", "aceite", "nombre_original", "gotas", "gotas_ajustadas", "partes"],
    "receta_afecciones": ["receta_id", "afeccion_id", "estado"],
    "aceite_usos": [
        "fuente_id", "num", "pagina", "titulo_original", "afeccion_id", "afeccion", "aceite_id", "aceite",
        "nombre_original", "poblacion", "alertas", "instrucciones", "nota",
    ],
    "aceite_afeccion": [
        "afeccion_id", "afeccion", "delicada", "aceite_id", "aceite", "num_recetas", "num_usos_referencia",
        "num_fuentes", "fuentes", "recetas",
    ],
    "precauciones": ["fuente_id", "pagina", "aceite_id", "aceite", "nombre_original", "grupo", "nivel", "razon"],
    "recetas_omitidas": ["fuente_id", "num", "nombre", "pagina", "razon"],
    "pendientes": ["tema", "elemento", "problema"],
}

ANCHOS = {"alertas": 40, "razon": 70, "instrucciones": 70, "nota": 40, "nombre": 28, "titulo": 40, "alias": 40, "recetas": 40, "fuentes": 30, "elemento": 40, "problema": 50}

LEEME = [
    "Amaris Pociones · recetario relacionado",
    "",
    "Cómo se relacionan las hojas:",
    "fuentes.id ← recetas.fuente_id   (AMARIS = recetas propias de Pau)",
    "recetas.id ← receta_ingredientes.receta_id → aceites.id",
    "recetas.id ← receta_afecciones.receta_id → afecciones.id",
    "aceite_usos: referencias sin gotas (ej. A–Z doTERRA): qué aceites sugiere una fuente para una afección y cómo usarlos.",
    "aceite_afeccion: se deriva de recetas + aceite_usos; qué aceites se usan para cada afección, en cuántas recetas,",
    "   en cuántas referencias y de qué fuentes. Ordenada por número de fuentes que coinciden.",
    "precauciones: aceites que una fuente pide evitar o usar con cuidado en gatos, perros, embarazo, bebés o niños.",
    "recetas.alertas y aceite_usos.alertas: se calculan en código; la receta es para una población de riesgo y lleva un aceite con precaución",
    "   para ese grupo según alguna fuente (aunque la fuente de la receta no lo diga).",
    "afecciones.delicada = enfermedad grave: los aceites no sustituyen atención médica; el agente debe advertirlo.",
    "",
    "Calculado en código (amaris/calculos.py): envase_ml, total_gotas, pct_aceite_esencial, gotas_ajustadas.",
    "gotas_ajustadas / total_gotas_ajustado: regla de Pau, los roll-on se ajustan a 2 gotas por ml (20 en 10 ml) manteniendo",
    "   la proporción. Solo recetas de la literatura para adultos; no se tocan niños, bebés, embarazo, lactancia, mascotas",
    "   ni las recetas de Amaris. Las gotas originales de la fuente se conservan en la columna gotas.",
    "pct_aceite_esencial = gotas / (ml del envase × 16) × 100. En viales puros cerca de 100 es lo esperado.",
    "receta_afecciones.estado: 'de la fuente' (lo dice el documento), 'propuesta' (por el nombre, falta que Pau confirme), 'confirmada'.",
    "",
    "No editar este archivo a mano: se corrige en data/recetario/ y se vuelve a correr scripts/armar_recetario.py.",
]


def limpiar_celda(valor):
    if isinstance(valor, str):
        return ILLEGAL_CHARACTERS_RE.sub("", valor)
    return valor


def escribir_hoja(libro, titulo: str, filas: list[dict]):
    hoja = libro.create_sheet(titulo)
    columnas = COLUMNAS[titulo]
    hoja.append(columnas)
    for fila in filas:
        hoja.append([limpiar_celda(fila.get(c)) for c in columnas])
    for indice, nombre in enumerate(columnas, start=1):
        celda = hoja.cell(row=1, column=indice)
        celda.font = Font(bold=True)
        celda.fill = PatternFill("solid", fgColor="E8DFF5")
        hoja.column_dimensions[get_column_letter(indice)].width = ANCHOS.get(nombre, 14)
    for fila in hoja.iter_rows(min_row=2):
        for celda in fila:
            celda.alignment = Alignment(wrap_text=True, vertical="top")
    hoja.freeze_panes = "B2"
    hoja.auto_filter.ref = hoja.dimensions


def escribir_reporte(conteos: dict, pendientes: list, por_fuente: dict, omitidas: list):
    lineas = [
        "# Reporte del recetario",
        "",
        f"Generado por scripts/armar_recetario.py el {datetime.now():%d/%m/%Y %H:%M}.",
        "",
        "## Conteos",
        "",
        "| Tabla | Filas |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in conteos.items()],
        "",
        "## Recetas por fuente",
        "",
        "| Fuente | Recetas |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in sorted(por_fuente.items())],
        "",
        f"## Recetas omitidas ({len(omitidas)})",
        "",
        "| Fuente | # | Receta | Razón |",
        "|---|---|---|---|",
        *[f"| {o['fuente_id']} | {o['num']} | {o['nombre']} | {o['razon']} |" for o in omitidas],
        "",
        f"## Pendientes ({len(pendientes)})",
        "",
        "| Tema | Elemento | Problema |",
        "|---|---|---|",
        *[f"| {t} | {e} | {p} |" for t, e, p in pendientes],
        "",
    ]
    REPORTE.write_text("\n".join(lineas), encoding="utf-8")


def main():
    libro_inventario = openpyxl.load_workbook(INVENTARIO, read_only=True, data_only=True)
    afecciones = cargar_afecciones()
    aceites = cargar_aceites(libro_inventario)
    aceites_por_id = {a.id: a for a in aceites}
    resolutor = ResolutorAceites(aceites)
    fuentes = {f["id"]: f for f in leer_csv(FUENTES)}
    pendientes, omitidas = [], []

    rec_a, ing_a, rel_a = recetas_amaris(libro_inventario, afecciones, pendientes)
    rec_l, ing_l, rel_l = recetas_literatura(resolutor, afecciones, fuentes, pendientes, omitidas)
    recetas, ingredientes, relaciones = rec_a + rec_l, ing_a + ing_l, rel_a + rel_l
    usos = usos_referencia(resolutor, afecciones, fuentes, pendientes)
    precauciones = cargar_precauciones(resolutor, fuentes, pendientes)
    agregar_alertas(recetas, ingredientes, usos, precauciones, afecciones)

    por_fuente = defaultdict(int)
    for receta in recetas:
        por_fuente[receta["fuente_id"]] += 1
    por_afeccion = defaultdict(int)
    for rel in relaciones:
        por_afeccion[rel["afeccion_id"]] += 1
    usos_por_afeccion = defaultdict(set)
    for uso in usos:
        usos_por_afeccion[uso["afeccion_id"]].add((uso["fuente_id"], uso["num"]))

    filas_fuentes = [{**f, "num_recetas": por_fuente.get(f["id"], 0)} for f in fuentes.values()]
    filas_afecciones = [
        {**a.model_dump(), "alias": " | ".join(a.alias), "num_recetas": por_afeccion.get(a.id, 0),
         "num_usos_referencia": len(usos_por_afeccion[a.id])}
        for a in sorted(afecciones.values(), key=lambda a: a.nombre)
    ]
    tablas = {
        "fuentes": filas_fuentes,
        "afecciones": filas_afecciones,
        "aceites": tabla_aceites(ingredientes, usos, precauciones, aceites_por_id),
        "recetas": recetas,
        "receta_ingredientes": ingredientes,
        "receta_afecciones": relaciones,
        "aceite_usos": usos,
        "aceite_afeccion": aceite_afeccion(recetas, ingredientes, relaciones, usos, afecciones, aceites_por_id),
        "precauciones": precauciones,
        "recetas_omitidas": omitidas,
        "pendientes": [{"tema": t, "elemento": e, "problema": p} for t, e, p in pendientes],
    }

    libro = openpyxl.Workbook()
    leeme = libro.active
    leeme.title = "LEEME"
    for linea in LEEME:
        leeme.append([linea])
    leeme.column_dimensions["A"].width = 120
    leeme["A1"].font = Font(bold=True, size=14)
    for titulo, filas in tablas.items():
        escribir_hoja(libro, titulo, filas)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    libro.save(SALIDA)

    conteos = {titulo: len(filas) for titulo, filas in tablas.items()}
    escribir_reporte(conteos, pendientes, por_fuente, omitidas)
    for titulo, cantidad in conteos.items():
        print(f"{titulo:20} {cantidad}")
    print(f"→ {SALIDA.relative_to(RAIZ)} y {REPORTE.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
