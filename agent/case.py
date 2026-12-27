"""Дело человека: согласие, журнал и напоминания. Переживает перезапуски pi."""

from datetime import date, timedelta

from agent.ports import Human, Refused, Services

MARKS = {"одобрено": "✅", "отклонено": "❌"}


class Case:
    def __init__(
        self,
        services: Services,
        human: Human,
        skills=None,
    ):
        self.services, self.human = services, human
        self.skills = skills or {}  # имя -> Skill, только включённые
        self.opened = []  # какие навыки агент открывал
        self.journal = []
        self.alarms = []  # (дата, повод)
        self.declined = []  # заявления, на которые человек ответил «нет»

    def log(self, text):
        self.journal.append(f"{self.services.today:%d.%m}: {text}")

    def submit(self, service_id, person, fields):
        """Проверка, согласие, отправка. Обойти согласие модель не может."""
        request = (service_id, person, fields)
        if request in self.declined:
            raise Refused(
                "Человек уже ответил «нет» на это заявление. Не предлагай его снова."
            )
        content = self.services.prepare(*request)
        if not self.human.confirm(f"Отправить заявление? {content}"):
            self.declined.append(request)
            self.log(f"Человек не согласился: {content}")
            raise Refused("Человек ответил «нет». Заявление не отправлено.")
        application = self.services.submit(*request)
        reason = f" ({application['reason']})" if application.get("reason") else ""
        self.log(
            f"Заявление {application['number']}: {content} — {application['status']}{reason}"
        )
        return application

    def skill(self, name):
        if name not in self.skills:
            raise Refused(f"Нет навыка «{name}». Есть: {', '.join(self.skills)}.")
        self.opened.append(name)
        return self.skills[name].body

    def ask(self, question):
        answer = self.human.ask(question)
        self.log(f"Вопрос человеку: {question} — ответ: {answer}")
        return answer

    def tell(self, text):
        self.log(f"Ответ человеку: {text}")
        self.human.tell(text)

    def statuses(self):
        """Что подано и чем закончилось, по строке на услугу и человека. Собирает код, а не модель."""
        people = self.services.profile()["people"]
        latest = {(a["service_id"], a["person"]): a for a in self.services.applications()}
        lines = []
        for (service_id, person), a in latest.items():
            status = a["status"]
            if status == "отклонено":
                status += f": {a['reason']}"
            elif status != "одобрено":
                status += f", ответ до {date.fromisoformat(a['decision_by']):%d.%m}"
            lines.append(
                f"{MARKS.get(a['status'], '⏳')} {self.services.service(service_id)['name']}, "
                f"{people[person]['name']}: {status}"
            )
        return "\n".join(lines)

    def schedule(self, days, reason):
        if not 1 <= days <= 60:
            raise Refused("days: от 1 до 60.")
        when = self.services.today + timedelta(days=days)
        self.alarms.append((when, reason))
        self.log(f"Напоминание на {when:%d.%m}: {reason}")
        return when

    @staticmethod
    def said(text):
        """Повод для прогона: человек написал сам или ответил на сообщение."""
        return f"Человек пишет: {text}"

    def next_alarm(self):
        """Забирает ближайшее напоминание: (дата, повод) или None."""
        if not self.alarms:
            return None
        self.alarms.sort()
        return self.alarms.pop(0)
