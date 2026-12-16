"""Pone la etiqueta y el lugar (1–25) de cada frasco de las cajas 1–4 según el orden de la captura de Pau.

El orden de las filas en data/captura/captura_inicial.xlsx (hoja frascos) es el orden físico de cada caja.
Uso:
    uv run python -X utf8 scripts/posiciones_desde_captura.py            # muestra qué cambiaría
    uv run python -X utf8 scripts/posiciones_desde_captura.py --aplicar  # lo guarda
"""
import argparse
import os
import sys
from pathlib import Path

import openpyxl
import psycopg
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from amaris.cajas import CAJAS, CAPACIDAD  # noqa: E402

CAPTURA = RAIZ / "data/captura/captura_inicial.xlsx"


def lugares_de_captura() -> list[tuple[str, str, str, int]]:
    hoja = openpyxl.load_workbook(CAPTURA, read_only=True, data_only=True)["frascos"]
    filas = list(hoja.iter_rows(values_only=True))
    col = {nombre: i for i, nombre in enumerate(filas[0])}
    contador = {c: 0 for c in CAJAS}
    lugares = []
    for fila in filas[1:]:
        ubicacion, estado = fila[col["ubicacion"]], fila[col["estado"]]
        if ubicacion in CAJAS and estado != "vacío":
            contador[ubicacion] += 1
            lugares.append((fila[col["id"]], fila[col["aceite"]], ubicacion, contador[ubicacion]))
    llenas = {c: n for c, n in contador.items() if n > CAPACIDAD}
    if llenas:
        sys.exit(f"Hay cajas con más de {CAPACIDAD} frascos en la captura: {llenas}")
    return lugares


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--aplicar", action="store_true")
    args = parser.parse_args()
    load_dotenv(RAIZ / ".env")

    lugares = lugares_de_captura()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conexion:
        actuales = {f[0]: f[1:] for f in conexion.execute(
            "select id, etiqueta, ubicacion, posicion from frascos where id = any(%s)", ([l[0] for l in lugares],))}
        faltan = [l[0] for l in lugares if l[0] not in actuales]
        if faltan:
            sys.exit(f"Frascos de la captura que no están en la base: {faltan}")
        cambios = [l for l in lugares if actuales[l[0]] != l[1:]]
        for frasco_id, etiqueta, ubicacion, posicion in cambios:
            antes = actuales[frasco_id]
            print(f"{frasco_id} {etiqueta}: {antes[1]} lugar {antes[2]} → {ubicacion} lugar {posicion}"
                  + (f" (etiqueta antes: {antes[0]})" if antes[0] and antes[0] != etiqueta else ""))
        print(f"\n{len(cambios)} frascos cambian de {len(lugares)} en las cajas 1–4.")
        if not args.aplicar:
            print("No se guardó nada. Usa --aplicar para guardarlo.")
            return
        with conexion.transaction():
            conexion.cursor().executemany("update frascos set etiqueta = %s, ubicacion = %s, posicion = %s where id = %s",
                                 [(e, u, p, i) for i, e, u, p in lugares])
        print("Guardado.")


if __name__ == "__main__":
    main()
