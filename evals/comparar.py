"""Cómo se califica un caso de eval. Funciones puras: sin base de datos ni LLM."""
import json

from amaris.normalizar import clave
from amaris.textos import sin_html


def coincide(esperado, real) -> bool:
    """¿El argumento real cumple lo esperado?

    - Texto: basta con que lo esperado aparezca dentro de lo real, sin acentos, mayúsculas ni espacios
      («apapacho» coincide con «Apapacho»; «vial» con «vial 5 ml»; «digestzen» con «Digest Zen»).
    - Números: iguales.
    - Diccionarios: cada llave esperada debe coincidir; las llaves de más en lo real no importan.
    - Listas: mismo largo y cada elemento coincide en orden.
    - None esperado: lo real debe faltar o ser None.
    """
    if esperado is None:
        return real is None
    if isinstance(esperado, bool):
        return real is esperado
    if isinstance(esperado, (int, float)):
        return isinstance(real, (int, float)) and not isinstance(real, bool) and float(real) == float(esperado)
    if isinstance(esperado, str):
        return isinstance(real, str) and clave(esperado).replace(" ", "") in clave(real).replace(" ", "")
    if isinstance(esperado, dict):
        return isinstance(real, dict) and all(coincide(v, real.get(k)) for k, v in esperado.items())
    if isinstance(esperado, list):
        return isinstance(real, list) and len(esperado) == len(real) and all(map(coincide, esperado, real))
    return esperado == real


def argumentos(llamada: dict) -> dict:
    try:
        return json.loads(llamada.get("argumentos") or "{}")
    except json.JSONDecodeError:
        return {}


def como_lista(valor) -> list:
    if valor is None:
        return []
    return valor if isinstance(valor, list) else [valor]


def decidio_bien(caso: dict, llamadas: list[dict]) -> bool:
    """Para casos de decisión: después de la consulta vino la herramienta esperada (`despues`, con
    `argumentos_despues`) y no apareció ninguna de las prohibidas (`sin`)."""
    nombres = [l["herramienta"] for l in llamadas]
    if any(h in nombres for h in como_lista(caso.get("sin"))):
        return False
    despues = como_lista(caso.get("despues"))
    if not despues:
        return True
    aceptadas = como_lista(caso["herramienta"])
    primera = next((i for i, n in enumerate(nombres) if n in aceptadas), None)
    if primera is None:
        return False
    siguientes = [argumentos(l) for l in llamadas[primera + 1:] if l["herramienta"] in despues]
    return any(coincide(caso.get("argumentos_despues") or {}, a) for a in siguientes)


def calificar(caso: dict, llamadas: list[dict], textos: list[str], hubo_propuesta: bool) -> dict:
    """Compara lo que hizo el agente con lo esperado del caso. Devuelve una casilla por criterio.
    En los casos de decisión, «herramienta» también exige la herramienta de después y ninguna prohibida."""
    nombres = [l["herramienta"] for l in llamadas]
    aceptadas = como_lista(caso["herramienta"])
    herramienta_ok = any(h in nombres for h in aceptadas) and decidio_bien(caso, llamadas)
    candidatas = [argumentos(l) for l in llamadas if l["herramienta"] in aceptadas]
    argumentos_ok = herramienta_ok and any(coincide(caso.get("argumentos") or {}, a) for a in candidatas)
    propuesta_ok = caso.get("propuesta") is None or caso["propuesta"] == hubo_propuesta
    texto = clave(sin_html(" ".join(textos)))
    texto_ok = all(clave(t) in texto for t in caso.get("texto_contiene") or [])
    return {"herramienta": herramienta_ok, "argumentos": argumentos_ok, "propuesta": propuesta_ok,
            "texto": texto_ok, "todo": herramienta_ok and argumentos_ok and propuesta_ok and texto_ok}
