"""Catálogo de la literatura de aceites esenciales.

Lee cada archivo de data/literatura/, extrae hechos medibles (páginas, texto,
idioma, duplicados, palabras clave) y los junta con la clasificación hecha a
mano en data/literatura_clasificacion.csv.

Salida: data/limpio/catalogo_literatura.xlsx

Uso:
    py -X utf8 scripts/catalogar_literatura.py
    py -X utf8 scripts/catalogar_literatura.py --muestras salida.json
"""

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
import unicodedata
import zipfile
from pathlib import Path

import pymupdf as fitz
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

RAIZ = Path(__file__).resolve().parent.parent
CARPETA = RAIZ / "data" / "literatura"
CLASIFICACION = RAIZ / "data" / "literatura_clasificacion.csv"
SALIDA = RAIZ / "data" / "limpio" / "catalogo_literatura.xlsx"

PAGINAS_MUESTRA = 6
CARACTERES_MUESTRA = 2500
MIN_CARACTERES_POR_PAGINA = 80

PALABRAS_CLAVE = {
    "gotas": ["gotas", "gota", "drops", "drop"],
    "receta": ["receta", "recetas", "recipe", "recipes", "mezcla", "blend"],
    "roll_on": ["roll-on", "rollon", "roller", "roll on"],
    "difusor": ["difusor", "diffuser", "difundir", "diffuse"],
    "emociones": ["emocion", "emociones", "emotional", "ansiedad", "anxiety", "estres", "stress", "animo", "mood", "chakra"],
    "salud": ["dolor", "pain", "digest", "gripe", "tos", "cough", "inmun", "immune", "sintoma", "fiebre", "cabeza"],
    "belleza": ["piel", "skin", "cabello", "hair", "facial", "crema", "serum", "arrugas", "acne"],
    "mascotas": ["mascota", "perro", "gato", "dog", "cat", "animal"],
    "magia": ["magic", "magick", "spell", "ritual", "hechizo", "ritual"],
    "seguridad": ["dilucion", "dilution", "precaucion", "caution", "embarazo", "pregnan", "fotosensib"],
}

PALABRAS_ESPANOL = {"de", "la", "el", "que", "y", "en", "los", "para", "con", "las", "del", "por", "una"}
PALABRAS_INGLES = {"the", "and", "of", "to", "for", "with", "in", "is", "your", "you", "this", "or", "on"}


def sin_acentos(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c)).lower()


def huella(ruta: Path) -> str:
    md5 = hashlib.md5()
    with ruta.open("rb") as archivo:
        for bloque in iter(lambda: archivo.read(1 << 20), b""):
            md5.update(bloque)
    return md5.hexdigest()


def leer_pdf(ruta: Path) -> dict:
    documento = fitz.open(ruta)
    paginas = documento.page_count
    textos = [pagina.get_text() for pagina in documento]
    imagenes = sum(len(pagina.get_images()) for pagina in documento)
    documento.close()
    paginas_con_texto = sum(1 for t in textos if len(t.strip()) >= MIN_CARACTERES_POR_PAGINA)
    return {
        "paginas": paginas,
        "paginas_con_texto": paginas_con_texto,
        "imagenes": imagenes,
        "texto": "\n".join(textos),
        "muestra": "\n".join(textos[:PAGINAS_MUESTRA]),
    }


def leer_docx(ruta: Path) -> dict:
    with zipfile.ZipFile(ruta) as paquete:
        xml = paquete.read("word/document.xml").decode("utf-8", errors="ignore")
        imagenes = sum(1 for nombre in paquete.namelist() if nombre.startswith("word/media/"))
    xml = re.sub(r"</w:p>", "\n", xml)
    texto = re.sub(r"<[^>]+>", "", xml)
    return {"paginas": None, "paginas_con_texto": None, "imagenes": imagenes, "texto": texto, "muestra": texto}


def leer_doc(ruta: Path) -> dict:
    resultado = subprocess.run(["antiword", str(ruta)], capture_output=True)
    texto = resultado.stdout.decode("utf-8", errors="ignore")
    return {"paginas": None, "paginas_con_texto": None, "imagenes": None, "texto": texto, "muestra": texto}


def leer(ruta: Path) -> dict:
    extension = ruta.suffix.lower()
    if extension == ".pdf":
        return leer_pdf(ruta)
    if extension == ".docx":
        return leer_docx(ruta)
    if extension == ".doc":
        return leer_doc(ruta)
    raise ValueError(f"Formato no soportado: {ruta.name}")


def idioma(texto: str) -> str:
    palabras = re.findall(r"[a-záéíóúñ]+", texto.lower())
    espanol = sum(1 for p in palabras if p in PALABRAS_ESPANOL)
    ingles = sum(1 for p in palabras if p in PALABRAS_INGLES)
    if espanol + ingles < 10:
        return "sin texto"
    if espanol > ingles * 2:
        return "español"
    if ingles > espanol * 2:
        return "inglés"
    return "mixto"


def contar_palabras_clave(texto: str) -> dict:
    normal = sin_acentos(texto)
    conteos = {}
    for tema, palabras in PALABRAS_CLAVE.items():
        conteos[tema] = sum(len(re.findall(r"\b" + re.escape(p), normal)) for p in palabras)
    return conteos


def tipo_texto(datos: dict) -> str:
    if datos["paginas"] is None:
        return "texto" if len(datos["texto"].strip()) > 200 else "sin texto"
    if datos["paginas_con_texto"] == 0:
        return "escaneado (requiere OCR)"
    if datos["paginas_con_texto"] < datos["paginas"] * 0.5:
        return "parcial (mitad o más sin texto)"
    return "texto"


def analizar(ruta: Path) -> dict:
    datos = leer(ruta)
    return {
        "archivo": ruta.name,
        "formato": ruta.suffix.lower().lstrip("."),
        "tamano_mb": round(ruta.stat().st_size / 1_000_000, 2),
        "paginas": datos["paginas"],
        "tipo_texto": tipo_texto(datos),
        "caracteres": len(datos["texto"]),
        "idioma": idioma(datos["texto"]),
        "md5": huella(ruta),
        "palabras_clave": contar_palabras_clave(datos["texto"]),
        "muestra": datos["muestra"][:CARACTERES_MUESTRA],
    }


def es_copia(nombre: str) -> bool:
    return re.search(r" \(\d+\)\.\w+$", nombre) is not None


def marcar_duplicados(filas: list[dict]) -> None:
    primero_por_huella = {}
    for fila in sorted(filas, key=lambda f: (es_copia(f["archivo"]), f["archivo"])):
        original = primero_por_huella.setdefault(fila["md5"], fila["archivo"])
        fila["duplicado_de"] = original if original != fila["archivo"] else ""


def leer_clasificacion() -> dict:
    if not CLASIFICACION.exists():
        return {}
    with CLASIFICACION.open(encoding="utf-8-sig", newline="") as archivo:
        return {fila["archivo"]: fila for fila in csv.DictReader(archivo)}


COLUMNAS_MANUALES = [
    "id", "titulo", "autor_fuente", "tipo_documento", "tiene_recetas", "num_recetas_aprox",
    "emociones", "salud", "belleza", "hogar", "mascotas", "bebes_embarazo", "espiritual_magia",
    "perfumeria", "referencia_aceites", "seguridad_dilucion", "marca", "prioridad_extraccion", "notas",
]

FILA_VACIA_AUTOMATICA = {
    "formato": "", "tamano_mb": "", "paginas": "", "tipo_texto": "", "idioma": "", "duplicado_de": "",
    "palabras_clave": {tema: "" for tema in PALABRAS_CLAVE},
}

COLUMNAS_AUTOMATICAS = ["archivo", "formato", "tamano_mb", "paginas", "tipo_texto", "idioma", "duplicado_de"]

ANCHOS = {"titulo": 40, "archivo": 45, "notas": 60, "autor_fuente": 25, "tipo_documento": 18}


def escribir_excel(filas: list[dict], clasificacion: dict) -> None:
    libro = Workbook()
    hoja = libro.active
    hoja.title = "documentos"
    temas = list(PALABRAS_CLAVE)
    encabezados = COLUMNAS_MANUALES + COLUMNAS_AUTOMATICAS + [f"kw_{t}" for t in temas]
    hoja.append(encabezados)

    archivos_en_carpeta = {f["archivo"] for f in filas}
    fuentes_sin_archivo = [
        {**FILA_VACIA_AUTOMATICA, "archivo": nombre}
        for nombre in clasificacion
        if nombre not in archivos_en_carpeta
    ]

    for fila in fuentes_sin_archivo + filas:
        manual = clasificacion.get(fila["archivo"], {})
        valores = [manual.get(c, "") for c in COLUMNAS_MANUALES]
        valores += [fila[c] for c in COLUMNAS_AUTOMATICAS]
        valores += [fila["palabras_clave"][t] for t in temas]
        hoja.append([convertir(v) for v in valores])

    negrita = Font(bold=True)
    relleno_manual = PatternFill("solid", fgColor="E8DFF5")
    relleno_auto = PatternFill("solid", fgColor="DDEBF7")
    for indice, nombre in enumerate(encabezados, start=1):
        celda = hoja.cell(row=1, column=indice)
        celda.font = negrita
        celda.fill = relleno_manual if nombre in COLUMNAS_MANUALES else relleno_auto
        celda.alignment = Alignment(wrap_text=True, vertical="top")
        hoja.column_dimensions[get_column_letter(indice)].width = ANCHOS.get(nombre, 12)
    hoja.freeze_panes = "C2"
    hoja.auto_filter.ref = hoja.dimensions

    leyenda = libro.create_sheet("leyenda")
    leyenda.append(["columna", "significado"])
    for fila in LEYENDA:
        leyenda.append(fila)
    leyenda.column_dimensions["A"].width = 24
    leyenda.column_dimensions["B"].width = 100

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    libro.save(SALIDA)


def convertir(valor):
    if isinstance(valor, str) and re.fullmatch(r"-?\d+", valor):
        return int(valor)
    return valor


LEYENDA = [
    ["(morado)", "Clasificación hecha a mano en data/literatura_clasificacion.csv."],
    ["(azul)", "Datos medidos por el script; no editar a mano."],
    ["id", "Clave corta del documento. Será el 'origen' de cada receta extraída. AMARIS = recetas propias."],
    ["tipo_documento", "recetario, guía, tabla, libro, revista, presentación, ebook."],
    ["tiene_recetas", "sí = recetas con gotas o proporciones; parcial = sugerencias sin cantidades; no."],
    ["num_recetas_aprox", "Conteo aproximado al revisar el documento."],
    ["emociones … perfumeria", "x si el documento trata ese tema de forma relevante."],
    ["referencia_aceites", "x si describe propiedades de aceites (monografías, tablas)."],
    ["seguridad_dilucion", "x si trae reglas de dilución, contraindicaciones o precauciones."],
    ["marca", "doTERRA, Young Living o genérico. Las recetas Young Living necesitan equivalencia a doTERRA."],
    ["prioridad_extraccion", "1 = extraer primero, 2 = después, 3 = solo consulta, — = no extraer."],
    ["tipo_texto", "texto = se puede extraer; escaneado = requiere OCR."],
    ["duplicado_de", "Archivo idéntico (mismo md5) que ya está en la lista."],
    ["kw_*", "Veces que aparecen palabras clave del tema. Solo orientativo."],
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--muestras", type=Path, help="Guardar JSON con muestras de texto para revisar")
    argumentos = parser.parse_args()

    filas = []
    for ruta in sorted(CARPETA.iterdir()):
        if not ruta.is_file():
            continue
        try:
            filas.append(analizar(ruta))
        except Exception as error:
            print(f"ERROR {ruta.name}: {error}", file=sys.stderr)
    marcar_duplicados(filas)

    if argumentos.muestras:
        argumentos.muestras.write_text(json.dumps(filas, ensure_ascii=False, indent=1), encoding="utf-8")

    clasificacion = leer_clasificacion()
    faltantes = [f["archivo"] for f in filas if f["archivo"] not in clasificacion]
    escribir_excel(filas, clasificacion)
    print(f"{len(filas)} documentos → {SALIDA.relative_to(RAIZ)}")
    if faltantes:
        print(f"{len(faltantes)} sin clasificar en {CLASIFICACION.name}")


if __name__ == "__main__":
    main()
