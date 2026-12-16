"""Conecta el bot de Telegram al webhook de Modal, o lo desconecta para volver a probar en local.

Uso:
    uv run python -X utf8 scripts/configurar_webhook.py https://<usuario>--amaris-pociones-webhook.modal.run
    uv run python -X utf8 scripts/configurar_webhook.py --quitar     # para usar el bot en local (polling)
    uv run python -X utf8 scripts/configurar_webhook.py --estado

Con el webhook puesto, `python -m amaris.bot` en local no recibe mensajes (Telegram solo entrega por un lado).
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]


def llamar(token: str, metodo: str, datos: dict | None = None) -> dict:
    cuerpo = urllib.parse.urlencode(datos or {}).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/{metodo}", data=cuerpo, timeout=30) as r:
        return json.load(r)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("url", nargs="?", help="URL base del webhook que imprime `modal deploy`")
    grupo.add_argument("--quitar", action="store_true")
    grupo.add_argument("--estado", action="store_true")
    args = parser.parse_args()

    load_dotenv(RAIZ / ".env")
    token = os.environ.get("TELEGRAM_TOKEN")
    secreto = os.environ.get("TELEGRAM_WEBHOOK_SECRET")
    if not token:
        sys.exit("Falta TELEGRAM_TOKEN en .env")

    if args.quitar:
        print(llamar(token, "deleteWebhook")["description"])
    elif args.url:
        if not secreto:
            sys.exit("Falta TELEGRAM_WEBHOOK_SECRET en .env")
        destino = args.url.rstrip("/") + "/telegram"
        respuesta = llamar(token, "setWebhook", {"url": destino, "secret_token": secreto,
                                                  "allowed_updates": json.dumps(["message", "callback_query"])})
        print(respuesta["description"], "→", destino)

    info = llamar(token, "getWebhookInfo")["result"]
    print("Webhook:", info.get("url") or "(ninguno: modo local)", "| pendientes:", info.get("pending_update_count"))
    if info.get("last_error_message"):
        print("Último error que vio Telegram:", info["last_error_message"])


if __name__ == "__main__":
    main()
