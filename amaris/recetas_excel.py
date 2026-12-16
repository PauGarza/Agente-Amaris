import re

from openpyxl.worksheet.worksheet import Worksheet

from amaris.normalizar import clave

METADATOS_MEZCLAS = {"ml mezcla": "ml_total", "envase": "envase", "aceite": "portador", "costo": None}
IDS_ENVASE = re.compile(r"^[A-Z]\d+[A-Z][a-z]$")


def separar_nombre(nombre: str) -> tuple[str, float | None]:
    """'Barba (frasco 5ml)' -> ('Barba', 5.0); 'Apapacho 10 ml' -> ('Apapacho', 10.0)."""
    texto = nombre.strip()
    encontrada = re.search(r"(\d+(?:[.,]\d+)?)\s*ml", texto, re.IGNORECASE)
    ml = float(encontrada.group(1).replace(",", ".")) if encontrada else None
    base = re.sub(r"\(?\s*(frasco\s*)?\d+(?:[.,]\d+)?\s*ml\s*\)?", "", texto, flags=re.IGNORECASE)
    return " ".join(base.split()), ml


def _gotas(valor) -> tuple[float | None, str | None]:
    if isinstance(valor, (int, float)):
        return float(valor), None
    return None, f"valor original: {valor!r}"


def _nueva_receta(nombre: str, hoja: str, celda: str) -> dict:
    base, ml = separar_nombre(nombre)
    return {
        "nombre_original": nombre.strip(),
        "nombre": base,
        "ml_total": ml,
        "envase": None,
        "portador": None,
        "usa_etiqueta": False,
        "precio_publico": None,
        "hoja": hoja,
        "celda": celda,
        "ingredientes": [],
        "notas": [],
    }


def leer_bloques(hoja: Worksheet, columnas: list[int], fila_inicio: int) -> list[dict]:
    """Recetas apiladas en bloques: nombre en una columna, gotas en la siguiente.

    Un encabezado es un texto sin gotas a la derecha. Si la columna de después de las gotas
    trae texto en el encabezado (p. ej. '20ml', '2ml'), se lee como una segunda versión.
    """
    recetas = []
    for col in columnas:
        actual = None
        variante = None
        for fila in range(fila_inicio, hoja.max_row + 1):
            nombre = hoja.cell(fila, col).value
            valor = hoja.cell(fila, col + 1).value
            extra = hoja.cell(fila, col + 2).value
            if not isinstance(nombre, str) or not nombre.strip():
                continue
            k = clave(nombre)
            if actual is not None and k in METADATOS_MEZCLAS:
                campo = METADATOS_MEZCLAS[k]
                if campo == "ml_total" and isinstance(valor, (int, float)):
                    actual["ml_total"] = float(valor)
                elif campo in ("envase", "portador") and valor:
                    actual[campo] = str(valor).strip()
                continue
            if k.startswith("resto de"):
                actual["portador"] = nombre.strip()[len("resto de"):].strip()
                continue
            if valor in (None, ""):
                actual = _nueva_receta(nombre, hoja.title, hoja.cell(fila, col).coordinate)
                recetas.append(actual)
                variante = None
                if isinstance(extra, str) and extra.strip():
                    variante = _nueva_receta(f"{separar_nombre(nombre)[0]} {extra.strip()}", hoja.title,
                                             hoja.cell(fila, col + 2).coordinate)
                    recetas.append(variante)
                continue
            if actual is None:
                continue
            gotas, nota = _gotas(valor)
            actual["ingredientes"].append({"nombre": nombre.strip(), "gotas": gotas, "nota": nota})
            if variante is not None and extra not in (None, ""):
                gotas_v, nota_v = _gotas(extra)
                variante["ingredientes"].append({"nombre": nombre.strip(), "gotas": gotas_v, "nota": nota_v})
    return [r for r in recetas if r["ingredientes"]]


def leer_desgloce(hoja: Worksheet, precios_catalogo: dict[str, float]) -> list[dict]:
    """Hoja 'Desgloce Precios': A=nombre, B=cantidad, C=ingrediente/envase/etiqueta."""
    recetas = []
    actual = None
    for fila in range(2, hoja.max_row + 1):
        nombre = hoja.cell(fila, 1).value
        cantidad = hoja.cell(fila, 2).value
        ingrediente = hoja.cell(fila, 3).value
        if isinstance(nombre, str) and nombre.strip():
            actual = _nueva_receta(nombre, hoja.title, f"A{fila}")
            actual["precio_publico"] = precios_catalogo.get(clave(nombre), hoja.cell(fila, 8).value)
            recetas.append(actual)
        if actual is None or not isinstance(ingrediente, str):
            continue
        texto = ingrediente.strip()
        if IDS_ENVASE.match(texto):
            actual["envase"] = texto
            if cantidad != 1:
                actual["notas"].append(f"envase {texto} con cantidad {cantidad}")
        elif clave(texto) == "estampas":
            actual["usa_etiqueta"] = True
        elif clave(texto) == "aceite fraccionado de coco":
            actual["portador"] = texto
        else:
            gotas, nota = _gotas(cantidad)
            actual["ingredientes"].append({"nombre": texto, "gotas": gotas, "nota": nota})
    return recetas


def leer_calculadora(hoja: Worksheet) -> list[dict]:
    """Recetas sueltas en la columna N de 'Calculadora Precios' (a partir de la fila 14)."""
    recetas = leer_bloques(hoja, [14], 14)
    for receta in recetas:
        envases = [i for i in receta["ingredientes"] if clave(i["nombre"]).startswith("roll on")]
        for envase in envases:
            receta["envase"] = envase["nombre"]
            receta["ingredientes"].remove(envase)
        cocos = [i for i in receta["ingredientes"] if clave(i["nombre"]) == "coco"]
        for coco in cocos:
            receta["portador"] = "Coco"
            receta["notas"].append(f"Coco con cantidad {coco['gotas']}")
            receta["ingredientes"].remove(coco)
    return recetas
