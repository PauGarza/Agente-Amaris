"""Despliegue en Modal: webhook de Telegram, reporte semanal (lunes 8:00) y consulta para mantener Supabase activa.

Desplegar:   uv run modal deploy modal_app.py
Conectar:    uv run python -X utf8 scripts/configurar_webhook.py <url que imprime el deploy>

Las variables (DATABASE_URL, TELEGRAM_TOKEN, ALLOWED_CHAT_IDS, TELEGRAM_WEBHOOK_SECRET) vienen del
secreto de Modal "amaris-pociones":  uv run modal secret create amaris-pociones --from-dotenv .env --force
"""
import modal

app = modal.App("amaris-pociones")

# Las mismas versiones exactas que uv.lock (las que pasan las pruebas en la laptop): base + extra "bot".
# Si cambia una dependencia: `uv add …` en la laptop, `uv run pytest` y luego desplegar.
imagen = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_sync(extras=["bot"], frozen=True)
    .add_local_python_source("amaris", "evals")
)
secreto = modal.Secret.from_name("amaris-pociones")


@app.function(image=imagen, secrets=[secreto])
@modal.concurrent(max_inputs=10)
@modal.asgi_app()
def webhook():
    import logging
    from collections import deque
    from contextlib import asynccontextmanager

    from fastapi import FastAPI, Header, HTTPException, Request
    from telegram import Update

    from amaris.bot import crear_app
    from amaris.config import cargar_config

    logging.basicConfig(format="%(levelname)s %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    config = cargar_config()
    if not config.webhook_secret:
        raise RuntimeError("Falta TELEGRAM_WEBHOOK_SECRET en el secreto de Modal")
    bot = crear_app(webhook=True)
    vistos = deque(maxlen=500)

    @asynccontextmanager
    async def ciclo_de_vida(_):
        await bot.initialize()
        yield
        await bot.shutdown()

    api = FastAPI(lifespan=ciclo_de_vida, docs_url=None, redoc_url=None, openapi_url=None)

    @api.post("/telegram")
    async def recibir(request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None)):
        if x_telegram_bot_api_secret_token != config.webhook_secret:
            raise HTTPException(status_code=403)
        update = Update.de_json(await request.json(), bot.bot)
        if update.update_id in vistos:
            logging.info("Mensaje repetido %s: Telegram lo reenvió, no se contesta otra vez", update.update_id)
            return {"ok": True}
        vistos.append(update.update_id)
        await bot.process_update(update)
        return {"ok": True}

    return api


@app.function(image=imagen, secrets=[secreto],
              schedule=modal.Cron("0 8 * * 1", timezone="America/Mexico_City"))
async def reporte_semanal():
    """Cada lunes a las 8:00 (CDMX): pedidos por hacer/entregar/cobrar/confirmar con botones, y lo que se está
    acabando con su costo de reposición (decisión de Pau, 23 nov 2026: semanal en vez de diario)."""
    from telegram import Bot
    from telegram.constants import ParseMode

    from amaris.bot import mensajes_agenda
    from amaris.config import cargar_config
    from amaris.db import conectar_lectura
    from amaris.herramientas import consultar_faltantes
    from amaris.pedidos import agenda
    from amaris.textos import texto_faltantes

    config = cargar_config()
    with conectar_lectura(config.database_url) as conexion:
        faltantes = consultar_faltantes(conexion)
        pendientes = agenda(conexion)
    hay_pedidos = bool(pendientes.por_hacer or pendientes.por_confirmar or pendientes.por_entregar
                       or pendientes.por_cobrar)
    if not faltantes and not hay_pedidos:
        print("Nada por avisar hoy.")
        return
    mensajes = [("🗓️ <b>Tu semana</b>", None)]
    if hay_pedidos:
        mensajes += mensajes_agenda(pendientes)
    if faltantes:
        mensajes.append(("🛒 <b>Se está acabando</b>\n" + texto_faltantes(faltantes), None))
    async with Bot(config.telegram_token) as bot:
        for chat_id in config.allowed_chat_ids:
            for texto, botones in mensajes:
                await bot.send_message(chat_id, texto, parse_mode=ParseMode.HTML, reply_markup=botones)
    print(f"Reporte enviado: {len(pendientes.por_hacer)} mezclas por hacer, {len(faltantes)} faltantes.")


@app.function(image=imagen, secrets=[secreto],
              schedule=modal.Cron("0 8 * * 4", timezone="America/Mexico_City"))
def mantener_activa():
    """Cada jueves: una consulta mínima para que Supabase gratis no se pause (se pausa tras 7 días sin actividad;
    con el reporte del lunes nunca pasan más de 4 días). No manda mensajes."""
    from amaris.config import cargar_config
    from amaris.db import conectar_lectura

    with conectar_lectura(cargar_config().database_url) as conexion:
        conexion.execute("select 1")
    print("Supabase activa.")


imagen_panel = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_sync(extras=["web"], frozen=True)
    .add_local_python_source("amaris")
    .add_local_file("panel_web.py", "/root/panel_web.py")
    .add_local_file(".streamlit/config.toml", "/root/.streamlit/config.toml")
)


@app.function(image=imagen_panel, secrets=[secreto], scaledown_window=300)
@modal.concurrent(max_inputs=20)
@modal.web_server(8000, startup_timeout=60)
def panel():
    """Panel web de solo lectura (Streamlit). Pide la contraseña PANEL_CLAVE del secreto."""
    import subprocess

    subprocess.Popen("streamlit run /root/panel_web.py --server.port 8000 --server.address 0.0.0.0 "
                     "--server.headless true --browser.gatherUsageStats false "
                     "--server.enableCORS=false --server.enableXsrfProtection=false", shell=True, cwd="/root")


@app.function(image=imagen, secrets=[secreto])
def probar_comando(nombre: str, texto: str) -> str:
    """Corre un comando del bot en la nube y regresa la respuesta sin mandarla a Telegram.

    uv run modal run modal_app.py::probar_comando --nombre precio --texto digestzen
    """
    from amaris.bot import COMANDOS, argumentos, entrada_cotizar, parsear_cotizacion
    from amaris.config import cargar_config
    from amaris.db import conectar_lectura
    from amaris.herramientas import cotizar_mezcla
    from amaris.textos import texto_cotizacion

    with conectar_lectura(cargar_config().database_url) as conexion:
        if nombre == "cotizar":
            ingredientes, envase, _ = parsear_cotizacion(texto)
            entrada = entrada_cotizar(ingredientes, envase)
            return texto_cotizacion(cotizar_mezcla(conexion, entrada))
        comando = next(c for c in COMANDOS if c.nombre == nombre)
        resultado = comando.herramienta(conexion, comando.entrada(**argumentos(comando, texto.split())))
    return comando.texto(resultado)


@app.function(image=imagen, secrets=[secreto], timeout=1800)
def correr_evals_nube(casos: list[dict], esfuerzo: str = "") -> tuple[str, list[dict]]:
    """Corre los evals en la nube (sin el problema de red de la laptop). Lo llama `evals` de abajo."""
    from evals.correr_evals import Caso, correr

    return correr([Caso(**c) for c in casos], esfuerzo or None)


@app.local_entrypoint()
def evals(solo: str = "", esfuerzo: str = ""):
    """PYTHONUTF8=1 uv run modal run modal_app.py::evals [--solo alcanza] [--esfuerzo low]

    Lee evals/casos.yaml en la laptop, los corre en Modal y guarda evals/reporte.md y evals/resultados.json
    (con --esfuerzo, reporte_<esfuerzo>.md para comparar).
    """
    from evals.correr_evals import cargar_casos, guardar

    casos = cargar_casos(solo or None)
    reporte, resultados = correr_evals_nube.remote([c.model_dump() for c in casos], esfuerzo)
    guardar(reporte, resultados, f"_{esfuerzo}" if esfuerzo else "")
    print(reporte)
