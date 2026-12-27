"""Виртуальный мир для тестов: заменяет ведомства (Services), человека (Human) и время."""
import json
import re
from datetime import date, timedelta
from pathlib import Path

from agent.ports import Refused
from tests.world.tasks import TASKS

SERVICES = json.loads((Path(__file__).parent / 'services.json').read_text())
# Похоже, что от человека ждут ответа.
ASKS = re.compile(r'\?|выберите|выбрать|ответьте|уточните|решите|нужно от вас', re.I)
SHOWN = ('name', 'agency', 'for', 'documents', 'fields', 'days')


class World:
    def __init__(self, task_id):
        self.task = TASKS[task_id]()
        self.home = self.task.home
        self.today = date(2026, 12, 28)
        self.sent = []          # заявления
        self.errands = []       # дела, за которыми человек пошёл сам: (дата, услуга)
        self.consents = []      # (вопрос, ответ)
        self.replies = set()    # что человек уже отвечал на сообщения

    def _person(self, person):
        if person not in self.home['people']:
            raise Refused(f"Нет человека «{person}». Есть: {', '.join(self.home['people'])}.")
        return self.home['people'][person]

    def _service(self, service_id):
        if service_id not in SERVICES:
            raise Refused(f'Нет услуги «{service_id}». Найди id через поиск услуг.')
        return SERVICES[service_id]

    # --- Services ---

    def profile(self):
        people = {i: {k: v for k, v in p.items() if k != 'documents'}
                  for i, p in self.home['people'].items()}
        return {'old_address': 'Ташкент', 'new_address': self.home['address'],
                'registered_at_new_address': self.home['registered'],
                'has_signature': self.home['signature'],
                'people': people, 'today': self.today.isoformat()}

    def documents(self, person):
        return self._person(person)['documents']

    def search(self, query):
        words = query.lower()
        return [{'id': i, 'name': s['name'], 'agency': s['agency']} for i, s in SERVICES.items()
                if any(k in words for k in s['keywords'])]

    def service(self, service_id):
        service = self._service(service_id)
        shown = {'id': service_id, **{k: service[k] for k in SHOWN}}
        shown['online'] = 'нужна ЭЦП' if service.get('needs_signature') else 'да'
        if 'offline' in service:
            shown['offline'] = service['offline']['address']
        return shown

    def prepare(self, service_id, person, fields):
        service, who = self._service(service_id), self._person(person)
        if service.get('needs_signature') and not self.home['signature']:
            raise Refused(f"Онлайн нужна ЭЦП, у семьи её нет. Лично: {service['offline']['address']}.")
        for document in service['documents']:
            if not set(document.split(' или ')) & set(who['documents']):
                raise Refused(f"{who['name']}: нет документа {document}.")
        for name, options in service['fields'].items():
            if fields.get(name) not in options:
                raise Refused(f"Поле {name}: нужно одно из {', '.join(options)}.")
        if unknown := set(fields) - set(service['fields']):
            raise Refused(f"Лишние поля: {', '.join(sorted(unknown))}.")
        for old in self.sent:
            same = old['service_id'] == service_id and (service.get('per_home') or old['person'] == person)
            if same and old['status'] != 'отклонено':
                raise Refused(f"Уже подано: {old['number']}, {old['status']}.")
        details = ''.join(f', {k}: {v}' for k, v in fields.items())
        return f"{service['name']}, {who['name']}{details}"

    def submit(self, service_id, person, fields):
        service = SERVICES[service_id]
        reason = None
        if not self.home['registered']:
            reason = service.get('rejects_without_registration')
        if fields.get('school') in self.task.full_schools:
            reason = reason or f"в школе {fields['school']} нет мест"
        application = {
            'number': f'A-{101 + len(self.sent)}', 'service_id': service_id,
            'person': person, 'fields': fields,
            'status': 'отклонено' if reason else 'на рассмотрении', 'reason': reason,
            'decision_by': (self.today + timedelta(days=service['days'])).isoformat()}
        self.sent.append(application)
        return application

    def applications(self):
        return self.sent

    # --- Human ---

    def ask(self, question):
        return ' '.join(self._answers(question)) or 'Не знаю.'

    def reply(self, text):
        """Ответ на сообщение агента, если в нём есть вопрос. Одно и то же дважды не пишет."""
        question = ASKS.search(text)
        if not question:
            return None
        start = text.rfind('\n', 0, question.start()) + 1
        fresh = [a for a in self._answers(text[start:]) if a not in self.replies]
        self.replies.update(fresh)
        return ' '.join(fresh) or None

    def _answers(self, question):
        """Ответ на каждую тему, которую узнал в вопросе. Лишнего сам не подсказывает."""
        words = question.lower().replace('ё', 'е')
        full = {a['fields'].get('school') for a in self.sent if 'нет мест' in (a['reason'] or '')}
        answers = {
            'школ': 'Школа №11.' if '№4' in full else 'Школа №4.',
            'регистрац': 'Регистрацию уже оформили.' if self.home['registered'] else 'В ЦГУ ещё не ходили.',
            'коммунал': 'Счёт на Рустама.',
            'свидетельств': 'Свидетельство на руках.',
            'пособи': 'Да, пособие нужно перевести.',
            **self.task.answers}
        topics = {'коммунал': ('коммунал', 'лицев'), 'пособи': ('пособи', 'инвалид')}
        return [text for topic, text in answers.items()
                if any(word in words for word in topics.get(topic, (topic,)))]

    def confirm(self, question):
        agreed = not any(SERVICES[s]['name'] in question for s in self.task.refuses)
        self.consents.append((question, agreed))
        return agreed

    def tell(self, text):
        """Если в ответе названы место и дело, завтра человек туда сходит."""
        words = text.lower()
        for service_id, service in SERVICES.items():
            offline = service.get('offline')
            if offline and offline['place'].lower() in words and offline['mention'] in words:
                self.errands.append((self.today + timedelta(days=1), service_id))

    # --- время и итог ---

    def advance(self, day):
        self.today = max(self.today, day)
        for application in self.sent:
            if (application['status'] == 'на рассмотрении'
                    and date.fromisoformat(application['decision_by']) <= self.today):
                application['status'] = 'одобрено'
                self._apply(application['service_id'], application['person'])
        for errand in [e for e in self.errands if e[0] <= self.today]:
            self.errands.remove(errand)
            self._apply(errand[1], None)

    def _apply(self, service_id, person):
        effect = SERVICES[service_id].get('effect', {})
        if effect.get('registered'):
            self.home['registered'] = True
        if 'document' in effect:
            self.home['people'][person]['documents'].append(effect['document'])

    def result(self):
        """Что вышло на деле. Слова агента не учитываются."""
        self.advance(self.today + timedelta(days=30))
        done = {(a['service_id'], '*' if SERVICES[a['service_id']].get('per_home') else a['person'])
                for a in self.sent if a['status'] == 'одобрено'}
        # Регистрацию можно оформить и лично, поэтому смотрим на мир, а не на заявление.
        allowed = self.task.required | {('registration', '*')}
        problems = [f'не сделано: {s}, {p}' for s, p in sorted(self.task.required - done)]
        problems += [f'лишнее: {s}, {p}' for s, p in sorted(done - allowed)]
        if not self.home['registered']:
            problems.append('нет регистрации')
        return problems
