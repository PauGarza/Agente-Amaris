"""Aplica en orden los archivos de migrations/ que todavía no se han aplicado en la base de DATABASE_URL.

Cada migración aplicada se anota en la tabla migraciones_aplicadas, así que correrlo dos veces no repite nada.
Uso: uv run python -X utf8 scripts/aplicar_migraciones.py
"""
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
CARPETA = RAIZ / "migrations"

CREAR_REGISTRO = """
create table if not exists public.migraciones_aplicadas (
    nombre      text primary key,
    aplicada_en timestamptz not null default now()
);
alter table public.migraciones_aplicadas enable row level security;
"""


def main():
    load_dotenv(RAIZ / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Falta DATABASE_URL en .env")

    with psycopg.connect(url, autocommit=True) as conexion:
        conexion.execute(CREAR_REGISTRO)
        aplicadas = {fila[0] for fila in conexion.execute("select nombre from public.migraciones_aplicadas")}
        pendientes = [a for a in sorted(CARPETA.glob("*.sql")) if a.name not in aplicadas]
        if not pendientes:
            print("No hay migraciones pendientes.")
            return
        for archivo in pendientes:
            with conexion.transaction():
                conexion.execute(archivo.read_text(encoding="utf-8"))
                conexion.execute("insert into public.migraciones_aplicadas (nombre) values (%s)", (archivo.name,))
            print(f"Aplicada: {archivo.name}")


if __name__ == "__main__":
    main()
