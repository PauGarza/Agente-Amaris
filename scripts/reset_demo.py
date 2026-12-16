"""Deja la base en un estado conocido para grabar la demo (y volver a grabarla).

    uv run python -X utf8 scripts/reset_demo.py --guardar            # foto del estado actual
    uv run python -X utf8 scripts/reset_demo.py --restaurar --si     # regresa la base a esa foto

La foto (data/demo/estado_demo.json, fuera de git) guarda lo que el bot puede cambiar: clientes, recetas,
frascos, envases, propuestas, pedidos y movimientos. Al restaurar se borra lo que se creó después, se regresan
los valores de lo que cambió (lugar de frascos, estado, se_compra…) y se vuelve a crear lo que faltaba, todo en
una sola transacción. La bitácora no se toca: es el registro de costos del LLM.
Desde la red del ITAM las respuestas grandes de Postgres se cuelgan: correrlo en casa o con el hotspot.
"""
import argparse
import json
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from amaris.config import cargar_config  # noqa: E402

FOTO = RAIZ / "data" / "demo" / "estado_demo.json"
TABLAS = [
    ("clientes", ["id"]),
    ("recetas", ["id"]),
    ("receta_ingredientes", ["receta_id", "aceite_id"]),
    ("frascos", ["id"]),
    ("envases", ["id"]),
    ("propuestas", ["id"]),
    ("pedidos", ["id"]),
    ("pedido_mezclas", ["id"]),
    ("movimientos", ["id"]),
]
CON_IDENTIDAD = {"pedido_mezclas", "movimientos"}


def tomar_foto(conexion: psycopg.Connection) -> dict[str, list[dict]]:
    foto = {}
    for tabla, llave in TABLAS:
        filas = conexion.execute(f"select * from {tabla} order by {', '.join(llave)}").fetchall()
        foto[tabla] = json.loads(json.dumps(filas, default=str))
    return foto


def valor(v):
    return Jsonb(v) if isinstance(v, (dict, list)) else v


def restaurar(conexion: psycopg.Connection, foto: dict[str, list[dict]]) -> dict[str, dict[str, int]]:
    """Regresa las tablas a la foto. Devuelve cuántos renglones se borraron y se escribieron por tabla."""
    resumen: dict[str, dict[str, int]] = {}
    for tabla, llave in reversed(TABLAS):
        guardadas = {tuple(str(f[c]) for c in llave) for f in foto[tabla]}
        actuales = conexion.execute(f"select {', '.join(llave)} from {tabla}").fetchall()
        sobran = [f for f in actuales if tuple(str(f[c]) for c in llave) not in guardadas]
        condicion = " and ".join(f"{c}::text = %s" for c in llave)
        for f in sobran:
            conexion.execute(f"delete from {tabla} where {condicion}", [str(f[c]) for c in llave])
        resumen[tabla] = {"borrados": len(sobran), "escritos": 0}
    for tabla, llave in TABLAS:
        for fila in foto[tabla]:
            columnas = list(fila)
            actualizar = [c for c in columnas if c not in llave]
            identidad = " overriding system value" if tabla in CON_IDENTIDAD else ""
            al_chocar = (f"do update set {', '.join(f'{c} = excluded.{c}' for c in actualizar)}" if actualizar
                         else "do nothing")
            conexion.execute(
                f"insert into {tabla} ({', '.join(columnas)}){identidad} values ({', '.join(['%s'] * len(columnas))}) "
                f"on conflict ({', '.join(llave)}) {al_chocar}", [valor(fila[c]) for c in columnas])
        resumen[tabla]["escritos"] = len(foto[tabla])
    for tabla in CON_IDENTIDAD:
        conexion.execute(f"select setval(pg_get_serial_sequence('{tabla}', 'id'), "
                         f"coalesce((select max(id) from {tabla}), 0) + 1, false)")
    return resumen


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--guardar", action="store_true")
    grupo.add_argument("--restaurar", action="store_true")
    parser.add_argument("--si", action="store_true", help="Confirma que se puede sobrescribir la base")
    args = parser.parse_args()

    url = cargar_config().database_url
    with psycopg.connect(url, row_factory=dict_row) as conexion:
        if args.guardar:
            foto = tomar_foto(conexion)
            FOTO.parent.mkdir(parents=True, exist_ok=True)
            FOTO.write_text(json.dumps(foto, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"Foto guardada en {FOTO}: " + ", ".join(f"{t} {len(f)}" for t, f in foto.items()))
            return
        if not FOTO.exists():
            sys.exit(f"No hay foto en {FOTO}. Primero corre --guardar.")
        if not args.si:
            sys.exit("Esto regresa la base a la foto y borra lo que se hizo después. Agrega --si para hacerlo.")
        foto = json.loads(FOTO.read_text(encoding="utf-8"))
        with conexion.transaction():
            resumen = restaurar(conexion, foto)
    for tabla, cuenta in resumen.items():
        print(f"{tabla}: {cuenta['borrados']} borrados, {cuenta['escritos']} escritos")
    print("Listo: la base quedó como en la foto.")


if __name__ == "__main__":
    main()
