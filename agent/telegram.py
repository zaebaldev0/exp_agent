"""Канал к одному человеку через Telegram: Human из agent/ports.py."""

import html
import itertools
import queue
import re
import threading

import httpx

from agent.ports import Refused

WAIT = 540  # секунд ждём ответа внутри прогона; у вызова тула предел 600
AWAY = (
    "Человек пока не ответил. Не повторяй вопрос: закончи прогон коротким сообщением. "
    "Когда он напишет, ты продолжишь дело."
)
TG_BASE_URL = "https://api.telegram.org"


class Api:
    def __init__(self, token):
        self._client = httpx.Client(
            base_url=f"{TG_BASE_URL}/bot{token}/",
            timeout=70,
        )

    def __call__(self, method, **params):
        # Адрес запроса содержит токен, поэтому исходную ошибку httpx наружу не выпускаем.
        try:
            data = self._client.post(method, json=params).json()
        except (httpx.HTTPError, ValueError) as error:
            raise RuntimeError(f"Telegram {method}: {type(error).__name__}") from None
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method}: {data.get('description')}")
        return data["result"]


def to_html(text):
    """Разметка модели -> то, что понимает Telegram."""
    text = html.escape(text, quote=False)
    text = re.sub(
        r"^#+ *(.+)$", r"<b>\1</b>", text.replace("**", "\0"), flags=re.MULTILINE
    )
    text = re.sub(r"\0([^\0\n]+)\0", r"<b>\1</b>", text).replace("\0", "")
    text = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", text)
    return re.sub(r"<b><b>(.+?)</b></b>", r"<b>\1</b>", text)


def pieces(text, size=3500):
    """Режет длинное сообщение по строкам."""
    part = ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:
            line, rest = line[:size], line[size:]
            if part:
                yield part
                part = ""
            yield line
            line = rest
        if len(part) + len(line) > size:
            yield part
            part = ""
        part += line
    if part.strip():
        yield part


class TelegramHuman:
    def __init__(self, api, chat, wait=WAIT):
        self.api, self.chat, self.wait = api, chat, wait
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._asking = None  # (номер, 'text' или 'button', очередь ответа)

    def send(self, text, buttons=None, column=False):
        keys = [{"text": label, "callback_data": data} for label, data in buttons or []]
        rows = [[key] for key in keys] if column else [keys]
        markup = {"reply_markup": {"inline_keyboard": rows}} if keys else {}
        parts = list(pieces(text)) or ["…"]
        for number, part in enumerate(parts, 1):
            extra = markup if number == len(parts) else {}
            try:
                self.api(
                    "sendMessage",
                    chat_id=self.chat,
                    text=to_html(part),
                    parse_mode="HTML",
                    **extra,
                )
            except RuntimeError as error:
                if "parse" not in str(error):
                    raise
                self.api("sendMessage", chat_id=self.chat, text=part, **extra)

    def _wait(self, kind, text, buttons=None):
        number, box = next(self._ids), queue.Queue(1)
        with self._lock:
            self._asking = (number, kind, box)
        try:
            self.send(
                text,
                buttons and [(label, f"{number}:{data}") for label, data in buttons],
            )
            return box.get(timeout=self.wait)
        except queue.Empty:
            raise Refused(AWAY) from None
        finally:
            with self._lock:
                self._asking = None

    def _answer(self, kind, value, number=None):
        with self._lock:
            if (
                not self._asking
                or self._asking[1] != kind
                or number not in (None, self._asking[0])
            ):
                return False
            try:
                self._asking[2].put_nowait(value)
            except queue.Full:
                return False
            return True

    # --- Human ---

    def ask(self, question):
        return self._wait("text", question)

    def confirm(self, question):
        return (
            self._wait(
                "button",
                question,
                [("✅ Да", "yes"), ("❌ Нет", "no")],
            )
            == "yes"
        )

    def tell(self, text):
        self.send(text)

    # --- что пришло из Telegram ---

    def got_text(self, text):
        """True, если это ответ на заданный вопрос."""
        return self._answer("text", text)

    def got_button(self, data):
        """Кнопка действует только на свой вопрос: старое «Да» не подтвердит новое заявление."""
        number, _, value = data.partition(":")
        return (
            number.isdigit()
            and value in ("yes", "no")
            and self._answer("button", value, int(number))
        )
