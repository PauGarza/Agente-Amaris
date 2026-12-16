"""Conexiones a la base (Supabase Postgres)."""
import psycopg
from psycopg.rows import dict_row


def conectar_lectura(database_url: str) -> psycopg.Connection:
    """Conexión de solo lectura: Postgres rechaza cualquier escritura que se intente por aquí."""
    conexion = psycopg.connect(database_url, row_factory=dict_row, autocommit=True)
    conexion.execute("set session characteristics as transaction read only")
    return conexion
