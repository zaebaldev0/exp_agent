"""Модели и лимиты."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID") or 0)  # номер владельца в Telegram, остальным бот не отвечает

# Модель для pi: «провайдер/модель», список — pi --list-models. Ключи и входы — в самом pi
# (/login) или в .env, например OPENROUTER_API_KEY. Сменить модель: MODEL=... в .env.
MODELS = {
    "haiku": "claude-bridge/claude-haiku-5-5",  # Claude по подписке через pi-claude-bridge
    "sonnet": "claude-bridge/claude-sonnet-5-6",
    "opus": "claude-bridge/claude-opus-5-6",
    "glm": "openrouter/z-ai/glm-5.3",
    "gemma": "openrouter/google/gemma-4-31b-it",
}
DEFAULT_MODEL = os.getenv("MODEL", "sonnet")
PI_HOME = Path.home() / ".pi/agent"


def model_id(name):
    """Короткое имя из MODELS или сразу «провайдер/модель»."""
    if name not in MODELS and "/" not in name:
        raise ValueError(
            f"Нет модели «{name}». Есть: {', '.join(MODELS)} или провайдер/модель"
        )
    return MODELS.get(name, name)


MAX_STEPS = 60  # запросов к модели на всю задачу
MAX_COST_USD = 0.50  # на всю задачу; у подписки цены нет
MAX_RUNS = 10  # прогонов на дело: просьба, ответы человека, напоминания
