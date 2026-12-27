"""Что агенту нужно снаружи. Реальные системы и тестовый мир реализуют одно и то же."""

from datetime import date
from typing import Protocol


class Refused(Exception):
    """Отказ с причиной: её читает агент и строит новый план."""


class Services(Protocol):
    """Данные человека и услуги ведомств."""

    today: date

    def profile(self) -> dict: ...
    def documents(self, person: str) -> list[str]: ...
    def search(self, query: str) -> list[dict]: ...
    def service(self, service_id: str) -> dict: ...

    def prepare(self, service_id: str, person: str, fields: dict) -> str:
        """Проверяет заявление и описывает, что именно уйдёт. Ничего не отправляет."""

    def submit(self, service_id: str, person: str, fields: dict) -> dict: ...
    def applications(self) -> list[dict]: ...


class Human(Protocol):
    """Канал к человеку: Telegram, приложение или тест."""

    def ask(self, question: str) -> str: ...
    def confirm(self, question: str) -> bool: ...
    def tell(self, text: str) -> None: ...
