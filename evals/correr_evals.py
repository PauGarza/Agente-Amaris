"""Corre los casos de evals/casos.yaml contra el agente real (LLM + herramientas de solo lectura).

Uso (en la nube, recomendado: desde la laptop las respuestas grandes de Postgres se cuelgan):
    PYTHONUTF8=1 uv run modal run modal_app.py::evals
    PYTHONUTF8=1 uv run modal run modal_app.py::evals --solo alcanza
Uso local (solo con buena red):
    uv run python -X utf8 evals/correr_evals.py [--solo alcanza]

Deja evals/reporte.md (tabla por categoría, costo y tiempos) y evals/resultados.json (detalle por caso).
Ningún caso escribe en el inventario: las propuestas no se guardan. Cada caso sí deja un renglón en
`bitacora` (chat_id 0, mensaje «[eval:<id>] …») para que su costo cuente en el tope de gasto.
"""
import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from amaris.agente import armar_historial, atender, gasto_acumulado, registrar_en_bitacora, textos_de  # noqa: E402
from amaris.config import cargar_config  # noqa: E402
from amaris.db import conectar_lectura  # noqa: E402
from amaris.escritura import conectar_escritura  # noqa: E402
from evals.comparar import calificar, sin_html  # noqa: E402

CARPETA = Path(__file__).resolve().parent
CHAT_EVALS = 0
CRITERIOS = ["herramienta", "argumentos", "propuesta", "texto", "todo"]


class Caso(BaseModel):
    id: str
    categoria: str
    mensaje: str = Field(min_length=1)
    herramienta: str | list[str] = Field(description="La herramienta esperada, o varias si todas dan una buena respuesta")
    argumentos: dict = {}
    propuesta: bool | None = None
    texto_contiene: list[str] = []
    despues: str | list[str] | None = Field(default=None, description="Casos de decisión: herramienta que debe "
                                                                     "venir después de ver el resultado")
    argumentos_despues: dict = {}
    sin: list[str] = Field(default=[], description="Herramientas que no deben aparecer (la rama que no toca)")
    previos: list[dict] = Field(default=[], description="Mensajes anteriores del chat: {mensaje, tool_calls}, "
                                                      "como los guarda la bitácora")


def cargar_casos(solo: str | None, texto: str | None = None) -> list[Caso]:
    texto = texto if texto is not None else (CARPETA / "casos.yaml").read_text(encoding="utf-8")
    casos = [Caso(**c) for c in yaml.safe_load(texto)]
    ids = [c.id for c in casos]
    repetidos = {i for i in ids if ids.count(i) > 1}
    if repetidos:
        raise ValueError(f"Ids repetidos en casos.yaml: {', '.join(sorted(repetidos))}")
    if solo:
        casos = [c for c in casos if solo in (c.categoria, c.id)]
    return casos


def correr_caso(config, caso: Caso) -> dict:
    inicio = time.perf_counter()
    resultado, error = None, None
    try:
        with conectar_lectura(config.database_url) as conexion:
            resultado = atender(conexion, config, caso.mensaje, armar_historial(caso.previos))
    except Exception as falla:
        error = f"{type(falla).__name__}: {falla}"
    segundos = round(time.perf_counter() - inicio, 2)
    with conectar_escritura(config.database_url) as conexion:
        registrar_en_bitacora(conexion, CHAT_EVALS, f"[eval:{caso.id}] {caso.mensaje}", config, resultado, error)

    llamadas = resultado.llamadas if resultado else []
    textos = textos_de(resultado) if resultado else []
    notas = calificar(caso.model_dump(), llamadas, textos, bool(resultado and resultado.propuestas))
    if error:
        notas = {c: False for c in CRITERIOS}
    return {
        "id": caso.id, "categoria": caso.categoria, "mensaje": caso.mensaje, "esperado": caso.herramienta,
        "llamadas": llamadas, "respuesta": sin_html(" | ".join(textos))[:400], "error": error,
        "errores_validacion": resultado.errores if resultado else [], "segundos": segundos,
        "tokens_entrada": resultado.tokens_entrada if resultado else 0,
        "tokens_salida": resultado.tokens_salida if resultado else 0,
        "costo_usd": resultado.costo_usd if resultado else 0.0, **notas,
    }


def porcentaje(bien: int, total: int) -> str:
    return f"{bien / total:.0%}" if total else "—"


def escribir_reporte(resultados: list[dict], modelo: str) -> str:
    por_categoria: dict[str, list[dict]] = defaultdict(list)
    for r in resultados:
        por_categoria[r["categoria"]].append(r)
    lineas = [
        "# Reporte de evals del agente", "",
        f"Generado: {datetime.now():%Y-%m-%d %H:%M} · modelo `{modelo}` · {len(resultados)} casos.", "",
        "| Categoría | Casos | Herramienta | Argumentos | Confirmación | Texto | Todo bien |",
        "|---|---|---|---|---|---|---|",
    ]
    for categoria, filas in list(por_categoria.items()) + [("**Total**", resultados)]:
        celdas = [porcentaje(sum(f[c] for f in filas), len(filas)) for c in CRITERIOS]
        lineas.append(f"| {categoria} | {len(filas)} | " + " | ".join(celdas) + " |")
    costo = sum(r["costo_usd"] for r in resultados)
    tiempos = sorted(r["segundos"] for r in resultados)
    lineas += [
        "", f"- Costo total: US${costo:.5f} (US${costo / len(resultados):.6f} por mensaje).",
        f"- Tokens: {sum(r['tokens_entrada'] for r in resultados):,} de entrada, "
        f"{sum(r['tokens_salida'] for r in resultados):,} de salida.",
        f"- Tiempo por mensaje: mediana {tiempos[len(tiempos) // 2]:.1f} s, máximo {tiempos[-1]:.1f} s.",
    ]
    fallas = [r for r in resultados if not r["todo"]]
    if fallas:
        lineas += ["", "## Casos que fallaron", ""]
        for r in fallas:
            elegidas = ", ".join(f"{l['herramienta']}({l['argumentos']})" for l in r["llamadas"]) or "ninguna"
            malos = ", ".join(c for c in CRITERIOS[:-1] if not r[c])
            lineas += [f"- **{r['id']}** «{r['mensaje']}» — falló: {malos}",
                       f"  - esperado: `{r['esperado']}` · eligió: `{elegidas}`"]
            if r["error"]:
                lineas.append(f"  - error: {r['error']}")
            if r["respuesta"]:
                lineas.append(f"  - respuesta: {r['respuesta'][:200]}")
    return "\n".join(lineas) + "\n"


def correr(casos: list[Caso], esfuerzo: str | None = None) -> tuple[str, list[dict]]:
    """Corre los casos y devuelve (reporte en markdown, resultados por caso). Se niega si ya se llegó al tope.

    esfuerzo: reasoning_effort del modelo para comparar (minimal, low…); sin él, el de la configuración.
    """
    config = cargar_config()
    if esfuerzo:
        config = config.model_copy(update={"llm_esfuerzo": esfuerzo})
    if not config.openai_api_key:
        raise RuntimeError("Falta OPENAI_API_KEY")
    with conectar_lectura(config.database_url) as conexion:
        gastado = gasto_acumulado(conexion)
    if gastado >= config.llm_max_usd:
        raise RuntimeError(f"Ya se gastó US${gastado:.4f} de US${config.llm_max_usd:.2f} (LLM_MAX_USD).")
    resultados = []
    for numero, caso in enumerate(casos, start=1):
        r = correr_caso(config, caso)
        resultados.append(r)
        marca = "✅" if r["todo"] else "❌"
        print(f"{marca} {numero}/{len(casos)} {caso.id}: {', '.join(l['herramienta'] for l in r['llamadas']) or r['error']}")
    return escribir_reporte(resultados, f"{config.llm_model}, esfuerzo {config.llm_esfuerzo}"), resultados


def guardar(reporte: str, resultados: list[dict], sufijo: str = ""):
    (CARPETA / f"reporte{sufijo}.md").write_text(reporte, encoding="utf-8")
    (CARPETA / f"resultados{sufijo}.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--solo", help="Una categoría o un id de caso")
    args = parser.parse_args()
    casos = cargar_casos(args.solo)
    if not casos:
        sys.exit("No hay casos con ese filtro.")
    reporte, resultados = correr(casos)
    guardar(reporte, resultados)
    print()
    print(reporte)


if __name__ == "__main__":
    main()
