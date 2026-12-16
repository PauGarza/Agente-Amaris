"""Fechas en español como las escribe Pau: hoy, mañana, viernes, 25/11, 25 nov, 25 de noviembre."""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from amaris.normalizar import clave

ZONA = ZoneInfo("America/Mexico_City")
MESES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9, "set": 9,
         "oct": 10, "nov": 11, "dic": 12}
DIAS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
NOMBRE_DIA = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
NOMBRE_MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
DIA_LARGO = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MES_LARGO = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
             "noviembre", "diciembre"]


def hoy() -> date:
    return datetime.now(ZONA).date()


def fecha_larga(fecha: date) -> str:
    return f"{DIA_LARGO[fecha.weekday()]} {fecha.day} de {MES_LARGO[fecha.month - 1]} de {fecha.year}"


def leer_fecha(texto: str, referencia: date) -> date | None:
    """Devuelve la fecha o None si no se entiende. Sin año, toma la próxima vez que llegue esa fecha."""
    t = clave(texto)
    while m := re.match(r"(el|este|esta|proximo|proxima|para) ", t):
        t = t[m.end():]
    if m := re.fullmatch(r"(\d{4}) (\d{1,2}) (\d{1,2})", t):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    if t == "hoy":
        return referencia
    if t in ("manana", "mañana"):
        return referencia + timedelta(days=1)
    if t in ("pasado manana", "pasado mañana"):
        return referencia + timedelta(days=2)
    if t in DIAS:
        dias = (DIAS[t] - referencia.weekday()) % 7
        return referencia + timedelta(days=dias or 7)
    if m := re.fullmatch(r"(\d{1,2})[\s/-]+(\d{1,2})(?:[\s/-]+(\d{2,4}))?", t):
        dia, mes, anio = int(m.group(1)), int(m.group(2)), m.group(3)
    elif m := re.fullmatch(r"(\d{1,2})\s+(?:de\s+)?([a-z]+)(?:\s+(?:de\s+)?(\d{4}))?", t):
        mes = MESES.get(m.group(2)[:3])
        if mes is None:
            return None
        dia, anio = int(m.group(1)), m.group(3)
    else:
        return None
    try:
        if anio:
            anio = int(anio) + (2000 if len(anio) == 2 else 0)
            return date(anio, mes, dia)
        fecha = date(referencia.year, mes, dia)
        return fecha if fecha >= referencia else date(referencia.year + 1, mes, dia)
    except ValueError:
        return None


def fecha_corta(fecha: date | None, referencia: date) -> str:
    if fecha is None:
        return "sin fecha"
    diferencia = (fecha - referencia).days
    especial = {0: "hoy", 1: "mañana", -1: "ayer"}.get(diferencia)
    texto = f"{NOMBRE_DIA[fecha.weekday()]} {fecha.day} {NOMBRE_MES[fecha.month - 1]}"
    if especial:
        return f"{especial} ({texto})"
    if diferencia < 0:
        return f"{texto} ⏰ atrasado"
    return texto
