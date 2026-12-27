"""Бот на виртуальном мире: python -m tests.bot. Ведомства и семья придуманы, агент настоящий.

/new — выбрать ситуацию, /skip — перемотать время к напоминанию. Отвечает только владельцу.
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
from tests.world.tasks import TASKS
from tests.world.world import World

OWNER = config.ROOT / 'logs' / 'bot-owner'
HELLO = ('**Тестовый режим.** Агент настоящий, а семья, ведомства и время придуманы: '
         'никуда на самом деле ничего не отправляется. Настоящие личные данные не присылай.\n\n'
         '/new — выбрать ситуацию\n'
         '/skip — перемотать время к напоминанию')
DOCUMENTS = {'passport': 'паспорт', 'birth_certificate': 'свидетельство о рождении',
             'disability_certificate': 'справка об инвалидности'}
log = logging.getLogger('bot')


class Session:
    """Дело владельца. Прогоны идут по одному в отдельном потоке."""
    def __init__(self, human, model=config.DEFAULT_MODEL, run=solve):
        self.human, self.model, self.run = human, model, run
        self.jobs = queue.Queue()
        self.busy = False
        self.reset('T1')

    def reset(self, task_id):
        self.world = World(task_id)
        self.case = Case(self.world, self.human, Library().active())
        self.shown = ''

    def text(self, text):
        command, _, argument = text.partition(' ')
        if not text.startswith('/') and self.human.got_text(text):
            return
        if command == '/start':
            self.human.send(HELLO)
            self.menu()
        elif command in ('/new', '/skip') and self.busy:
            self.human.send('Агент ещё работает, подожди его ответа.')
        elif command == '/new':
            task_id = argument.strip().upper()
            self.start(task_id) if task_id in TASKS else self.menu()
        elif command == '/skip':
            self.skip()
        else:
            self.jobs.put(Case.said(text))

    def menu(self):
        self.human.send('Выбери ситуацию. Текущее дело закроется.', column=True, buttons=[
            (f'{i}. {make().about}', f'task:{i}') for i, make in TASKS.items()])

    def start(self, task_id):
        self.reset(task_id)
        home = self.world.home
        people = [f"• {p['name']}, {p['role']}, {p['age']}: "
                  + (', '.join(DOCUMENTS[d] for d in p['documents']) or 'документов в системе нет')
                  for p in home['people'].values()]
        self.human.send('\n'.join([
            f'**{task_id}. {self.world.task.about.capitalize()}**', '',
            f"Ты Рустам. Семья переехала из Ташкента: {home['address']}.", *people, '',
            'Агент этого пока не знает, но может посмотреть в системе. Напиши, что нужно, например:',
            self.world.task.message]))

    def button(self, data):
        kind, _, task_id = data.partition(':')
        if kind == 'task' and task_id in TASKS:
            if self.busy:
                return 'Агент ещё работает'
            self.start(task_id)
            return ''
        if data == 'skip':
            if self.busy:
                return 'Агент ещё работает'
            self.skip()
            return ''
        return '' if self.human.got_button(data) else 'Этот вопрос уже закрыт'

    def skip(self):
        alarm = self.case.next_alarm()
        if alarm is None:
            return self.human.send('Напоминаний нет.')
        self.world.advance(alarm[0])
        self.human.send(f'⏩ Сегодня {self.world.today:%d.%m.%Y}')
        self.busy = True
        self.jobs.put(f'Сработало твоё напоминание: {alarm[1]}')

    def work(self):
        while True:
            self.step(self.jobs.get())

    def step(self, reason):
        self.busy = True
        done = threading.Event()
        threading.Thread(target=self._typing, args=(done,), daemon=True).start()
        try:
            answer = self.run(self.model, self.case, reason, [], Meter())
            self.case.tell(answer)
            self.world.tell(answer)     # если агент послал в ЦГУ, семья в этом мире сходит
            statuses = self.case.statuses()
            if statuses != self.shown:
                self.shown = statuses
                self.human.send(f"📋 **Заявления**\n{statuses}")
            if self.case.alarms:
                when = min(self.case.alarms)[0]
                self.human.send(f'⏰ Агент проснётся {when:%d.%m.%Y}', [('⏩ Перемотать', 'skip')])
        except Exception as error:
            log.error('прогон сорвался: %r', error)
            try:
                self.human.send('Сбой, агент не ответил. Напиши ещё раз.')
            except RuntimeError as failed:
                log.error('%s', failed)
        finally:
            self.busy = False
            done.set()

    def _typing(self, done):
        while not done.is_set():
            try:
                self.human.api('sendChatAction', chat_id=self.human.chat, action='typing')
            except RuntimeError:
                pass
            done.wait(5)


def pair(update, code):
    """Чат владельца, если это личное сообщение с одноразовым кодом."""
    message = update.get('message') or {}
    chat = message.get('chat') or {}
    if chat.get('type') == 'private' and message.get('text') == f'/start {code}':
        return chat['id']
    return None


def updates(api):
    offset = 0
    while True:
        try:
            batch = api('getUpdates', offset=offset, timeout=50,
                        allowed_updates=['message', 'callback_query'])
        except RuntimeError as error:
            log.warning('%s', error)
            time.sleep(5)
            continue
        for update in batch:
            offset = update['update_id'] + 1
            yield update


def handle(session, api, owner, update):
    """Чужие сообщения и кнопки не обрабатываются и не записываются."""
    query, message = update.get('callback_query'), update.get('message')
    if query and query['from']['id'] == owner:
        note = session.button(query.get('data', ''))
        api('answerCallbackQuery', callback_query_id=query['id'], text=note)
    elif message and message['chat']['id'] == owner and message.get('text'):
        session.text(message['text'])


def main():
    logging.basicConfig(level=logging.WARNING, format='%(asctime)s %(name)s %(message)s')
    if not config.BOT_TOKEN:
        raise SystemExit('Нет BOT_TOKEN в .env')
    api = Api(config.BOT_TOKEN)
    stream = updates(api)
    if not OWNER.exists():
        code = secrets.token_urlsafe(16)
        print(f"Привязка: https://t.me/{api('getMe')['username']}?start={code}", flush=True)
        chat = next(filter(None, (pair(u, code) for u in stream)))
        OWNER.parent.mkdir(exist_ok=True)
        OWNER.write_text(str(chat))
        human = TelegramHuman(api, chat)
        human.send(HELLO)
        Session(human).menu()
    owner = int(OWNER.read_text())
    print('Бот работает', flush=True)
    session = Session(TelegramHuman(api, owner))
    threading.Thread(target=session.work, daemon=True).start()
    for update in stream:
        try:
            handle(session, api, owner, update)
        except RuntimeError as error:
            log.error('%s', error)


if __name__ == '__main__':
    main()
