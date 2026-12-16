"""Limpia el Excel original de Amaris y la lista de precios doTERRA.

Genera:
- data/limpio/inventario_limpio.xlsx  (una hoja por tabla del esquema)
- data/limpio/reporte_limpieza.md      (qué se cambió y qué falta revisar)

Las decisiones de Pau están documentadas en data/decisiones_pau.md.
Uso: py -X utf8 scripts/limpiar_excel.py
"""
import math
import re
import sys
import warnings
from collections import Counter
from datetime import datetime
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from amaris.calculos import (ALTURA_LLENO_CM, COSTO_ETIQUETA, MARGEN, ML_AVISO_ACEITE, ML_CRITICO_ACEITE,  # noqa: E402
                             costo_por_gota, costo_receta, ml_desde_altura)
from amaris.calculos import precio_sugerido as calcular_precio_sugerido  # noqa: E402
from amaris.lista_precios import leer_lista_precios, separar_cantidad  # noqa: E402
from amaris.normalizar import ALIAS, clave  # noqa: E402
from amaris.recetas_excel import leer_bloques, leer_calculadora, leer_desgloce  # noqa: E402

warnings.filterwarnings("ignore")

EXCEL = RAIZ / "data/raw/inventario_Doterra.xlsx"
PDF = RAIZ / "data/raw/lista_precios_doterra_V22.pdf"
SALIDA = RAIZ / "data/limpio/inventario_limpio.xlsx"
REPORTE = RAIZ / "data/limpio/reporte_limpieza.md"

GOTAS_POR_ML = 16
ENVASE_DEFAULT = "R10Ca"
PORTADOR_DEFAULT = "AFC"

SECCIONES_ACEITE = {
    "Aceites Esenciales",
    "Mezclas de Aceites Esenciales",
    "Emotional Aromatherapy",
    "Colección Niños",
    "Cuidado Personal - HD Clear",
}

DILUCION_LIBRO = {
    "morado": ["Clavo", "Pimienta Negra", "Menta", "Hierbabuena"],
    "rosa": ["Canela", "Casia", "Orégano", "Tomillo"],
    "verde": [
        "Abedul", "Albahaca", "Árbol de Té", "Baya de Enebro", "Bergamota", "Cardamomo", "Cilantro",
        "Ciprés", "Arborvitae (Árbol de la Vida)", "Semilla de Cilantro", "Gaulteria", "Geranio",
        "Helicriso", "Limoncillo", "Hinojo", "Incienso", "Jengibre", "Lavanda", "Lima", "Limón", "Cedro",
        "Manzanilla Romana", "Salvia", "Toronja", "Mejorana", "Melissa", "Mirra", "Naranja", "Pachulí",
        "Romero", "Rosa", "Sándalo", "Vetiver", "Ylang Ylang",
    ],
}
GOTAS_TOUCH = {"verde": 25, "morado": 20, "rosa": 15, "sin dato": 20}

FOTOSENSIBLES = {
    "12-24 h sin sol (libro)": ["Bergamota"],
    "varias horas sin sol (libro)": ["Limón", "Lima", "Naranja", "Jengibre", "Zendocrine", "Elevation", "Citrus Bliss"],
    "precaución, cítrico": ["Toronja", "Mandarina", "Mandarina Verde", "Clementina", "Citrus Bloom", "Sunny Citrus"],
}

EXTRA_CATALOGO = [
    {"id": "SN-MELISSA", "nombre": "Melissa SN", "marca": "Shelo Nabel", "ml": 15.0, "precio_membresia": 269.0,
     "nota": "Precio de la hoja Calculadora Precios"},
    {"id": "DESC-THAI", "nombre": "Thai", "marca": "doTERRA"},
    {"id": "DESC-ALCARAVEA", "nombre": "Alcaravea", "marca": "doTERRA"},
    {"id": "DESC-BERGAMOT-MINT", "nombre": "Bergamot Mint", "marca": "doTERRA"},
    {"id": "DESC-ADAPTIVE", "nombre": "Adaptive", "marca": "doTERRA"},
    {"id": "DESC-SERENITY-BRISA", "nombre": "Serenity Brisa", "marca": "doTERRA", "ml": 15.0},
]
ALIAS_EXTRA = {"solace": "Clary Calm", "solace touch": "Clary Calm", "serenity brisa": "Serenity Brisa"}
NOMBRES_CORREGIDOS = {"Zedocrine": "Zendocrine", "Slavia Española": "Salvia Española", "Satureja ": "Satureja"}

CLIENTES_INACTIVOS = {"Mariana", "Fam Mariana"}
VENTAS_DESCARTADAS = {"gdl diciembre"}
FECHAS_CORREGIDAS = {"compra mariana febrero": datetime(2024, 2, 1)}
CAPTURA = RAIZ / "data/captura/captura_inicial.xlsx"

# Decisiones por receta: (hoja, celda) -> cambios. Ver data/decisiones_pau.md
DUPLICADAS = {
    ("Mezclas", "H2"): ("Mezclas", "E28"),
    ("Mezclas", "H16"): ("Desgloce Precios", "A66"),
    ("Mezclas", "Q9"): ("Desgloce Precios", "A53"),
    ("Calculadora Precios", "N14"): ("Mezclas", "Q16"),
}
VIAL_PURO = {"diluir": False, "portador": None}
DECISIONES = {
    ("Desgloce Precios", "A7"): {"nombre": "Menta vial 1 ml", "tipo": "vial_aceite", "envase": "V1Ca", "gotas": 16, **VIAL_PURO},
    ("Desgloce Precios", "A10"): {"nombre": "Naranja vial 1 ml", "tipo": "vial_aceite", "envase": "V1Ca", "gotas": 16, **VIAL_PURO},
    ("Desgloce Precios", "A13"): {"nombre": "Limón vial 1 ml", "tipo": "vial_aceite", "envase": "V1Ca", "gotas": 16, **VIAL_PURO},
    ("Desgloce Precios", "A16"): {"nombre": "Eucalipto vial 1 ml", "tipo": "vial_aceite", "envase": "V1Ca", "gotas": 16, **VIAL_PURO},
    ("Desgloce Precios", "A19"): {"nombre": "Toronja vial 1 ml", "tipo": "vial_aceite", "envase": "V1Ca", "gotas": 16, **VIAL_PURO},
    ("Desgloce Precios", "A47"): {"envase": "V5Ca", **VIAL_PURO},
    ("Desgloce Precios", "A53"): {
        "nombre": "Picazón", "envase": "V2Ca", **VIAL_PURO,
        "ingredientes": {"Melaleuca": 10, "Lavanda": 10, "Incienso": 4, "Copaiba": 3, "Geranio": 5},
        "nota": "Comezón en piernas (várices, diabetes). Ajustada de 35 a 32 gotas; el cliente lo diluye en 500 ml de crema",
    },
    ("Desgloce Precios", "A66"): {"envase": "V2Ca", **VIAL_PURO},
    ("Mezclas", "B2"): {"envase": ENVASE_DEFAULT, "nota": "En el Excel decía R10Tr; Pau usa café por defecto"},
    ("Mezclas", "B32"): {"multiplicar": 2},
    ("Mezclas", "E16"): {"ingredientes": {"Lavanda": 5, "Geranio": 5, "Cipres": 5, "Incienso": 3, "Helicriso": 2, "Deep Blue": 1}},
    ("Mezclas", "E28"): {"nombre": "Apapacho (versión Mezclas)", "activa": False,
                         "nota": "Versión vigente: la de Desgloce Precios (24 gotas)"},
    ("Mezclas", "H25"): {"nombre": "Acné", "ingredientes": {"Melaleuca": 8, "Lavanda": 5, "Geranio": 3, "Copaiba": 3, "Incienso": 2, "Cúrcuma": 1},
                         "nota": "Versión final; el Excel tenía 'Melaleuca 10+5' y 'Copaiba 0+4'"},
    ("Mezclas", "K21"): {"envase": "V2Ca", **VIAL_PURO,
                         "ingredientes": {"Geranio": 4, "Lavanda": 4, "Melaleuca": 7, "Incienso": 3, "Helicriso": 2, "Yarrow Pom": 1},
                         "nota": "Receta original ÷4 (iba en 200 ml de ácido hialurónico); el cliente lo pone en su crema"},
    ("Mezclas", "N2"): {"envase": "V1Ca", **VIAL_PURO},
    ("Mezclas", "N9"): {"nombre": "Estrías", "envase": "V5Ca", **VIAL_PURO},
    ("Mezclas", "Q2"): {"envase": "V1Ca", **VIAL_PURO, "nota": "El cliente lo diluye en 200 ml de shampoo"},
    ("Mezclas", "Q16"): {"multiplicar": 2},
    ("Mezclas", "Q22"): {"multiplicar": 2},
    ("Mezclas", "T2"): {"envase": "V5Ca", **VIAL_PURO},
    ("Mezclas", "T11"): {"envase": "P10Pl", "portador": "RICINO", "diluir": True},
    ("Mezclas", "T17"): {"multiplicar": 2},
    ("Mezclas", "T22"): {"multiplicar": 2},
    ("Mezclas", "W2"): {"multiplicar": 2},
    ("Mezclas", "W7"): {"multiplicar": 2},
    ("Mezclas", "W11"): {"nombre": "Moretón", "multiplicar": 2},
    ("Mezclas", "K29"): {"nombre": "Pulmón Touch"},
    ("Mezclas", "W18"): {"nombre": "Pulmón", "tipo": "difusor", "envase": "V1Ca", "escalable": True, **VIAL_PURO,
                         "nota": "Vial para difusor; se escala en proporción a 2 ml o 5 ml"},
    ("Mezclas", "Y18"): {"descartar": "Era la columna '20ml' de Pulmón 2ml; Pulmón difusor se escala en proporción"},
    ("Mezclas Difusor", "B2"): {"tipo": "difusor", "envase": "V1Ca", "escalable": True, **VIAL_PURO,
                                "nota": "Proporción base 3:3:2:1; se escala al vial que se venda"},
    ("Mezclas Difusor", "D2"): {"descartar": "Versión '2ml' con otra proporción (14:12:8:4); queda la base 3:3:2:1 escalada"},
    ("Mezclas Difusor", "F2"): {"tipo": "difusor", "envase": "V1Ca", "escalable": True, **VIAL_PURO},
    ("Calculadora Precios", "N20"): {"envase": ENVASE_DEFAULT, "nota": "En el Excel decía 'Roll on 2ml' y 'Coco 10'"},
}


class Pendientes:
    def __init__(self):
        self.items = []

    def agregar(self, tema: str, elemento: str, problema: str, propuesta: str = ""):
        self.items.append({"tema": tema, "elemento": elemento, "problema": problema, "propuesta": propuesta})


# ---------- Catálogo ----------

def limpiar_nombre_catalogo(nombre: str) -> tuple[str, bool]:
    lto = bool(re.search(r"\bLTO\b", nombre))
    limpio = re.sub(r"\s*\bLTO\b", "", nombre).strip()
    if limpio.startswith("Mezcla "):
        limpio = f"{limpio[len('Mezcla '):]} Mezcla"
    return NOMBRES_CORREGIDOS.get(limpio, NOMBRES_CORREGIDOS.get(nombre, limpio)), lto


def leer_hoja1(hoja) -> list[dict]:
    renglones = []
    for fila in hoja.iter_rows(min_row=3, max_row=hoja.max_row, values_only=True):
        if not isinstance(fila[0], (int, float)) or not fila[1]:
            continue
        precio = lambda v: float(str(v).replace("$", "").replace(",", "")) if v not in (None, "") else None  # noqa: E731
        renglones.append({
            "sku": str(int(fila[0])), "nombre_es": str(fila[1]).strip(), "nombre_en": (fila[2] or "").strip(),
            "contenido": fila[3], "precio_membresia": precio(fila[4]), "precio_sin_membresia": precio(fila[5]),
            "pv": precio(fila[6]),
        })
    return renglones


def construir_catalogo(lista_nueva: list[dict], lista_vieja: list[dict]) -> list[dict]:
    catalogo = {}
    for r in lista_nueva:
        nombre, lto = limpiar_nombre_catalogo(r["nombre_es"])
        if r["sku"] in catalogo:
            if r["seccion"] not in catalogo[r["sku"]]["secciones"]:
                catalogo[r["sku"]]["secciones"].append(r["seccion"])
            continue
        ml, unidad = separar_cantidad(r["contenido"])
        catalogo[r["sku"]] = {
            "id": r["sku"], "sku": r["sku"], "nombre": nombre, "nombre_en": r["nombre_en"], "marca": "doTERRA",
            "secciones": [r["seccion"]], "contenido": ml, "unidad": unidad,
            "precio_membresia": r["precio_membresia"], "precio_sin_membresia": r["precio_sin_membresia"],
            "pv": r["pv"], "vigente": True, "lto": lto, "fuente_precio": "Lista V22", "nota": "",
        }
    for r in lista_vieja:
        if r["sku"] in catalogo:
            continue
        nombre, lto = limpiar_nombre_catalogo(r["nombre_es"])
        ml, unidad = separar_cantidad(r["contenido"])
        catalogo[r["sku"]] = {
            "id": r["sku"], "sku": r["sku"], "nombre": nombre, "nombre_en": r["nombre_en"], "marca": "doTERRA",
            "secciones": ["Aceites Esenciales"], "contenido": ml, "unidad": unidad,
            "precio_membresia": r["precio_membresia"], "precio_sin_membresia": r["precio_sin_membresia"],
            "pv": r["pv"], "vigente": False, "lto": lto, "fuente_precio": "Lista anterior (Hoja1)",
            "nota": "No aparece en la lista V22",
        }
    for extra in EXTRA_CATALOGO:
        catalogo[extra["id"]] = {
            "id": extra["id"], "sku": None, "nombre": extra["nombre"], "nombre_en": "", "marca": extra["marca"],
            "secciones": ["Aceites Esenciales"], "contenido": extra.get("ml"), "unidad": "ml" if extra.get("ml") else None,
            "precio_membresia": extra.get("precio_membresia"), "precio_sin_membresia": None, "pv": None,
            "vigente": False, "lto": False, "fuente_precio": "Excel" if extra.get("precio_membresia") else "",
            "nota": extra.get("nota", "Descontinuado"),
        }
    filas = list(catalogo.values())
    dilucion = {clave(n): color for color, nombres in DILUCION_LIBRO.items() for n in nombres}
    sol = {clave(n): nivel for nivel, nombres in FOTOSENSIBLES.items() for n in nombres}
    for f in filas:
        f["es_aceite"] = f["unidad"] == "ml" and any(s in SECCIONES_ACEITE for s in f["secciones"])
        f["ya_diluido"] = f["es_aceite"] and bool(re.search(r"touch|roll on|kids", f["nombre"], re.IGNORECASE))
        f["dilucion_topica"] = dilucion.get(clave(f["nombre"]), "sin dato") if f["es_aceite"] else None
        f["gotas_touch"] = GOTAS_TOUCH[f["dilucion_topica"]] if f["es_aceite"] and not f["ya_diluido"] else None
        f["fotosensible"] = sol.get(clave(f["nombre"]), "")
    return filas


class Resolver:
    def __init__(self, catalogo: list[dict]):
        self.por_clave = {}
        for f in catalogo:
            self.por_clave.setdefault(clave(f["nombre"]), f)
        for f in catalogo:
            if f["nombre_en"]:
                self.por_clave.setdefault(clave(f["nombre_en"]), f)
        self.alias = {**ALIAS, **ALIAS_EXTRA}
        self.usados = Counter()

    def buscar(self, nombre: str, touch: bool = False) -> dict | None:
        k = clave(nombre)
        candidatos = [f"{k} touch", k] if touch else [k]
        for c in candidatos:
            if c in self.alias:
                destino = self.por_clave.get(clave(self.alias[c]))
                if destino:
                    if c != clave(destino["nombre"]):
                        self.usados[(nombre.strip(), destino["nombre"])] += 1
                    return destino
            if c in self.por_clave:
                destino = self.por_clave[c]
                if clave(nombre) != clave(destino["nombre"]):
                    self.usados[(nombre.strip(), destino["nombre"])] += 1
                return destino
        return None


# ---------- Inventario ----------

def leer_frascos(hoja, resolver: Resolver, catalogo_por_id: dict, pendientes: Pendientes) -> list[dict]:
    frascos = []
    # El bloque Touch (columnas E:G) es inventario personal de Pau: no se usa para mezclas.
    bloques = [(1, 2, 3, False, "Inventario aceites")]
    for col_nombre, col_ml, col_cond, es_touch, origen in bloques:
        for fila in range(2, hoja.max_row + 1):
            nombre = hoja.cell(fila, col_nombre).value
            if not isinstance(nombre, str) or not nombre.strip():
                continue
            ml = hoja.cell(fila, col_ml).value
            condicion = (hoja.cell(fila, col_cond).value or "").strip()
            producto = resolver.buscar(nombre, touch=es_touch)
            estado = "cerrado" if "cerrado" in condicion.lower() else "abierto"
            ubicacion = condicion if condicion and "cerrado" not in condicion.lower() else ""
            ml_num = float(ml) if isinstance(ml, (int, float)) else None
            nota = ""
            if producto is None:
                pendientes.agregar("Inventario", nombre.strip(), "No se encontró en el catálogo", "Revisar nombre")
            elif producto["contenido"] and ml_num and abs(producto["contenido"] - ml_num) > 0.01:
                nota = f"El catálogo dice {producto['contenido']:g} ml"
            frascos.append({
                "id": f"F{len(frascos) + 1:03d}",
                "aceite_id": producto["id"] if producto else None,
                "aceite": producto["nombre"] if producto else None,
                "nombre_original": nombre.strip(),
                "ml_frasco": ml_num,
                "estado": estado,
                "ml_restantes": ml_num if estado == "cerrado" else None,
                "ubicacion": ubicacion,
                "origen": f"{origen} fila {fila}",
                "nota": nota,
            })
    return frascos


def leer_otros_productos(hoja, resolver: Resolver) -> list[dict]:
    otros = []
    for fila in range(2, hoja.max_row + 1):
        nombre = hoja.cell(fila, 9).value
        if not isinstance(nombre, str) or not nombre.strip():
            continue
        cantidad = hoja.cell(fila, 10).value
        numero, unidad = separar_cantidad(cantidad)
        producto = resolver.buscar(nombre)
        otros.append({
            "id": f"O{len(otros) + 1:03d}",
            "nombre": nombre.strip(),
            "producto_id": producto["id"] if producto else None,
            "producto_catalogo": producto["nombre"] if producto else None,
            "contenido": numero,
            "unidad": unidad,
            "estado": "cerrado" if "cerrado" in str(hoja.cell(fila, 11).value or "").lower() else "",
            "origen": f"Inventario fila {fila}",
        })
    return otros


def leer_envases(inventario, calculadora, pendientes: Pendientes) -> list[dict]:
    envases = {}
    for fila in range(2, inventario.max_row + 1):
        codigo = inventario.cell(fila, 18).value
        if not codigo:
            continue
        envases[codigo] = {
            "id": codigo, "tipo": str(inventario.cell(fila, 13).value).strip().lower(),
            "ml": inventario.cell(fila, 14).value, "color": str(inventario.cell(fila, 15).value or "").strip().lower(),
            "cantidad": inventario.cell(fila, 16).value, "umbral": None,
            "costo_paquete": None, "piezas_paquete": None, "link": inventario.cell(fila, 17).value or "",
        }
    tipos = {"R": "roll on", "V": "vial", "P": "pestañas", "F": "frasco"}
    colores = {"Ca": "café", "Tr": "transparente", "Az": "azul", "Ro": "rosa", "Ve": "verde", "Pl": "plateado"}
    for fila in range(188, 201):
        codigo = calculadora.cell(fila, 2).value
        if not isinstance(codigo, str) or not re.match(r"^[A-Z]\d+[A-Z][a-z]$", codigo):
            continue
        envase = envases.setdefault(codigo, {
            "id": codigo, "tipo": tipos[codigo[0]], "ml": float(re.findall(r"\d+", codigo)[0]),
            "color": colores.get(codigo[-2:], ""), "cantidad": None, "umbral": None,
            "costo_paquete": None, "piezas_paquete": None, "link": "",
        })
        envase["costo_paquete"] = calculadora.cell(fila, 4).value
        envase["piezas_paquete"] = calculadora.cell(fila, 5).value
    return sorted(envases.values(), key=lambda e: e["id"])


# ---------- Captura de Pau (conteo físico, envases, otros productos) ----------

AMARILLO = PatternFill("solid", fgColor="FFF2CC")
CAMPOS_FRASCO = ["estado", "ubicacion", "cm_aceite", "ml_restantes"]
CAMPOS_ENVASE = ["cantidad", "costo_paquete", "piezas_paquete", "umbral"]
CAMPOS_OTRO = ["estado"]
COLUMNAS_FRASCO = ["id", "aceite", "nombre_original", "ml_frasco", "estado", "ubicacion", "cm_aceite", "ml_restantes"]
COLUMNAS_ENVASE = ["id", "tipo", "ml", "color", "cantidad", "costo_paquete", "piezas_paquete", "umbral"]
COLUMNAS_OTRO = ["id", "nombre", "contenido", "unidad", "estado"]
COLUMNAS_FRASCO_NUEVO = ["aceite", "ml_frasco", "estado", "cm_aceite", "ml_restantes", "ubicacion", "nota"]
COLUMNAS_OTRO_NUEVO = ["nombre", "contenido", "unidad", "estado", "piezas", "nota"]

INSTRUCCIONES = [
    ("Captura inicial · Amaris", True),
    ("Llena solo las celdas amarillas. Lo que dejes vacío conserva el valor del Excel original.", False),
    ("Después corre: py -X utf8 scripts/limpiar_excel.py  (este archivo no se borra ni se sobrescribe).", False),
    ("", False),
    ("Hoja frascos", True),
    ("cm_aceite: con una regla, los cm de aceite desde la base del frasco hasta la línea del líquido.", False),
    ("  Referencia de frasco lleno: 15 ml = 4 cm · 5 ml = 3.5 cm. El script convierte cm a ml.", False),
    ("ml_restantes: solo si sabes los ml directamente; si llenas cm_aceite, déjalo vacío. Los cerrados ya traen el tamaño completo.", False),
    ("estado: abierto, cerrado o vacío (se terminó). ubicacion: dónde está, si no es en casa (ej. Casa de Mariana).", False),
    ("Si un frasco ya no existe, ponle estado 'vacío' y ml_restantes 0.", False),
    ("", False),
    ("Hoja envases", True),
    ("cantidad: piezas que tienes hoy. costo_paquete y piezas_paquete: lo que pagaste y cuántas venían.", False),
    ("umbral: cuando tengas esta cantidad o menos, el agente te avisa que compres.", False),
    ("", False),
    ("Hoja otros_productos", True),
    ("estado: abierto, cerrado o vacío. Con 'vacío' el producto sale del inventario.", False),
    ("", False),
    ("Hojas frascos_nuevos, envases_nuevos y otros_nuevos", True),
    ("Lo que tienes y no estaba en el Excel. Un renglón por frasco; en otros_nuevos, piezas = cuántos iguales tienes.", False),
    ("Si no pones estado se toma como cerrado.", False),
]


def llenar_hoja(wb, titulo: str, filas: list[dict], columnas: list[str], editables: list[str]):
    h = wb.create_sheet(titulo)
    h.append(columnas)
    for f in filas:
        h.append([f.get(c) for c in columnas])
    for celda in h[1]:
        celda.font = Font(name="Arial", bold=True)
    for fila in h.iter_rows(min_row=2, max_row=max(h.max_row, 30), max_col=len(columnas)):
        for celda in fila:
            celda.font = Font(name="Arial")
            if columnas[celda.column - 1] in editables:
                celda.fill = AMARILLO
    for i, c in enumerate(columnas, start=1):
        largo = max([len(c)] + [len(str(h.cell(r, i).value or "")) for r in range(2, h.max_row + 1)])
        h.column_dimensions[get_column_letter(i)].width = min(max(10, largo + 2), 40)
    h.freeze_panes = "A2"
    return h


def hojas_de_captura(frascos: list[dict], envases: list[dict], otros: list[dict]) -> list[tuple]:
    orden = sorted(frascos, key=lambda f: (f["estado"] != "abierto", clave(f["aceite"] or f["nombre_original"])))
    return [
        ("frascos", orden, COLUMNAS_FRASCO, CAMPOS_FRASCO),
        ("envases", envases, COLUMNAS_ENVASE, CAMPOS_ENVASE),
        ("otros_productos", otros, COLUMNAS_OTRO, CAMPOS_OTRO),
        ("frascos_nuevos", [], COLUMNAS_FRASCO_NUEVO, COLUMNAS_FRASCO_NUEVO),
        ("envases_nuevos", [], COLUMNAS_ENVASE, COLUMNAS_ENVASE),
        ("otros_nuevos", [], COLUMNAS_OTRO_NUEVO, COLUMNAS_OTRO_NUEVO),
    ]


def escribir_instrucciones(hoja):
    hoja.delete_rows(1, hoja.max_row)
    for i, (texto, negrita) in enumerate(INSTRUCCIONES, start=1):
        hoja.cell(i, 1, texto).font = Font(name="Arial", bold=negrita, size=12 if negrita else 10)
    hoja.column_dimensions["A"].width = 110


def preparar_captura(frascos: list[dict], envases: list[dict], otros: list[dict]) -> bool:
    """Crea la captura si no existe, o le agrega las hojas que le falten. Nunca borra lo capturado.

    Devuelve True si la captura ya existía."""
    from openpyxl.worksheet.datavalidation import DataValidation

    existia = CAPTURA.exists()
    if existia:
        wb = openpyxl.load_workbook(CAPTURA)
        hoja = wb["instrucciones"]
    else:
        wb = openpyxl.Workbook()
        hoja = wb.active
        hoja.title = "instrucciones"
    faltantes = [h for h in hojas_de_captura(frascos, envases, otros) if h[0] not in wb.sheetnames]
    if existia and not faltantes:
        return True
    escribir_instrucciones(hoja)
    for titulo, filas, columnas, editables in faltantes:
        h = llenar_hoja(wb, titulo, filas, columnas, editables)
        if "estado" in columnas:
            letra = get_column_letter(columnas.index("estado") + 1)
            validacion = DataValidation(type="list", formula1='"abierto,cerrado,vacío"', allow_blank=True)
            h.add_data_validation(validacion)
            validacion.add(f"{letra}2:{letra}{max(h.max_row, 30)}")
    CAPTURA.parent.mkdir(parents=True, exist_ok=True)
    wb.save(CAPTURA)
    return existia


def medir_frasco(frasco: dict, pendientes: Pendientes):
    if frasco.get("cm_aceite") in (None, ""):
        return
    try:
        frasco["ml_restantes"] = ml_desde_altura(frasco["ml_frasco"], float(frasco["cm_aceite"]))
    except (TypeError, ValueError) as error:
        pendientes.agregar("Captura", f"{frasco['id']} {frasco['aceite'] or frasco['nombre_original']}", str(error),
                           "Revisar la medida o capturar ml_restantes directo")


def renglones(wb, titulo: str):
    if titulo not in wb.sheetnames:
        return
    hoja = wb[titulo]
    columnas = [c.value for c in hoja[1]]
    for numero, valores in enumerate(hoja.iter_rows(min_row=2, values_only=True), start=2):
        if any(v not in (None, "") for v in valores):
            yield numero, dict(zip(columnas, valores))


def aplicar_cambios(wb, frascos, envases, otros, pendientes: Pendientes):
    for titulo, filas, campos, nombre in (("frascos", frascos, CAMPOS_FRASCO, "nombre_original"),
                                          ("envases", envases, CAMPOS_ENVASE, None),
                                          ("otros_productos", otros, CAMPOS_OTRO, "nombre")):
        por_id = {f["id"]: f for f in filas}
        for _, capturado in renglones(wb, titulo):
            destino = por_id.get(capturado.get("id"))
            if destino is None:
                continue
            if nombre and capturado.get(nombre) != destino[nombre]:
                pendientes.agregar("Captura", capturado["id"], f"El id no corresponde al mismo renglón del Excel ({titulo})",
                                   "Revisar data/captura/captura_inicial.xlsx")
                continue
            for campo in campos:
                if capturado.get(campo) not in (None, ""):
                    destino[campo] = capturado[campo]
            if titulo == "frascos":
                medir_frasco(destino, pendientes)


def agregar_nuevos(wb, frascos, envases, otros, resolver: Resolver, pendientes: Pendientes):
    for fila, nuevo in renglones(wb, "frascos_nuevos"):
        nombre = str(nuevo.get("aceite") or "").strip()
        if not nombre:
            continue
        producto = resolver.buscar(nombre)
        if producto is None:
            pendientes.agregar("Captura", nombre, "Frasco nuevo que no está en el catálogo", "Revisar nombre o agregar alias")
        ml_frasco = float(nuevo["ml_frasco"]) if nuevo.get("ml_frasco") not in (None, "") else None
        estado = nuevo.get("estado") or "cerrado"
        ml_restantes = nuevo.get("ml_restantes")
        if ml_restantes in (None, "") and estado == "cerrado":
            ml_restantes = ml_frasco
        frasco = {
            "id": f"F{len(frascos) + 1:03d}",
            "aceite_id": producto["id"] if producto else None,
            "aceite": producto["nombre"] if producto else None,
            "nombre_original": nombre,
            "ml_frasco": ml_frasco,
            "estado": estado,
            "cm_aceite": nuevo.get("cm_aceite"),
            "ml_restantes": ml_restantes,
            "ubicacion": nuevo.get("ubicacion") or "",
            "origen": f"Captura frascos_nuevos fila {fila}",
            "nota": nuevo.get("nota") or "",
        }
        medir_frasco(frasco, pendientes)
        frascos.append(frasco)

    existentes = {e["id"] for e in envases}
    for fila, nuevo in renglones(wb, "envases_nuevos"):
        if not nuevo.get("id") or nuevo["id"] in existentes:
            pendientes.agregar("Captura", f"envases_nuevos fila {fila}", "Falta id o ya existe", "Usar un id nuevo")
            continue
        envases.append({**{c: nuevo.get(c) for c in COLUMNAS_ENVASE}, "link": ""})
        existentes.add(nuevo["id"])
    envases.sort(key=lambda e: e["id"])

    for fila, nuevo in renglones(wb, "otros_nuevos"):
        nombre = str(nuevo.get("nombre") or "").strip()
        if not nombre:
            continue
        producto = resolver.buscar(nombre)
        for _ in range(int(nuevo.get("piezas") or 1)):
            otros.append({
                "id": f"O{len(otros) + 1:03d}",
                "nombre": nombre,
                "producto_id": producto["id"] if producto else None,
                "producto_catalogo": producto["nombre"] if producto else None,
                "contenido": nuevo.get("contenido"),
                "unidad": nuevo.get("unidad"),
                "estado": nuevo.get("estado") or "cerrado",
                "origen": f"Captura otros_nuevos fila {fila}",
            })


def aplicar_captura(frascos, envases, otros, resolver: Resolver, pendientes: Pendientes) -> bool:
    if not preparar_captura(frascos, envases, otros):
        return False
    wb = openpyxl.load_workbook(CAPTURA, data_only=True)
    aplicar_cambios(wb, frascos, envases, otros, pendientes)
    agregar_nuevos(wb, frascos, envases, otros, resolver, pendientes)
    otros[:] = [o for o in otros if o["estado"] != "vacío"]
    return True


def pendientes_de_captura(frascos: list[dict], envases: list[dict], pendientes: Pendientes):
    sin_nivel = sum(1 for f in frascos if f["ml_restantes"] is None)
    if sin_nivel:
        pendientes.agregar("Captura", f"{sin_nivel} frascos", "Falta cuánto queda (ml_restantes)",
                           "Llenar data/captura/captura_inicial.xlsx")
    for e in envases:
        faltan = [c for c in CAMPOS_ENVASE if e.get(c) in (None, "")]
        if faltan:
            pendientes.agregar("Captura", f"Envase {e['id']}", f"Falta: {', '.join(faltan)}",
                               "Llenar data/captura/captura_inicial.xlsx")


def leer_portadores(calculadora, catalogo_por_id: dict) -> list[dict]:
    coco = catalogo_por_id["31640508"]
    portadores = [{
        "id": "AFC", "nombre": "Aceite Fraccionado de Coco", "aceite_id": coco["id"],
        "ml_paquete": coco["contenido"], "costo_paquete": coco["precio_membresia"], "fuente": "Lista V22",
    }]
    for fila, codigo in ((188, "ALMENDRAS"), (189, "RICINO")):
        portadores.append({
            "id": codigo, "nombre": calculadora.cell(fila, 2).value, "aceite_id": None,
            "ml_paquete": calculadora.cell(fila, 3).value, "costo_paquete": calculadora.cell(fila, 4).value,
            "fuente": "Calculadora Precios (Extras)",
        })
    return portadores


# ---------- Recetas ----------

def preparar_recetas(wb, resolver: Resolver, envases: dict, pendientes: Pendientes):
    precios = {clave(r[0]): r[2] for r in wb["Catálogo con Precios"].iter_rows(min_row=2, values_only=True) if r[0]}
    crudas = (
        leer_desgloce(wb["Desgloce Precios"], precios)
        + leer_bloques(wb["Mezclas"], [2, 5, 8, 11, 14, 17, 20, 23], 2)
        + leer_bloques(wb["Mezclas Difusor"], [2, 6], 2)
        + leer_calculadora(wb["Calculadora Precios"])
    )
    por_origen = {(r["hoja"], r["celda"]): r for r in crudas}
    recetas, ingredientes, descartadas = [], [], []
    for cruda in crudas:
        origen = (cruda["hoja"], cruda["celda"])
        if origen in DUPLICADAS:
            original = por_origen[DUPLICADAS[origen]]

            def huella(receta):
                return {((resolver.buscar(i["nombre"]) or {}).get("id"), i["gotas"]) for i in receta["ingredientes"]}

            iguales = huella(cruda) == huella(original)
            if not iguales:
                pendientes.agregar("Recetas", cruda["nombre_original"], "Marcada como duplicada pero sus gotas difieren",
                                   "Revisar")
            continue
        d = DECISIONES.get(origen, {})
        if d.get("descartar"):
            descartadas.append({"receta": cruda["nombre_original"], "origen": f"{origen[0]}!{origen[1]}",
                                "razon": d["descartar"]})
            continue
        es_desgloce = cruda["hoja"] == "Desgloce Precios"
        envase = d.get("envase") or cruda["envase"] or ENVASE_DEFAULT
        if es_desgloce and "portador" not in d:
            portador = "AFC" if cruda["portador"] else None
        elif "portador" in d:
            portador = d["portador"]
        else:
            portador = PORTADOR_DEFAULT
        diluir = d.get("diluir", portador is not None)
        receta_id = f"R{len(recetas) + 1:03d}"
        multiplicar = d.get("multiplicar", 1)
        if "ingredientes" in d:
            lista = [{"nombre": n, "gotas": g, "nota": None} for n, g in d["ingredientes"].items()]
        elif "gotas" in d:
            lista = [{**cruda["ingredientes"][0], "gotas": d["gotas"]}]
        else:
            lista = cruda["ingredientes"]
        total = 0
        for ing in lista:
            producto = resolver.buscar(ing["nombre"])
            gotas = ing["gotas"] * multiplicar if ing["gotas"] is not None else None
            total += gotas or 0
            if producto is None:
                pendientes.agregar("Recetas", f"{cruda['nombre_original']}: {ing['nombre']}", "Ingrediente sin catálogo",
                                   "Revisar nombre")
            ingredientes.append({
                "receta_id": receta_id, "receta": None, "aceite_id": producto["id"] if producto else None,
                "aceite": producto["nombre"] if producto else None, "nombre_original": ing["nombre"], "gotas": gotas,
            })
        nombre = d.get("nombre") or cruda["nombre"]
        for ing in ingredientes:
            if ing["receta_id"] == receta_id:
                ing["receta"] = nombre
        notas = [d["nota"]] if d.get("nota") else []
        if multiplicar != 1:
            notas.append(f"Receta original x{multiplicar}")
        capacidad = envases.get(envase, {}).get("ml")
        if d.get("activa", True) and capacidad and total / GOTAS_POR_ML > capacidad + 1e-9:
            pendientes.agregar("Recetas", nombre, f"{total:g} gotas ({total / GOTAS_POR_ML:.2f} ml) no caben en {envase} ({capacidad:g} ml)",
                               "Cambiar envase o bajar gotas")
        if d.get("pendiente"):
            pendientes.agregar("Recetas", nombre, d["pendiente"])
        recetas.append({
            "id": receta_id, "nombre": nombre, "tipo": d.get("tipo", "mezcla"), "envase_id": envase,
            "portador_id": portador if diluir else None, "diluir": diluir, "escalable": d.get("escalable", False),
            "total_gotas": total, "precio_fijo": cruda["precio_publico"], "usa_etiqueta": True,
            "activa": d.get("activa", True), "origen": f"{cruda['hoja']}!{cruda['celda']}",
            "nombre_original": cruda["nombre_original"], "nota": "; ".join(notas),
        })
    nombres = Counter(r["nombre"] for r in recetas)
    for nombre, veces in nombres.items():
        if veces > 1:
            pendientes.agregar("Recetas", nombre, f"Nombre repetido {veces} veces", "Renombrar")
    return recetas, ingredientes, descartadas


def precio_sugerido(receta: dict, ingredientes: list[dict], catalogo_por_id: dict, envases: dict, portadores: dict):
    costos = []
    for ing in ingredientes:
        producto = catalogo_por_id.get(ing["aceite_id"])
        por_gota = costo_por_gota(producto["precio_membresia"], producto["contenido"]) if producto else None
        if por_gota is None or ing["gotas"] is None:
            return None, None
        costos.append(ing["gotas"] * por_gota)
    envase = envases.get(receta["envase_id"])
    if not envase or not envase["costo_paquete"]:
        return None, None
    costo_ml_portador = None
    if receta["diluir"] and receta["portador_id"]:
        portador = portadores[receta["portador_id"]]
        costo_ml_portador = portador["costo_paquete"] / portador["ml_paquete"]
    costo = costo_receta(costos, envase["costo_paquete"] / envase["piezas_paquete"], envase["ml"],
                         receta["total_gotas"], costo_ml_portador)
    return costo, calcular_precio_sugerido(costo)


# ---------- Ventas ----------

def leer_ventas(hoja, recetas: list[dict], pendientes: Pendientes):
    por_nombre = {clave(r["nombre"]): r for r in recetas if r["activa"]}
    equivalencias = {
        "naranja 1ml": "naranja vial 1 ml",
        "crecimiento de cabello": "crecimiento",
        "puffybegone": "bolsas ojos",
        "glow piel seca roll on": "piel seca",
        "glow piel seca concentrado": "piel seca",
    }
    clientes, ventas = {}, []
    for fila in range(2, hoja.max_row + 1):
        fecha, producto, cantidad, precio, total, cliente = (hoja.cell(fila, c).value for c in range(1, 7))
        if not producto or clave(producto) in VENTAS_DESCARTADAS:
            continue
        if clave(producto) in FECHAS_CORREGIDAS:
            fecha = FECHAS_CORREGIDAS[clave(producto)]
        if isinstance(fecha, str):
            for formato in ("%d/%m/%y", "%d/%m/%Y"):
                try:
                    fecha = datetime.strptime(fecha.strip(), formato)
                    break
                except ValueError:
                    pass
        cliente = str(cliente).strip()
        if cliente not in clientes:
            activo = cliente not in CLIENTES_INACTIVOS
            clientes[cliente] = {"id": f"C{len(clientes) + 1:03d}", "nombre": cliente, "activo": activo,
                                 "notas": "" if activo else "Ya no es cliente; se conserva por las ventas históricas"}
        k = equivalencias.get(clave(producto), clave(producto))
        receta = por_nombre.get(k)
        nota = ""
        if clave(producto) in FECHAS_CORREGIDAS:
            nota = "Fecha corregida por Pau (en el Excel decía 02/01/2025)"
        elif receta is None and cliente not in CLIENTES_INACTIVOS:
            nota = "Receta no localizada"
        if clave(producto) in ("glow piel seca concentrado",):
            nota = "Vendida como concentrado; la receta Piel seca es en roll-on"
        ventas.append({
            "id": f"V{len(ventas) + 1:03d}", "fecha": fecha.date() if isinstance(fecha, datetime) else fecha,
            "cliente_id": clientes[cliente]["id"], "cliente": cliente, "producto_original": str(producto).strip(),
            "receta_id": receta["id"] if receta else None, "cantidad": cantidad, "precio_unitario": precio,
            "total": total, "nota": nota,
        })
    return list(clientes.values()), ventas


def leer_lista_compras(hoja, resolver: Resolver, pendientes: Pendientes) -> list[dict]:
    """La WishList vieja es la lista de compras: productos de los que queda poco."""
    compras = []
    for fila in range(3, hoja.max_row + 1):
        nombre = hoja.cell(fila, 1).value
        if not nombre:
            continue
        producto = resolver.buscar(nombre)
        nota = "Queda poco (estaba en la WishList)"
        if producto is None:
            pendientes.agregar("Lista de compras", nombre, "No se encontró en el catálogo", "Revisar nombre")
        elif not producto["vigente"]:
            nota += "; no aparece en la lista V22"
        compras.append({
            "producto": producto["nombre"] if producto else nombre, "aceite_id": producto["id"] if producto else None,
            "cantidad": 1, "prioridad": hoja.cell(fila, 5).value,
            "precio_membresia": producto["precio_membresia"] if producto else None,
            "pv": producto["pv"] if producto else None, "agregado_en": "WishList del Excel", "nota": nota,
        })
    return compras


# ---------- Salida ----------

def escribir_hoja(wb, titulo: str, filas: list[dict], columnas: list[str], formatos: dict | None = None):
    hoja = wb.create_sheet(titulo)
    hoja.append(columnas)
    for fila in filas:
        valores = []
        for c in columnas:
            v = fila.get(c)
            if isinstance(v, list):
                v = " | ".join(str(x) for x in v)
            valores.append(v)
        hoja.append(valores)
    encabezado = PatternFill("solid", fgColor="D9E2F3")
    for celda in hoja[1]:
        celda.font = Font(name="Arial", bold=True)
        celda.fill = encabezado
    for fila in hoja.iter_rows(min_row=2):
        for celda in fila:
            celda.font = Font(name="Arial")
    for i, c in enumerate(columnas, start=1):
        letra = get_column_letter(i)
        largo = max([len(str(c))] + [len(str(hoja.cell(r, i).value or "")) for r in range(2, min(hoja.max_row, 200) + 1)])
        hoja.column_dimensions[letra].width = min(max(10, largo + 2), 60)
        if formatos and c in formatos:
            for r in range(2, hoja.max_row + 1):
                hoja.cell(r, i).number_format = formatos[c]
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = hoja.dimensions
    return hoja


def escribir_leeme(wb, version: str, conteos: dict):
    hoja = wb.active
    hoja.title = "LEEME"
    lineas = [
        ("Amaris Pociones · datos limpios", True),
        (f"Generado por scripts/limpiar_excel.py el {datetime.now():%d/%m/%Y %H:%M}", False),
        (f"Fuentes: data/raw/inventario_Doterra.xlsx y lista de precios doTERRA {version}", False),
        ("Decisiones aplicadas: data/decisiones_pau.md · Detalle de cambios: data/limpio/reporte_limpieza.md", False),
        ("", False),
        ("Hojas", True),
        ("catalogo: productos doTERRA (lista V22 + anteriores no vigentes + otras marcas). Precio con membresía = distribuidor.", False),
        ("presentaciones: plantillas Vial (puro) y Touch (R10Ca + AFC) que aplican a cualquier aceite del inventario.", False),
        ("frascos: un renglón por frasco físico. ml_restantes vacío = falta conteo físico.", False),
        ("envases, portadores, otros_productos: insumos y productos que no son aceites.", False),
        ("recetas y receta_ingredientes: gotas por receta. precio_fijo vacío = se usa el precio sugerido.", False),
        ("clientes (activo = no: ya no es cliente, se conserva por sus ventas), ventas, parametros.", False),
        ("lista_compras: lo que hay que comprar (antes WishList: productos de los que queda poco).", False),
        ("La captura de conteo, cantidades, costos y umbrales va en data/captura/captura_inicial.xlsx, no aquí.", False),
        ("pendientes: lo que Pau tiene que revisar.", False),
        ("", False),
        ("Este archivo solo guarda hechos. Gotas por frasco, costo por gota y márgenes se calculan en código.", False),
        ("costo_estimado y precio_sugerido en recetas son una vista previa; la fuente de verdad será amaris/calculos.py.", False),
        ("", False),
        ("Conteos", True),
    ] + [(f"{k}: {v}", False) for k, v in conteos.items()]
    for i, (texto, negrita) in enumerate(lineas, start=1):
        celda = hoja.cell(i, 1, texto)
        celda.font = Font(name="Arial", bold=negrita, size=12 if negrita else 10)
        celda.alignment = Alignment(wrap_text=False)
    hoja.column_dimensions["A"].width = 120


def escribir_reporte(version, catalogo, cambios_precio, resolver, frascos, recetas, descartadas, pendientes, conteos):
    lineas = [
        "# Reporte de limpieza",
        "",
        f"Generado el {datetime.now():%d/%m/%Y %H:%M} por `scripts/limpiar_excel.py`. Lista de precios: **{version}**.",
        "",
        "## Conteos",
        "",
        "| Tabla | Renglones |",
        "|---|---|",
    ] + [f"| {k} | {v} |" for k, v in conteos.items()] + [
        "",
        "## Nombres que se mapearon con alias",
        "",
        "| En el Excel | En el catálogo | Veces |",
        "|---|---|---|",
    ] + [f"| {a} | {b} | {n} |" for (a, b), n in sorted(resolver.usados.items())] + [
        "",
        "## Productos del inventario o recetas que no están en la lista V22",
        "",
    ]
    no_vigentes = sorted({f["aceite"] for f in frascos if f["aceite_id"] and not next(
        c for c in catalogo if c["id"] == f["aceite_id"])["vigente"]})
    lineas += [f"- {n}" for n in no_vigentes] + [
        "",
        "## Cambios de precio (lista anterior → V22, con membresía)",
        "",
        "| SKU | Producto | Antes | Ahora | Cambio |",
        "|---|---|---|---|---|",
    ] + [f"| {c['sku']} | {c['nombre']} | ${c['antes']:,.0f} | ${c['ahora']:,.0f} | {c['ahora'] - c['antes']:+,.0f} |"
         for c in cambios_precio] + [
        "",
        "## Recetas descartadas",
        "",
        "| Receta | Origen | Razón |",
        "|---|---|---|",
    ] + [f"| {d['receta']} | {d['origen']} | {d['razon']} |" for d in descartadas] + [
        "",
        "## Por qué no se copiaron los costos de 'Desgloce Precios'",
        "",
        "El costo se calcula en código con la lista vigente. En el Excel había búsquedas que tomaban el renglón equivocado:",
        "",
        "- Lavanda a $2.01 por gota (es el costo de Ciprés/Citrus Bliss); con la lista V22 es $2.12.",
        "- Aceite de coco a $3.39 por unidad (es el costo por gota de Abode); el coco cuesta $2.48 por ml.",
        "- Roll-on R10Ca a $3.75 en unas recetas y $12.06 en otras; el paquete cuesta $603 / 50 = $12.06.",
        "- La Calculadora usaba precio sin membresía para el costo por gota.",
        "",
        "## Pendientes para Pau",
        "",
        "| Tema | Elemento | Problema | Propuesta |",
        "|---|---|---|---|",
    ] + [f"| {p['tema']} | {p['elemento']} | {p['problema']} | {p['propuesta']} |" for p in pendientes.items]
    REPORTE.write_text("\n".join(lineas) + "\n", encoding="utf-8")


def main():
    pendientes = Pendientes()
    version, lista_nueva = leer_lista_precios(PDF)
    wb_origen = openpyxl.load_workbook(EXCEL, data_only=True)
    lista_vieja = leer_hoja1(wb_origen["Hoja1"])
    catalogo = construir_catalogo(lista_nueva, lista_vieja)
    catalogo_por_id = {c["id"]: c for c in catalogo}
    resolver = Resolver(catalogo)

    viejos_por_sku = {r["sku"]: r for r in lista_vieja}
    cambios_precio = []
    for c in catalogo:
        viejo = viejos_por_sku.get(c["sku"])
        if c["vigente"] and viejo and viejo["precio_membresia"] and c["precio_membresia"] \
                and abs(viejo["precio_membresia"] - c["precio_membresia"]) > 0.5:
            cambios_precio.append({"sku": c["sku"], "nombre": c["nombre"], "antes": viejo["precio_membresia"],
                                   "ahora": c["precio_membresia"]})
            c["precio_anterior"] = viejo["precio_membresia"]

    inventario = wb_origen["Inventario"]
    calculadora = wb_origen["Calculadora Precios"]
    frascos = leer_frascos(inventario, resolver, catalogo_por_id, pendientes)
    otros = leer_otros_productos(inventario, resolver)
    envases = leer_envases(inventario, calculadora, pendientes)
    hubo_captura = aplicar_captura(frascos, envases, otros, resolver, pendientes)
    pendientes_de_captura(frascos, envases, pendientes)
    envases_por_id = {e["id"]: e for e in envases}
    portadores = leer_portadores(calculadora, catalogo_por_id)
    portadores_por_id = {p["id"]: p for p in portadores}
    recetas, ingredientes, descartadas = preparar_recetas(wb_origen, resolver, envases_por_id, pendientes)
    for receta in recetas:
        propios = [i for i in ingredientes if i["receta_id"] == receta["id"]]
        receta["costo_estimado"], receta["precio_sugerido"] = precio_sugerido(
            receta, propios, catalogo_por_id, envases_por_id, portadores_por_id)
        if receta["precio_fijo"] is not None and receta["costo_estimado"] and receta["precio_fijo"] < receta["costo_estimado"]:
            pendientes.agregar("Precios", receta["nombre"],
                               f"Precio fijo ${receta['precio_fijo']:,.0f} menor al costo ${receta['costo_estimado']:,.2f}",
                               f"Precio sugerido ${receta['precio_sugerido']:,.0f}")
    clientes, ventas = leer_ventas(wb_origen["Registro de Cuentas"], recetas, pendientes)
    compras = leer_lista_compras(wb_origen["WishList"], resolver, pendientes)

    presentaciones = [
        {"id": "VIAL", "nombre": "Vial", "envase_default": "V1Ca", "portador_id": None, "diluir": False,
         "regla_gotas": "Llenar el vial: ml del vial × 16", "nota": "Aceite puro. Se puede pedir en V1Ca, V2Ca o V5Ca"},
        {"id": "TOUCH", "nombre": "Touch", "envase_default": "R10Ca", "portador_id": "AFC", "diluir": True,
         "regla_gotas": "catalogo.gotas_touch (verde 25, morado 20, rosa 15, sin dato 20)",
         "nota": "Roll-on de color solo si Pau lo pide"},
    ]
    parametros = [
        {"parametro": "gotas_por_ml", "valor": GOTAS_POR_ML, "fuente": "Decisión de Pau (17 nov 2026)"},
        {"parametro": "costo_etiqueta_empaque", "valor": COSTO_ETIQUETA, "fuente": "'Estampas' en Desgloce Precios"},
        {"parametro": "margen", "valor": MARGEN, "fuente": "Desgloce Precios L1; confirmado por Pau"},
        {"parametro": "redondeo_precio", "valor": 5, "fuente": "Hacia arriba al múltiplo de 5 (Pau)"},
        {"parametro": "envase_default", "valor": ENVASE_DEFAULT, "fuente": "Pau"},
        {"parametro": "portador_default", "valor": PORTADOR_DEFAULT, "fuente": "Pau"},
        *[{"parametro": f"altura_lleno_cm_{ml:g}ml", "valor": cm, "fuente": "Medida de Pau (base a línea del líquido)"}
          for ml, cm in ALTURA_LLENO_CM.items()],
        {"parametro": "ml_aviso_aceite", "valor": ML_AVISO_ACEITE,
         "fuente": "Pau: avisar cuando un aceite tenga menos de 3 ml (suma de sus frascos)"},
        {"parametro": "ml_critico_aceite", "valor": ML_CRITICO_ACEITE, "fuente": "Pau: menos de 1 ml es crítico"},
        {"parametro": "lista_precios", "valor": version, "fuente": "data/raw/lista_precios_doterra_V22.pdf"},
        {"parametro": "base_costo", "valor": "precio_membresia", "fuente": "Precio distribuidor (Pau)"},
    ]

    conteos = {
        "catalogo": len(catalogo),
        "catalogo (aceites)": sum(c["es_aceite"] for c in catalogo),
        "frascos": len(frascos),
        "otros_productos": len(otros),
        "envases": len(envases),
        "recetas": len(recetas),
        "recetas activas": sum(r["activa"] for r in recetas),
        "receta_ingredientes": len(ingredientes),
        "clientes": len(clientes),
        "clientes activos": sum(c["activo"] for c in clientes),
        "lista_compras": len(compras),
        "recetas descartadas": len(descartadas),
        "ventas": len(ventas),
        "pendientes": len(pendientes.items),
    }

    wb = openpyxl.Workbook()
    escribir_leeme(wb, version, conteos)
    moneda = '"$"#,##0.00'
    escribir_hoja(wb, "catalogo", sorted(catalogo, key=lambda c: (not c["es_aceite"], clave(c["nombre"]))), [
        "id", "sku", "nombre", "nombre_en", "marca", "secciones", "contenido", "unidad", "precio_membresia",
        "precio_sin_membresia", "pv", "precio_anterior", "vigente", "lto", "es_aceite", "ya_diluido",
        "dilucion_topica", "gotas_touch", "fotosensible", "fuente_precio", "nota",
    ], {"precio_membresia": moneda, "precio_sin_membresia": moneda, "precio_anterior": moneda})
    escribir_hoja(wb, "alias", [
        {"alias": a, "nombre_catalogo": b, "id": resolver.por_clave.get(clave(b), {}).get("id")}
        for a, b in sorted({**ALIAS, **ALIAS_EXTRA}.items())
    ], ["alias", "nombre_catalogo", "id"])
    escribir_hoja(wb, "presentaciones", presentaciones,
                  ["id", "nombre", "envase_default", "portador_id", "diluir", "regla_gotas", "nota"])
    escribir_hoja(wb, "frascos", frascos, ["id", "aceite_id", "aceite", "nombre_original", "ml_frasco", "estado",
                                           "cm_aceite", "ml_restantes", "ubicacion", "origen", "nota"])
    escribir_hoja(wb, "envases", envases, ["id", "tipo", "ml", "color", "cantidad", "umbral", "costo_paquete",
                                           "piezas_paquete", "link"], {"costo_paquete": moneda})
    escribir_hoja(wb, "portadores", portadores, ["id", "nombre", "aceite_id", "ml_paquete", "costo_paquete", "fuente"],
                  {"costo_paquete": moneda})
    escribir_hoja(wb, "otros_productos", otros, ["id", "nombre", "producto_id", "producto_catalogo", "contenido",
                                                 "unidad", "estado", "origen"])
    escribir_hoja(wb, "recetas", recetas, [
        "id", "nombre", "tipo", "envase_id", "portador_id", "diluir", "escalable", "total_gotas", "precio_fijo",
        "costo_estimado", "precio_sugerido", "activa", "origen", "nombre_original", "nota",
    ], {"precio_fijo": moneda, "costo_estimado": moneda, "precio_sugerido": moneda})
    escribir_hoja(wb, "receta_ingredientes", ingredientes,
                  ["receta_id", "receta", "aceite_id", "aceite", "nombre_original", "gotas"])
    escribir_hoja(wb, "clientes", clientes, ["id", "nombre", "activo", "notas"])
    escribir_hoja(wb, "ventas", ventas, ["id", "fecha", "cliente_id", "cliente", "producto_original", "receta_id",
                                         "cantidad", "precio_unitario", "total", "nota"],
                  {"fecha": "dd/mm/yyyy", "precio_unitario": moneda, "total": moneda})
    escribir_hoja(wb, "lista_compras", compras, ["producto", "aceite_id", "cantidad", "prioridad", "precio_membresia",
                                            "pv", "agregado_en", "nota"], {"precio_membresia": moneda})
    escribir_hoja(wb, "parametros", parametros, ["parametro", "valor", "fuente"])
    hoja_pend = escribir_hoja(wb, "pendientes", pendientes.items, ["tema", "elemento", "problema", "propuesta"])
    hoja_pend.sheet_properties.tabColor = "C00000"

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    wb.save(SALIDA)
    escribir_reporte(version, catalogo, cambios_precio, resolver, frascos, recetas, descartadas, pendientes, conteos)
    for k, v in conteos.items():
        print(f"{k}: {v}")
    print(f"\nCaptura {'aplicada desde' if hubo_captura else 'creada en'} {CAPTURA}")
    print(f"\n{SALIDA}\n{REPORTE}")


if __name__ == "__main__":
    main()
