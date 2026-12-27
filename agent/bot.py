"""Программа агента: ждёт сообщения из Telegram и на каждое запускает solve().

Про ведомства ничего не знает: их даёт тот, кто вызывает serve(). Сейчас это tests/bot.py.
"""

import logging
import queue
import secrets
import threading
import time

import config
from agent.agent import Meter, solve
from agent.case import Case
from agent.skills import Library
from agent.telegram import Api, TelegramHuman

OWNER = config.ROOT / "logs" / "bot-owner"
log = logging.getLogger("bot")


class Session:
    """Дело владельца. Сообщения кладёт в очередь один поток, агента запускает другой."""

    alarm_buttons = None  # кнопки под сообщением о напоминании

    def __init__(
        self,
        human,
        services,
        model=config.DEFAULT_MODEL,
        run=solve,
    ):
        self.human = human
        self.model = model
        self.run = run
        self.jobs = queue.Queue()  # поводы запустить агента
        self.busy = False
        self.open(services)

    def open(self, services):
        """Новое дело."""
        self.case = Case(services, self.human, Library().active())
        self.shown = ""  # какие статусы человек уже видел

    def hello(self):
        self.human.send("Напиши, что нужно сделать.")

    def text(self, text):
        """Человек написал: это или ответ на вопрос агента, или новый повод."""
        if text == "/start":
            self.hello()
        elif not self.human.got_text(text):
            self.jobs.put(Case.said(text))

    def button(self, data):
        """Возвращает подсказку, которая всплывёт у человека."""
        return "" if self.human.got_button(data) else "Этот вопрос уже закрыт"

    def work(self):
        """Второй поток: берёт поводы по одному, пока работает программа."""
        while True:
            reason = self.jobs.get()  # пусто — ждём
            self.step(reason)

    def step(self, reason):
        """Один повод: запустить агента и показать, что вышло."""
        self.busy = True
        done = threading.Event()
        threading.Thread(target=self._typing, args=(done,), daemon=True).start()
        try:
            answer = self.run(
                model=self.model,
                case=self.case,
                reason=reason,
                transcript=[],
                meter=Meter(),
            )
            self.tell(answer)
            self.report()
        except Exception as error:
            log.error("прогон сорвался: %r", error)
            try:
                self.human.send("Сбой, агент не ответил. Напиши ещё раз.")
            except RuntimeError as failed:
                log.error("%s", failed)
        finally:
            self.busy = False
            done.set()

    def tell(self, answer):
        self.case.tell(answer)

    def report(self):
        statuses = self.case.statuses()
        if statuses != self.shown:
            self.shown = statuses
            self.human.send(f"📋 **Заявления**\n{statuses}")
        if self.case.alarms:
            when = min(self.case.alarms)[0]
            self.human.send(f"⏰ Агент проснётся {when:%d.%m.%Y}", self.alarm_buttons)

    def _typing(self, done):
        while not done.is_set():
            try:
                self.human.api(
                    "sendChatAction",
                    chat_id=self.human.chat,
                    action="typing",
                )
            except RuntimeError:
                pass
            done.wait(5)


def pair(update, code):
    """Чат владельца, если это личное сообщение с одноразовым кодом."""
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    if chat.get("type") == "private" and message.get("text") == f"/start {code}":
        return chat["id"]
    return None


def updates(api):
    """Бесконечный поток событий из Telegram."""
    offset = 0
    while True:
        try:
            batch = api(
                "getUpdates",
                offset=offset,
                timeout=50,
                allowed_updates=["message", "callback_query"],
            )
        except RuntimeError as error:
            log.warning("%s", error)
            time.sleep(5)
            continue
        for update in batch:
            offset = update["update_id"] + 1
            yield update


def handle(session, api, owner, update):
    """Чужие сообщения и кнопки не обрабатываются и не записываются."""
    query, message = update.get("callback_query"), update.get("message")
    if query and query["from"]["id"] == owner:
        note = session.button(query.get("data", ""))
        api("answerCallbackQuery", callback_query_id=query["id"], text=note)
    elif message and message["chat"]["id"] == owner and message.get("text"):
        session.text(message["text"])


def serve(make_session):
    """Запускает бота и не возвращается. make_session(human) -> Session с подключёнными ведомствами."""
    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s %(name)s %(message)s"
    )
    if not config.BOT_TOKEN:
        raise SystemExit("Нет BOT_TOKEN в .env")
    api = Api(config.BOT_TOKEN)
    stream = updates(api)
    first = not OWNER.exists()
    if first:
        code = secrets.token_urlsafe(16)
        print(
            f"Привязка: https://t.me/{api('getMe')['username']}?start={code}",
            flush=True,
        )
        chat = next(filter(None, (pair(u, code) for u in stream)))
        OWNER.parent.mkdir(exist_ok=True)
        OWNER.write_text(str(chat))
    owner = int(OWNER.read_text())
    session = make_session(TelegramHuman(api, owner))
    if first:
        session.hello()
    print("Бот работает", flush=True)
    threading.Thread(target=session.work, daemon=True).start()
    for update in stream:
        try:
            handle(session, api, owner, update)
        except RuntimeError as error:
            log.error("%s", error)
