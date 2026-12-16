"""Sube el inventario limpio y el recetario a la base de DATABASE_URL (Supabase).

Lee:
- data/limpio/inventario_limpio.xlsx  (scripts/limpiar_excel.py)
- data/limpio/recetario.xlsx          (scripts/armar_recetario.py)

Genera data/limpio/reporte_migracion.md con lo que se cargó y lo que se saltó.

El conteo físico entra como movimientos de tipo 'conteo_inicial': frascos en ml, envases en piezas.
Todo va en una sola transacción: si algo falla, la base queda como estaba.

Uso:
    uv run python -X utf8 scripts/migrar_excel.py              # solo si la base está vacía
    uv run python -X utf8 scripts/migrar_excel.py --reemplazar # borra y vuelve a cargar; se niega si ya hay
                                                               # ventas o movimientos que no sean del conteo inicial
"""
import argparse
import os
import sys
from datetime import date, datetime
from pathlib import Path

import openpyxl
import psycopg
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
INVENTARIO = RAIZ / "data/limpio/inventario_limpio.xlsx"
RECETARIO = RAIZ / "data/limpio/recetario.xlsx"
REPORTE = RAIZ / "data/limpio/reporte_migracion.md"

# (tabla destino, archivo, hoja, columnas destino ← columna de la hoja)
TABLAS = [
    ("public.catalogo", INVENTARIO, "catalogo", {
        c: c for c in ["id", "sku", "nombre", "nombre_en", "marca", "secciones", "contenido", "unidad",
                       "precio_membresia", "precio_sin_membresia", "pv", "precio_anterior", "vigente", "lto",
                       "es_aceite", "ya_diluido", "dilucion_topica", "gotas_touch", "fotosensible",
                       "fuente_precio", "nota"]}),
    ("public.alias", INVENTARIO, "alias", {"alias": "alias", "catalogo_id": "id"}),
    ("public.envases", INVENTARIO, "envases", {
        c: c for c in ["id", "tipo", "ml", "color", "umbral", "costo_paquete", "piezas_paquete", "link"]}),
    ("public.portadores", INVENTARIO, "portadores", {
        c: c for c in ["id", "nombre", "aceite_id", "ml_paquete", "costo_paquete", "fuente"]}),
    ("public.presentaciones", INVENTARIO, "presentaciones", {
        c: c for c in ["id", "nombre", "envase_default", "portador_id", "diluir", "regla_gotas", "nota"]}),
    ("public.frascos", INVENTARIO, "frascos", {
        c: c for c in ["id", "aceite_id", "nombre_original", "ml_frasco", "estado", "ubicacion", "origen", "nota"]}),
    ("public.otros_productos", INVENTARIO, "otros_productos", {
        c: c for c in ["id", "nombre", "producto_id", "contenido", "unidad", "estado", "origen"]}),
    ("public.recetas", INVENTARIO, "recetas", {
        c: c for c in ["id", "nombre", "tipo", "envase_id", "portador_id", "diluir", "escalable", "precio_fijo",
                       "activa", "origen", "nombre_original", "nota"]}),
    ("public.receta_ingredientes", INVENTARIO, "receta_ingredientes", {
        c: c for c in ["receta_id", "aceite_id", "nombre_original", "gotas"]}),
    ("public.clientes", INVENTARIO, "clientes", {c: c for c in ["id", "nombre", "activo", "notas"]}),
    ("public.ventas", INVENTARIO, "ventas", {
        c: c for c in ["id", "fecha", "cliente_id", "receta_id", "producto_original", "cantidad",
                       "precio_unitario", "total", "nota"]}),
    ("public.lista_compras", INVENTARIO, "lista_compras", {
        c: c for c in ["producto", "aceite_id", "cantidad", "prioridad", "agregado_en", "nota"]}),
    ("public.parametros", INVENTARIO, "parametros", {c: c for c in ["parametro", "valor", "fuente"]}),
    ("recetario.fuentes", RECETARIO, "fuentes", {
        c: c for c in ["id", "titulo", "autor_fuente", "marca", "tipo_documento", "prioridad_extraccion", "archivo"]}),
    ("recetario.afecciones", RECETARIO, "afecciones", {
        c: c for c in ["id", "nombre", "categoria", "sistema", "delicada", "alias"]}),
    ("recetario.aceites", RECETARIO, "aceites", {c: c for c in ["id", "nombre", "nombre_en", "marca", "vigente"]}),
    ("recetario.recetas", RECETARIO, "recetas", {
        c: c for c in ["id", "fuente_id", "nombre", "pagina", "autora", "forma", "envase_id", "envase", "base",
                       "poblacion", "vias", "otros_ingredientes", "instrucciones", "nota"]}),
    ("recetario.receta_ingredientes", RECETARIO, "receta_ingredientes", {
        c: c for c in ["receta_id", "aceite_id", "nombre_original", "gotas", "partes"]}),
    ("recetario.receta_afecciones", RECETARIO, "receta_afecciones", {
        c: c for c in ["receta_id", "afeccion_id", "estado"]}),
    ("recetario.aceite_usos", RECETARIO, "aceite_usos", {
        c: c for c in ["fuente_id", "num", "pagina", "titulo_original", "afeccion_id", "aceite_id",
                       "nombre_original", "poblacion", "instrucciones", "nota"]}),
    ("recetario.precauciones", RECETARIO, "precauciones", {
        c: c for c in ["fuente_id", "pagina", "aceite_id", "nombre_original", "grupo", "nivel", "razon"]}),
]

COLUMNAS_TEXTO = {"pagina", "valor", "prioridad_extraccion", "sku"}


def leer_hoja(libro, hoja: str) -> list[dict]:
    filas = list(libro[hoja].iter_rows(values_only=True))
    encabezado = filas[0]
    return [dict(zip(encabezado, f)) for f in filas[1:] if any(v is not None for v in f)]


def valor(columna: str, dato):
    if isinstance(dato, str):
        dato = dato.strip()
        return dato or None
    if dato is None:
        return None
    if columna == "fecha" and isinstance(dato, datetime):
        return dato.date()
    if columna in COLUMNAS_TEXTO:
        return str(dato)
    return dato


def preparar(libros: dict) -> tuple[dict, list[str]]:
    """Devuelve {tabla: (columnas, renglones)} y la lista de renglones que se saltaron."""
    saltados = []
    datos = {}
    for tabla, archivo, hoja, mapa in TABLAS:
        renglones = []
        for fila in leer_hoja(libros[archivo], hoja):
            renglon = {destino: valor(destino, fila.get(origen)) for destino, origen in mapa.items()}
            if tabla == "public.alias" and renglon["catalogo_id"] is None:
                saltados.append(f"Alias `{renglon['alias']}` → {fila.get('nombre_catalogo')}: no está en el catálogo")
                continue
            renglones.append(renglon)
        datos[tabla] = (list(mapa), renglones)
    return datos, saltados


def conteo_inicial(libro) -> tuple[list[dict], list[dict]]:
    frascos = []
    for f in leer_hoja(libro, "frascos"):
        if f["ml_restantes"] and f["ml_restantes"] > 0:
            frascos.append({"tipo": "conteo_inicial", "frasco_id": f["id"], "delta_ml": f["ml_restantes"],
                            "nota": "Conteo físico inicial (nov 2026)"})
    envases = []
    for e in leer_hoja(libro, "envases"):
        if e["cantidad"] and e["cantidad"] > 0:
            envases.append({"tipo": "conteo_inicial", "envase_id": e["id"], "delta_piezas": int(e["cantidad"]),
                            "nota": "Conteo físico inicial (nov 2026)"})
    return frascos, envases


def copiar(cursor, tabla: str, columnas: list[str], renglones: list[dict]):
    """Inserta en bloque. No usa COPY porque el pooler de Supabase corta la conexión a media copia."""
    marcas = ", ".join(["%s"] * len(columnas))
    cursor.executemany(f"insert into {tabla} ({', '.join(columnas)}) values ({marcas})",
                       [[r.get(c) for c in columnas] for r in renglones])


def base_vacia(cursor) -> bool:
    return cursor.execute("select not exists (select 1 from public.catalogo)").fetchone()[0]


def puede_reemplazar(cursor) -> str | None:
    """Devuelve la razón por la que no se debe borrar la base, o None si es seguro."""
    otros = cursor.execute("select count(*) from public.movimientos where tipo <> 'conteo_inicial'").fetchone()[0]
    if otros:
        return f"hay {otros} movimientos que no son del conteo inicial"
    nuevas = cursor.execute("select count(*) from public.ventas where creado_en > "
                            "(select min(fecha) from public.movimientos)").fetchone()[0]
    if nuevas:
        return f"hay {nuevas} ventas registradas después de la migración"
    return None


def vaciar(cursor):
    tablas = ["public.movimientos", "public.bitacora", "public.propuestas"] + [t for t, *_ in reversed(TABLAS)]
    cursor.execute(f"truncate {', '.join(tablas)} restart identity")


def escribir_reporte(cargados: dict, movimientos: tuple, saltados: list[str], revision: dict):
    lineas = [
        "# Reporte de migración a Supabase",
        "",
        f"Generado: {datetime.now():%Y-%m-%d %H:%M} por `scripts/migrar_excel.py`.",
        "",
        "## Renglones cargados",
        "",
        "| Tabla | Renglones |",
        "|---|---|",
        *[f"| `{t}` | {n:,} |" for t, n in cargados.items()],
        f"| `public.movimientos` (conteo inicial de frascos) | {len(movimientos[0]):,} |",
        f"| `public.movimientos` (conteo inicial de envases) | {len(movimientos[1]):,} |",
        "",
        "## Revisión después de cargar",
        "",
        f"- ml de aceite en existencia (suma de `existencias_frascos`): {revision['ml_total']:,.2f}",
        f"- Piezas de envases en existencia (suma de `existencias_envases`): {revision['piezas_total']:,}",
        f"- Frascos con existencia: {revision['frascos_con_aceite']} de {revision['frascos']}",
        "",
        "## No se cargó",
        "",
        *([f"- {s}" for s in saltados] or ["- Nada."]),
        "- Columnas calculadas (costo por gota, costo y precio sugerido de recetas, total de gotas, alertas, "
        "conteos del recetario y la hoja `aceite_afeccion`): se calculan en código.",
        "- Hojas de reporte: `pendientes`, `recetas_omitidas`, `LEEME`.",
        "",
    ]
    REPORTE.write_text("\n".join(lineas), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reemplazar", action="store_true", help="Borra los datos actuales y vuelve a cargar")
    args = parser.parse_args()

    load_dotenv(RAIZ / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Falta DATABASE_URL en .env")

    libros = {archivo: openpyxl.load_workbook(archivo, read_only=True, data_only=True)
              for archivo in (INVENTARIO, RECETARIO)}
    datos, saltados = preparar(libros)
    movimientos = conteo_inicial(libros[INVENTARIO])

    with psycopg.connect(url, autocommit=True) as conexion, conexion.transaction(), conexion.cursor() as cursor:
        if not base_vacia(cursor):
            if not args.reemplazar:
                sys.exit("La base ya tiene datos. Usa --reemplazar para borrarlos y volver a cargar.")
            razon = puede_reemplazar(cursor)
            if razon:
                sys.exit(f"No se reemplaza: {razon}. Eso ya es operación real del negocio.")
            vaciar(cursor)

        for tabla, (columnas, renglones) in datos.items():
            copiar(cursor, tabla, columnas, renglones)
        copiar(cursor, "public.movimientos", ["tipo", "frasco_id", "delta_ml", "nota"], movimientos[0])
        copiar(cursor, "public.movimientos", ["tipo", "envase_id", "delta_piezas", "nota"], movimientos[1])

        revision = {
            "ml_total": float(cursor.execute("select coalesce(sum(ml_restantes), 0) from public.existencias_frascos")
                              .fetchone()[0]),
            "piezas_total": int(cursor.execute("select coalesce(sum(cantidad), 0) from public.existencias_envases")
                                .fetchone()[0]),
            "frascos": cursor.execute("select count(*) from public.frascos").fetchone()[0],
            "frascos_con_aceite": cursor.execute(
                "select count(*) from public.existencias_frascos where ml_restantes > 0").fetchone()[0],
        }
        cargados = {t: cursor.execute(f"select count(*) from {t}").fetchone()[0] for t in datos}
        esperados = {t: len(r) for t, (_, r) in datos.items()}
        if cargados != esperados:
            raise RuntimeError(f"Los conteos no cuadran: {cargados} vs {esperados}")

    escribir_reporte(cargados, movimientos, saltados, revision)
    for tabla, n in cargados.items():
        print(f"{tabla:34} {n:>6,}")
    print(f"{'public.movimientos':34} {len(movimientos[0]) + len(movimientos[1]):>6,}  (conteo inicial)")
    print(f"\nml de aceite: {revision['ml_total']:,.2f} · piezas de envases: {revision['piezas_total']:,}")
    print(f"Saltados: {len(saltados)}  →  {REPORTE}")


if __name__ == "__main__":
    main()
