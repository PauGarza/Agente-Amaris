"""Copia completa de la base dentro de la misma base, para probar el bot y luego regresar todo como estaba.

    uv run python -X utf8 scripts/respaldo_bd.py --guardar            # copia public.* a respaldo.*
    uv run python -X utf8 scripts/respaldo_bd.py --restaurar --si     # regresa public.* a la copia

La copia vive en el esquema `respaldo` (la API de Supabase no lo expone) y cubre todas las tablas de public,
incluida la bitácora, menos migraciones_aplicadas. Guardar otra vez reemplaza la copia anterior.
Restaurar vacía las tablas y las vuelve a llenar en una sola transacción: si algo falla, no cambia nada.
Las secuencias de los ids no se tocan: setval no se deshace con un rollback, y moverlas hacia atrás choca con los
ids que ya se usaron. Los ids restaurados siempre son menores que la secuencia actual; solo quedan huecos.
"""
import argparse
import sys
from pathlib import Path

import psycopg

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from amaris.config import cargar_config  # noqa: E402

ESQUEMA = "respaldo"
EXCLUIDAS = {"migraciones_aplicadas"}


def tablas_en_orden(conexion: psycopg.Connection) -> list[str]:
    """Tablas de public ordenadas para que cada una vaya después de las que referencia."""
    tablas = [t for (t,) in conexion.execute(
        "select table_name from information_schema.tables "
        "where table_schema = 'public' and table_type = 'BASE TABLE' order by table_name")
        if t not in EXCLUIDAS]
    dependencias = {t: set() for t in tablas}
    for hija, madre in conexion.execute(
            "select conrelid::regclass::text, confrelid::regclass::text from pg_constraint "
            "where contype = 'f' and connamespace = 'public'::regnamespace"):
        if hija in dependencias and madre in dependencias and hija != madre:
            dependencias[hija].add(madre)
    orden: list[str] = []
    while dependencias:
        listas = sorted(t for t, madres in dependencias.items() if madres <= set(orden))
        if not listas:
            sys.exit(f"Referencias circulares entre: {', '.join(dependencias)}")
        orden.extend(listas)
        for t in listas:
            del dependencias[t]
    return orden


def columnas_escribibles(conexion: psycopg.Connection, tabla: str) -> list[str]:
    return [c for (c,) in conexion.execute(
        "select column_name from information_schema.columns "
        "where table_schema = 'public' and table_name = %s and is_generated = 'NEVER' "
        "order by ordinal_position", [tabla])]


def guardar(conexion: psycopg.Connection) -> dict[str, int]:
    conexion.execute(f"drop schema if exists {ESQUEMA} cascade")
    conexion.execute(f"create schema {ESQUEMA}")
    cuentas = {}
    for tabla in tablas_en_orden(conexion):
        conexion.execute(f"create table {ESQUEMA}.{tabla} as table public.{tabla}")
        cuentas[tabla] = conexion.execute(f"select count(*) from {ESQUEMA}.{tabla}").fetchone()[0]
    return cuentas


def restaurar(conexion: psycopg.Connection) -> dict[str, int]:
    guardadas = {t for (t,) in conexion.execute(
        "select table_name from information_schema.tables where table_schema = %s", [ESQUEMA])}
    if not guardadas:
        sys.exit("No hay respaldo. Primero corre --guardar.")
    orden = tablas_en_orden(conexion)
    faltan = [t for t in orden if t not in guardadas]
    if faltan:
        sys.exit(f"El respaldo no tiene estas tablas (¿se agregaron después?): {', '.join(faltan)}")

    conexion.execute(f"truncate {', '.join('public.' + t for t in orden)}")
    cuentas = {}
    for tabla in orden:
        columnas = ", ".join(columnas_escribibles(conexion, tabla))
        conexion.execute(f"insert into public.{tabla} ({columnas}) overriding system value "
                         f"select {columnas} from {ESQUEMA}.{tabla}")
        cuentas[tabla] = conexion.execute(f"select count(*) from public.{tabla}").fetchone()[0]
    return cuentas


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--guardar", action="store_true")
    grupo.add_argument("--restaurar", action="store_true")
    parser.add_argument("--si", action="store_true", help="Confirma que se puede sobrescribir la base")
    args = parser.parse_args()

    if args.restaurar and not args.si:
        sys.exit("Esto regresa la base al respaldo y borra lo que se hizo después. Agrega --si para hacerlo.")

    with psycopg.connect(cargar_config().database_url) as conexion:
        with conexion.transaction():
            cuentas = guardar(conexion) if args.guardar else restaurar(conexion)
    for tabla, n in cuentas.items():
        print(f"{tabla}: {n}")
    print("Respaldo guardado en el esquema respaldo." if args.guardar else "Listo: la base quedó como en el respaldo.")


if __name__ == "__main__":
    main()
