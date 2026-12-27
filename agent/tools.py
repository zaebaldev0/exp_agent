"""Тулы агента. Описания читает модель, поэтому в них сказано, когда звать тул."""

import functools
import socket
import threading
import time
from contextlib import contextmanager

import uvicorn
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from agent.ports import Refused


def build(case):
    services = case.services
    server = MCPServer("assistant")
    lock = threading.Lock()  # pi может вызвать несколько тулов сразу

    def tool(function):
        @functools.wraps(function)
        def guarded(*args, **kwargs):
            with lock:
                try:
                    return function(*args, **kwargs)
                except Refused as refusal:
                    raise ToolError(str(refusal)) from refusal

        server.add_tool(guarded, structured_output=False)
        return function

    @tool
    def get_profile() -> dict:
        """Семья: id и имена людей, новый адрес, оформлена ли уже регистрация по нему, есть ли ЭЦП.
        Данные всегда свежие. Начинай с этого, и после пробуждения тоже."""
        return services.profile()

    @tool
    def get_documents(person: str) -> list[str]:
        """Какие документы есть у человека. person — id из get_profile."""
        return services.documents(person)

    @tool
    def search_services(query: str) -> list[dict]:
        """Поиск услуг ведомств по словам. Возвращает id для get_service."""
        return services.search(query)

    @tool
    def get_service(service_id: str) -> dict:
        """Требования услуги: для кого, документы, поля, срок в днях, можно ли онлайн.
        Вызывай до submit_application."""
        return services.service(service_id)

    @tool
    def submit_application(
        service_id: str, person: str, fields: dict[str, str] | None = None
    ) -> dict:
        """Подать заявление за человека. Согласие система спросит сама, отдельно не спрашивай.
        Документы приложатся сами. Ответ «отклонено» содержит причину: устрани её и подай снова."""
        return case.submit(service_id, person, fields or {})

    @tool
    def list_applications() -> list[dict]:
        """Все заявления: статус, причина отказа, срок решения. Причина верна на день отказа и сама
        не обновляется: если она устранена, подай заново."""
        return services.applications()

    @tool
    def ask_user(question: str) -> str:
        """Спросить человека о том, чего нет в других тулах, например о выборе."""
        return case.ask(question)

    @tool
    def schedule(days: int, reason: str) -> str:
        """Проснуться через days дней и продолжить дело. Вызывай, если надо чего-то ждать:
        без этого дело после ответа не продолжится. reason — что тогда сделать."""
        return f"Напоминание на {case.schedule(days, reason).isoformat()}."

    if case.skills:

        @tool
        def get_skill(name: str) -> str:
            """Полный текст навыка из списка в правилах. Открой, как только узнал ситуацию из описания."""
            return case.skill(name)

    return server


@contextmanager
def serve(case):
    """Раздаёт тулы дела на свободном порту localhost, пока работает pi. Отдаёт адрес."""
    app = build(case).streamable_http_app(stateless_http=True, json_response=True)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, args=([listener],), daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("Тулы не запустились")
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}/mcp"
    finally:
        server.should_exit = True
        thread.join(10)
        listener.close()
