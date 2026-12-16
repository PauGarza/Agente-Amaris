"""Configuración leída de .env (local) o de las variables de entorno del secreto de Modal."""
import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

RAIZ = Path(__file__).resolve().parents[1]


class Config(BaseModel):
    database_url: str
    telegram_token: str
    allowed_chat_ids: set[int]
    webhook_secret: str | None = None
    openai_api_key: str | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-5.4-mini"
    llm_esfuerzo: str = "none"
    llm_max_usd: float = 1.0
    llm_usd_millon_entrada: float = 0.75
    llm_usd_millon_salida: float = 4.50


def cargar_config() -> Config:
    load_dotenv(RAIZ / ".env")
    faltan = [v for v in ("DATABASE_URL", "TELEGRAM_TOKEN", "ALLOWED_CHAT_IDS") if not os.environ.get(v)]
    if faltan:
        raise RuntimeError(f"Faltan variables: {', '.join(faltan)}")
    ids = {int(i) for i in os.environ["ALLOWED_CHAT_IDS"].split(",") if i.strip()}
    opcionales = {
        "llm_base_url": os.environ.get("LLM_BASE_URL"),
        "llm_model": os.environ.get("LLM_MODEL"),
        "llm_esfuerzo": os.environ.get("LLM_ESFUERZO"),
        "llm_max_usd": os.environ.get("LLM_MAX_USD"),
        "llm_usd_millon_entrada": os.environ.get("LLM_USD_MILLON_ENTRADA"),
        "llm_usd_millon_salida": os.environ.get("LLM_USD_MILLON_SALIDA"),
    }
    return Config(database_url=os.environ["DATABASE_URL"], telegram_token=os.environ["TELEGRAM_TOKEN"],
                  allowed_chat_ids=ids, webhook_secret=os.environ.get("TELEGRAM_WEBHOOK_SECRET") or None,
                  openai_api_key=os.environ.get("OPENAI_API_KEY") or None,
                  **{k: v for k, v in opcionales.items() if v})
