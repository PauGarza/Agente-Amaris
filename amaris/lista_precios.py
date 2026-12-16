import re
from pathlib import Path

import pdfplumber

ENCABEZADOS = ("membres", "SKU", "Precio")


def _numero(texto: str | None) -> float | None:
    limpio = (texto or "").replace("$", "").replace(" ", "").replace(",", "")
    try:
        return float(limpio)
    except ValueError:
        return None


def _seccion_arriba(lineas: list[dict], tope: float) -> str | None:
    arriba = [l for l in lineas if l["bottom"] <= tope + 1 and l["text"].strip()]
    for linea in reversed(arriba):
        texto = linea["text"].strip()
        if texto.startswith(ENCABEZADOS) or re.match(r"\d{6,}", texto):
            continue
        return texto
    return None


def leer_lista_precios(ruta_pdf: Path) -> tuple[str | None, list[dict]]:
    """Lee la lista de precios doTERRA en PDF. Devuelve (versión, renglones)."""
    renglones = []
    version = None
    seccion = None
    with pdfplumber.open(ruta_pdf) as pdf:
        for num_pagina, pagina in enumerate(pdf.pages, start=1):
            texto = pagina.extract_text() or ""
            encontrada = re.search(r"\bV\d+ \d{6}\b", texto)
            if encontrada:
                version = encontrada.group(0)
            lineas = pagina.extract_text_lines()
            for tabla in pagina.find_tables():
                seccion = _seccion_arriba(lineas, tabla.bbox[1]) or seccion
                for fila in tabla.extract():
                    if not fila or not fila[0] or not re.match(r"\d{6,}", fila[0].strip()):
                        continue
                    celdas = [(c or "").replace("\n", " ").strip() for c in fila]
                    celdas += [""] * (7 - len(celdas))
                    renglones.append({
                        "sku": celdas[0],
                        "nombre_es": celdas[1],
                        "nombre_en": celdas[2],
                        "contenido": celdas[3],
                        "precio_membresia": _numero(celdas[4]),
                        "precio_sin_membresia": _numero(celdas[5]),
                        "pv": _numero(celdas[6]),
                        "seccion": seccion,
                        "pagina": num_pagina,
                    })
    return version, renglones


def separar_cantidad(texto: str | None) -> tuple[float | None, str | None]:
    """'15 mL' -> (15.0, 'ml'); '125 perlas' -> (125.0, 'perlas'); 'N/A' -> (None, None)."""
    if texto is None:
        return None, None
    encontrada = re.match(r"\s*([\d.,]+)\s*([^\d\s].*)?$", str(texto))
    if not encontrada:
        return None, None
    numero = float(encontrada.group(1).replace(",", "."))
    unidad = (encontrada.group(2) or "").strip().lower() or None
    return numero, unidad
